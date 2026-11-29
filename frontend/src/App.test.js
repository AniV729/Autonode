import { render, screen } from '@testing-library/react';
import App, { apiPost } from './App';

afterEach(() => { delete global.fetch; });

test('when the backend is unreachable, shows OFFLINE and plays no scripted demo', async () => {
  global.fetch = jest.fn(() => Promise.reject(new Error('connection refused')));
  render(<App />);
  expect(await screen.findByText(/BACKEND OFFLINE/)).toBeInTheDocument();
  expect(screen.getByText(/No demo is shown while offline/)).toBeInTheDocument();
  expect(screen.queryByText(/Self-heal SUCCESS/i)).not.toBeInTheDocument();
  expect(screen.getByRole('button', { name: /Backend offline/ })).toBeDisabled();
});

test('apiPost unwraps the Jac envelope and returns the endpoint summary (last report)', async () => {
  global.fetch = jest.fn(() => Promise.resolve({
    ok: true,
    json: () => Promise.resolve({ ok: true, data: { reports: [
      { work_order: 'nested DispatchAgent report' },
      { status: 'dropout_simulated', pipeline: { work_orders: [{ id: 'WO-1' }] } },
    ] } }),
  }));
  const r = await apiPost('api_simulate_dropout', {});
  expect(r.status).toBe('dropout_simulated');
  expect(r.pipeline.work_orders[0].id).toBe('WO-1');
});

test('apiPost surfaces walker errors that Jac returns with HTTP 200', async () => {
  global.fetch = jest.fn(() => Promise.resolve({
    ok: true, json: () => Promise.resolve({ ok: true, data: { error: 'Invalid target object' } }),
  }));
  await expect(apiPost('api_state')).rejects.toThrow(/Invalid target object/);
});
