"""
autonode — Core module

Rule-based sensor-dropout triage on a SIMULATED warehouse graph.
No machine learning or LLM is used anywhere in this pipeline.
"""

import time;

node Warehouse {
    has name: str;
    has facility_id: str;
}

node Zone {
    has name: str;
    has zone_type: str;
    has x: float = 0.0;
    has y: float = 0.0;
    has w: float = 0.0;
    has h: float = 0.0;
    has color: str = "#0ea5e9";
}

node Router {
    has router_id: str;
    has ip: str;
    has zone: str;
    has load: int = 0;
    has x: float = 0.0;
    has y: float = 0.0;
    has base_load: int = -1;          # seeded load, snapshotted before a simulated change
}

node Sensor {
    has sensor_id: str;
    has sensor_type: str;
    has zone: str;
    has router: str;
    has x: float = 0.0;
    has y: float = 0.0;
    has status: str = "online";
    has rssi: int = -50;
    has battery: int = 100;
    has last_ping: float = 0.0;
    has location_desc: str = "";
    # --- simulation bookkeeping (never read by the diagnosis rules) ---
    has injected_fault: str = "";     # ground-truth label set by simulate_dropout
    has base_battery: int = -1;       # seeded values, restored by reset_sensors
    has base_rssi: int = 0;
    has home_router: str = "";        # router before any simulated reroute
    # --- workflow state ---
    has open_work_order: str = "";    # id of the open work order, for deduplication
}

# Fault types the simulator can inject. Ground truth per type:
#   battery          -> BATTERY_DEAD          (work order)
#   obstruction      -> PHYSICAL_OBSTRUCTION  (work order)
#   router_overload  -> ROUTER_OVERLOAD       (self-heal by reroute)
#   hardware         -> HARDWARE_FAULT        (work order)
glob FAILURE_MODES: list = ["battery", "obstruction", "router_overload", "hardware"];

# Rule thresholds (fixed, hand-chosen; not learned or calibrated).
glob BATTERY_DEAD_PCT: int = 20;
glob ROUTER_OVERLOAD_PCT: int = 85;
glob WEAK_SIGNAL_DBM: int = -80;
glob REROUTE_MAX_TARGET_LOAD: int = 70;

"""SIMULATION ONLY: every sensor without an injected fault reports a heartbeat
now. This stands in for real devices calling /walker/api_ingest."""
walker simulate_healthy_pings {
    has count: int = 0;

    can start with Root entry { self.count = 0; visit [-->]; }
    can go_on with Warehouse entry { visit [-->]; }
    can go_zone with Zone entry { visit [-->]; }
    can go_router with Router entry { visit [-->]; }

    can ping with Sensor entry {
        if here.injected_fault == "" {
            here.last_ping = time.time();
            self.count += 1;
        }
    }
}

"""Rule-based: flags sensors whose last heartbeat is older than the threshold."""
walker HeartbeatMonitor {
    has alerts: list = [];
    has threshold_seconds: int = 60;
    has stats: dict = {};

    can start with Root entry {
        self.alerts = [];
        self.stats = {"total": 0, "online": 0, "degraded": 0, "offline": 0};
        visit [-->];
    }

    can go_on with Warehouse entry { visit [-->]; }
    can go_zone with Zone entry { visit [-->]; }
    can go_router with Router entry { visit [-->]; }

    can check with Sensor entry {
        self.stats["total"] += 1;
        elapsed = time.time() - here.last_ping;

        if elapsed > self.threshold_seconds * 2 {
            here.status = "offline";
            self.stats["offline"] += 1;
            self.alerts.append({
                "sensor_id": here.sensor_id,
                "type": here.sensor_type,
                "zone": here.zone,
                "elapsed": int(elapsed),
                "severity": "critical",
                "rssi": here.rssi,
                "battery": here.battery,
                "location": here.location_desc
            });
        } elif elapsed > self.threshold_seconds {
            here.status = "degraded";
            self.stats["degraded"] += 1;
            self.alerts.append({
                "sensor_id": here.sensor_id,
                "type": here.sensor_type,
                "zone": here.zone,
                "elapsed": int(elapsed),
                "severity": "warning",
                "rssi": here.rssi,
                "battery": here.battery,
                "location": here.location_desc
            });
        } else {
            here.status = "online";
            self.stats["online"] += 1;
        }
    }
}

"""Rule-based: lists every sensor that is not online after the heartbeat scan."""
walker DeadZoneMapper {
    has target_sensor_id: str;
    has dead_zone: list = [];
    has affected_area: dict = {};

    can start with Root entry {
        self.dead_zone = [];
        self.affected_area = {};
        visit [-->];
    }

    can go_on with Warehouse entry { visit [-->]; }
    can go_zone with Zone entry { visit [-->]; }
    can go_router with Router entry { visit [-->]; }

    can map_sensor with Sensor entry {
        if here.sensor_id == self.target_sensor_id or here.status != "online" {
            self.dead_zone.append({
                "sensor_id": here.sensor_id,
                "status": here.status,
                "rssi": here.rssi,
                "type": here.sensor_type,
                "zone": here.zone,
                "x": here.x,
                "y": here.y
            });
        }
        if len(self.dead_zone) > 0 {
            self.affected_area = {
                "dead_sensors": len(self.dead_zone),
                "is_spreading": len(self.dead_zone) > 1,
                "sensor_ids": [s["sensor_id"] for s in self.dead_zone]
            };
        }
    }
}

"""Collects current load per router."""
walker RouterSurvey {
    has loads: dict = {};

    can start with Root entry { self.loads = {}; visit [-->]; }
    can go_on with Warehouse entry { visit [-->]; }
    can go_zone with Zone entry { visit [-->]; }
    can go_router with Router entry { self.loads[here.router_id] = here.load; }
}

"""Rule-based diagnosis. Rules are checked in order; the first match wins.
There is no model and no computed confidence: the output names the rule that fired."""
walker RootCauseAnalyzer {
    has target_sensor_id: str;
    has diagnosis: dict = {};
    has router_loads: dict = {};

    can start with Root entry {
        self.diagnosis = {};
        survey = here spawn RouterSurvey();
        self.router_loads = survey.loads;
        visit [-->];
    }

    can go_on with Warehouse entry { visit [-->]; }
    can go_zone with Zone entry { visit [-->]; }
    can go_router with Router entry { visit [-->]; }

    can analyze with Sensor entry {
        if here.sensor_id == self.target_sensor_id {
            router_load = self.router_loads.get(here.router, 0);
            cause = "HARDWARE_FAULT";
            rule = "fallback: no other rule matched";
            action = "Inspect sensor hardware on-site";

            if here.battery < BATTERY_DEAD_PCT {
                cause = "BATTERY_DEAD";
                rule = f"battery < {BATTERY_DEAD_PCT}%";
                action = "Replace sensor battery";
            } elif router_load > ROUTER_OVERLOAD_PCT {
                cause = "ROUTER_OVERLOAD";
                rule = f"assigned router load > {ROUTER_OVERLOAD_PCT}%";
                action = "Reroute sensor to a less-loaded router";
            } elif here.rssi < WEAK_SIGNAL_DBM {
                cause = "PHYSICAL_OBSTRUCTION";
                rule = f"rssi < {WEAK_SIGNAL_DBM} dBm";
                action = "Check for obstructions between sensor and router";
            }

            self.diagnosis = {
                "sensor_id": here.sensor_id,
                "sensor_type": here.sensor_type,
                "zone": here.zone,
                "location": here.location_desc,
                "cause": cause,
                "rule": rule,
                "method": "rule-based (no model; no computed confidence)",
                "recommended_action": action,
                "router_id": here.router,
                "router_load": router_load,
                "battery": here.battery,
                "rssi": here.rssi,
                "open_work_order": here.open_work_order
            };
        }
    }
}

"""SIMULATED self-heal: reassigns the sensor to another router (updates the
sensor's router field and router loads; no real network is touched)."""
walker ReroutingAgent {
    has target_sensor_id: str;
    has new_router: str = "";
    has success: bool = False;
    has reroute_details: dict = {};

    can start with Root entry {
        self.success = False;
        self.reroute_details = {};
        visit [-->];
    }

    can go_on with Warehouse entry { visit [-->]; }
    can go_zone with Zone entry { visit [-->]; }

    can go_router with Router entry {
        if here.router_id == self.new_router {
            if here.base_load < 0 { here.base_load = here.load; }
            here.load += 5;
        }
        visit [-->];
    }

    can apply with Sensor entry {
        if here.sensor_id == self.target_sensor_id and self.new_router != "" {
            old_router = here.router;
            if here.home_router == "" { here.home_router = old_router; }
            here.router = self.new_router;
            # World model (simulation): a new router only cures congestion. A
            # sensor that is really obstructed / out of battery / broken stays
            # silent, so the next pipeline run re-detects it and escalates.
            cured = here.injected_fault == "router_overload";
            if cured {
                here.injected_fault = "";
                here.last_ping = time.time();
                here.status = "online";
            }
            self.success = True;
            self.reroute_details = {
                "sensor_id": here.sensor_id,
                "old_router": old_router,
                "new_router": self.new_router,
                "note": "simulated reassignment"
            };
        }
    }
}

"""Builds a structured work order from a diagnosis (template, no model).
work_order_data structure ported from the `anish` branch (Anish Nandamuri)."""
walker DispatchAgent {
    has diagnosis: dict = {};
    has webhook_url: str = "";
    has work_order: str = "";
    has work_order_data: dict = {};
    has order_sent: bool = False;

    can start with Root entry {
        diag = self.diagnosis;
        urgency = "CRITICAL" if diag.get("cause") in ["BATTERY_DEAD", "HARDWARE_FAULT"] else "HIGH";
        created_at = time.time();
        work_order_id = "WO-" + str(int(created_at * 1000)) + "-" + diag.get("sensor_id", "unknown");

        self.work_order = (
            "========================================\n"
            "autonode WORK ORDER\n"
            "========================================\n"
            f"Urgency:  {urgency}\n"
            f"Sensor:   {diag.get('sensor_id', 'N/A')} ({diag.get('sensor_type', 'N/A')})\n"
            f"Zone:     {diag.get('zone', 'N/A')}\n"
            f"Location: {diag.get('location', 'N/A')}\n"
            f"Router:   {diag.get('router_id', 'N/A')}\n"
            f"Failure:  {diag.get('cause', 'UNKNOWN')} (rule: {diag.get('rule', 'n/a')})\n"
            f"Action:   {diag.get('recommended_action', 'Inspect sensor.')}\n"
            "========================================"
        );

        self.work_order_data = {
            "id": work_order_id,
            "sensor_id": diag.get("sensor_id", "unknown"),
            "sensor_type": diag.get("sensor_type", "unknown"),
            "zone": diag.get("zone", "unknown"),
            "location": diag.get("location", "unknown"),
            "router_id": diag.get("router_id", "unknown"),
            "cause": diag.get("cause", "UNKNOWN"),
            "rule": diag.get("rule", ""),
            "recommended_action": diag.get("recommended_action", "Inspect sensor."),
            "urgency": urgency,
            "created_at": created_at,
            "order_sent": False,
            "channel_status": {},
            "text": self.work_order
        };

        report {
            "work_order": self.work_order,
            "work_order_data": self.work_order_data,
            "sensor_id": diag.get("sensor_id", "unknown"),
            "order_sent": False
        };
    }
}

"""Records the open work order on the sensor so the pipeline won't open a second one."""
walker MarkWorkOrder {
    has target_sensor_id: str;
    has work_order_id: str = "";

    can start with Root entry { visit [-->]; }
    can go_on with Warehouse entry { visit [-->]; }
    can go_zone with Zone entry { visit [-->]; }
    can go_router with Router entry { visit [-->]; }

    can mark with Sensor entry {
        if here.sensor_id == self.target_sensor_id {
            here.open_work_order = self.work_order_id;
        }
    }
}

"""Pipeline: (simulated pings) -> heartbeat -> dead-zone map -> diagnosis ->
reroute if ROUTER_OVERLOAD and an alternate router exists -> otherwise ONE work
order per sensor (duplicates suppressed while a work order is open)."""
walker run_pipeline {
    has webhook_url: str = "";
    has results: dict = {};

    can start with Root entry {
        results = {
            "alerts": [],
            "dead_zone": {},
            "diagnoses": [],
            "reroutes": [],
            "reroute_failures": [],
            "work_orders": [],
            "suppressed_duplicates": [],
            "stats": {}
        };

        here spawn simulate_healthy_pings();
        monitor = here spawn HeartbeatMonitor();
        results["alerts"] = monitor.alerts;
        results["stats"] = monitor.stats;

        if len(monitor.alerts) > 0 {
            mapper = here spawn DeadZoneMapper(monitor.alerts[0]["sensor_id"]);
            results["dead_zone"] = mapper.affected_area;
        }

        for alert in monitor.alerts {
            sid = alert["sensor_id"];
            diagnoser = here spawn RootCauseAnalyzer(sid);
            diag = diagnoser.diagnosis;
            results["diagnoses"].append(diag);
            healed = False;

            if diag.get("cause") == "ROUTER_OVERLOAD" {
                survey = here spawn RouterSurvey();
                best = "";
                best_load = 101;
                for rid in survey.loads {
                    if rid != diag.get("router_id") and survey.loads[rid] < best_load {
                        best = rid;
                        best_load = survey.loads[rid];
                    }
                }
                if best != "" and best_load < REROUTE_MAX_TARGET_LOAD {
                    rerouter = here spawn ReroutingAgent(sid, best);
                    if rerouter.success {
                        results["reroutes"].append(rerouter.reroute_details);
                        healed = True;
                    }
                }
                if not healed {
                    results["reroute_failures"].append({
                        "sensor_id": sid,
                        "reason": f"no alternate router below {REROUTE_MAX_TARGET_LOAD}% load"
                    });
                }
            }

            if not healed {
                if diag.get("open_work_order", "") != "" {
                    results["suppressed_duplicates"].append({
                        "sensor_id": sid,
                        "open_work_order": diag.get("open_work_order")
                    });
                } else {
                    dispatcher = here spawn DispatchAgent(diag);
                    results["work_orders"].append(dispatcher.work_order_data);
                    here spawn MarkWorkOrder(sid, dispatcher.work_order_data["id"]);
                }
            }
        }

        self.results = results;
        report results;
    }
}

"""SIMULATION ONLY: injects a labeled fault into one sensor."""
walker simulate_dropout {
    has target_sensor_id: str;
    has failure_mode: str = "obstruction";
    has done: bool = False;

    can start with Root entry { visit [-->]; }
    can go_on with Warehouse entry { visit [-->]; }
    can go_zone with Zone entry { visit [-->]; }

    can go_router with Router entry {
        if self.failure_mode == "router_overload" {
            for s in [-->] {
                if s.sensor_id == self.target_sensor_id {
                    if here.base_load < 0 { here.base_load = here.load; }
                    here.load = 95;
                }
            }
        }
        visit [-->];
    }

    can trigger with Sensor entry {
        if here.sensor_id == self.target_sensor_id {
            now = time.time();
            if here.base_battery < 0 { here.base_battery = here.battery; }
            if here.base_rssi == 0 { here.base_rssi = here.rssi; }
            here.injected_fault = self.failure_mode;

            if self.failure_mode == "battery" {
                here.battery = 8;
                here.last_ping = now - 600.0;
            } elif self.failure_mode == "router_overload" {
                here.last_ping = now - 90.0;     # intermittent: degraded, not fully offline
            } elif self.failure_mode == "hardware" {
                here.last_ping = now - 600.0;    # battery and signal look normal
            } else {
                here.rssi = -95;
                here.last_ping = now - 600.0;
            }
            self.done = True;
        }
    }
}

"""Restores every sensor and router to its seeded state."""
walker reset_sensors {
    has count: int = 0;

    can start with Root entry { self.count = 0; visit [-->]; }
    can go_on with Warehouse entry { visit [-->]; }
    can go_zone with Zone entry { visit [-->]; }

    can go_router with Router entry {
        if here.base_load >= 0 { here.load = here.base_load; }
        visit [-->];
    }

    can reset with Sensor entry {
        here.last_ping = time.time();
        here.status = "online";
        if here.base_battery >= 0 { here.battery = here.base_battery; }
        if here.base_rssi != 0 { here.rssi = here.base_rssi; }
        if here.home_router != "" { here.router = here.home_router; }
        here.injected_fault = "";
        here.open_work_order = "";
        self.count += 1;
    }
}

walker get_graph_state {
    has warehouse_data: dict = {};
    has zones_data: list = [];
    has routers_data: list = [];
    has sensors_data: list = [];

    can start with Root entry { visit [-->]; }

    can read_wh with Warehouse entry {
        self.warehouse_data = {"name": here.name, "facility_id": here.facility_id};
        visit [-->];
    }

    can read_zone with Zone entry {
        self.zones_data.append({
            "name": here.name, "zone_type": here.zone_type,
            "x": here.x, "y": here.y, "w": here.w, "h": here.h,
            "color": here.color
        });
        visit [-->];
    }

    can read_router with Router entry {
        self.routers_data.append({
            "router_id": here.router_id, "ip": here.ip,
            "zone": here.zone, "load": here.load,
            "x": here.x, "y": here.y
        });
        visit [-->];
    }

    can read_sensor with Sensor entry {
        self.sensors_data.append({
            "id": here.sensor_id,
            "type": here.sensor_type,
            "zone": here.zone,
            "router": here.router,
            "x": here.x,
            "y": here.y,
            "status": here.status,
            "rssi": here.rssi,
            "battery": here.battery,
            "last_ping": here.last_ping,
            "location_desc": here.location_desc,
            "injected_fault": here.injected_fault,
            "open_work_order": here.open_work_order
        });
    }
}
