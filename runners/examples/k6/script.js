// 대상 URL 은 AX-QA 환경(Environment)의 base_url → BASE_URL
import http from 'k6/http';
import { check, sleep } from 'k6';

export const options = {
  vus: 10,
  duration: '30s',
  thresholds: { http_req_duration: ['p(95)<1000'], http_req_failed: ['rate<0.01'] },
};

export default function () {
  const res = http.get(`${__ENV.BASE_URL || 'http://localhost:8080'}/healthz`);
  check(res, { 'status is 200': (r) => r.status === 200 });
  sleep(1);
}
