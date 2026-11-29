# Authorship (git facts only)

Snapshot taken 2026-11-29 at `main` = `ed769f18`. Commit counts come from `git shortlog -sn`. Line counts come from `git log --numstat` with vendored and built files excluded (`node_modules`, `frontend/build`, `backend/assets/static`, `package-lock.json`, `*.log`, `.jac/`, `*.db`).

## Commit counts

| Contributor | Commits on `main` | Commits, all branches | Source lines +/− (all branches, non-merge) |
|---|---|---|---|
| AniV729 (2 email identities) | 5 | 12 | +7,044 / −1,547 (9 commits with source changes) |
| Anish Nandamuri | 3 | 16 | +3,653 / −1,171 (15) |
| Pedro Almeida | 1 | 2 | +88 / −90 (2) |

Commit `00bbc7a5` (AniV729) carries `Co-authored-by` trailers for Pedro Almeida and Anish Nandamuri.

## Most-touched files per contributor (lines added+deleted, all branches)

- **AniV729:** `frontend/src/App.js` 1,222 · `assets/index.html` 1,083 · `backend/server.jac` 1,044 · `assets/app.js` 751 · `README.md` 634 · root `server.jac` 476
- **Anish Nandamuri:** `frontend/src/App.js` 2,256 · `backend/server.jac` 624 · `backend/assets/app.js` 543 · `backend/assets/styles.css` 417 · `backend/automation_runtime.py` 173 · `backend/notify.py` 82 · `backend/dev_api_log.py` 99 · `JAC_FRONTEND_MIGRATION_OUTLINE.md` 118 · Dockerfiles, docker-compose (`bf46f45c`)
- **Pedro Almeida:** `frontend/src/App.js` 150 (`0e086aae` "UPDATED FRONTEND") · `README.md` 28

## Line ownership of current core files on `main` (`git blame -w`)

| File | Lines by commit |
|---|---|
| `backend/main.jac` (388) | 386 from `b6a2559c` "Initial" (AniV729) · 2 from `0b30e773` (Anish) |
| `backend/server.jac` (412) | 276 from `ed769f18` · 136 from `b6a2559c` (AniV729) |
| `frontend/src/App.js` (508) | 266 from `00bbc7a5` (AniV729, co-authored) · 239 from `ae27ab9f` (AniV729) · 3 from `0b30e773` (Anish) |
| `backend/run.jac` (155) | 154 AniV729 · 1 Anish |

## Caveats that blame cannot resolve

- `ed769f18` was committed by AniV729. Its message says it took the **anish-branch versions** of `server.jac` and `backend/assets/index.html`, but it has only one parent. Blame therefore credits AniV729 for 276 lines of `server.jac` whose content came from the `anish` branch. The real authorship of those lines can't be read from blame.
- `automation_runtime.py` and `notify.py` (imported by `server.jac`) were authored by Anish Nandamuri in `bf46f45c` on branch `anish`. They are not on `main`.
- All 30 commits fall on 2026-02-27/28 (the hackathon window). Commit messages are mostly short ("ani", "latest", "anirudh use this"). Pairing or verbal design contributions aren't visible in git.
