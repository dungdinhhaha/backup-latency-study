// Tai khach gia: 90% xem san pham, 10% dat hang.
// Chay: k6 run -e RATE=100 -e DURATION=30s load.js
import http from 'k6/http';
import { check } from 'k6';

const BASE = __ENV.BASE || 'http://127.0.0.1:8080';
const RATE = Number(__ENV.RATE || 100);
const DURATION = __ENV.DURATION || '30s';

export const options = {
  scenarios: {
    shop: {
      executor: 'constant-arrival-rate',
      rate: RATE,
      timeUnit: '1s',
      duration: DURATION,
      preAllocatedVUs: 50,
      maxVUs: 500,
    },
  },
  thresholds: {
    http_req_failed: ['rate<0.001'],
    http_req_duration: ['p(99)<300'],
  },
  summaryTrendStats: ['avg', 'med', 'p(95)', 'p(99)', 'max'],
};

export default function () {
  if (Math.random() < 0.9) {
    const id = 1 + Math.floor(Math.random() * 10000);
    const res = http.get(`${BASE}/products/${id}`, { tags: { name: 'view' } });
    check(res, { 'xem 200': (r) => r.status === 200 });
  } else {
    const res = http.post(
      `${BASE}/orders`,
      JSON.stringify({ product_id: 1 + Math.floor(Math.random() * 10000), qty: 1 }),
      { headers: { 'Content-Type': 'application/json' }, tags: { name: 'order' } },
    );
    check(res, { 'dat hang 201': (r) => r.status === 201 });
  }
}
