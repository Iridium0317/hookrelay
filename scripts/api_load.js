// API load test: POST /v1/events with VUS concurrent clients for DURATION.
// Usage: k6 run -e VUS=50 -e DURATION=30s scripts/api_load.js
import http from 'k6/http';
import { check } from 'k6';

const BASE = __ENV.BASE || 'http://localhost:8000';
export const options = { vus: Number(__ENV.VUS || 50), duration: __ENV.DURATION || '30s' };

export function setup() {
  const r = http.post(`${BASE}/v1/endpoints`, JSON.stringify({ url: 'http://receiver:9999/hook', secret: 'demo' }),
    { headers: { 'Content-Type': 'application/json' } });
  return { endpoint: r.json('id') };
}

export default function (data) {
  const r = http.post(`${BASE}/v1/events`,
    JSON.stringify({ endpoint_id: data.endpoint, type: 'order.paid', payload: { n: Math.random() } }),
    { headers: { 'Content-Type': 'application/json' } });
  check(r, { 'status 202': (x) => x.status === 202 });
}
