// 80% xem san pham, 10% dat hang, 10% xem lai don cu (ngau nhien, de phai doc du lieu lon)
import http from 'k6/http';
import { check } from 'k6';

const BASE = __ENV.BASE || 'http://127.0.0.1:8080';
const MAX_ORDER = Number(__ENV.MAX_ORDER || 3000000);

export const options = {
  scenarios: {
    shop: {
      executor: 'constant-arrival-rate',
      rate: Number(__ENV.RATE || 800),
      timeUnit: '1s',
      duration: __ENV.DURATION || '60s',
      preAllocatedVUs: 50,
      maxVUs: 500,
    },
  },
  // nguong theo tung loai de k6 xuat p99 rieng
  thresholds: {
    'http_req_duration{name:order}': ['p(99)<300'],
    'http_req_duration{name:history}': ['p(99)<300'],
  },
  summaryTrendStats: ['avg', 'med', 'p(95)', 'p(99)', 'max'],
};

export default function () {
  const r = Math.random();
  if (r < 0.8) {
    const id = 1 + Math.floor(Math.random() * 10000);
    const res = http.get(`${BASE}/products/${id}`, { tags: { name: 'view' } });
    check(res, { 'xem 200': (x) => x.status === 200 });
  } else if (r < 0.9) {
    const res = http.post(
      `${BASE}/orders`,
      JSON.stringify({ product_id: 1 + Math.floor(Math.random() * 10000), qty: 1 }),
      { headers: { 'Content-Type': 'application/json' }, tags: { name: 'order' } },
    );
    check(res, { 'dat 201': (x) => x.status === 201 });
  } else {
    const id = 1 + Math.floor(Math.random() * MAX_ORDER);
    const res = http.get(`${BASE}/orders/${id}`, { tags: { name: 'history' } });
    check(res, { 'don cu 200': (x) => x.status === 200 });
  }
}
