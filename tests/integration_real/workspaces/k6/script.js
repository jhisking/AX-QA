// AX-QA 서버 상태 API 부하 확인(실제 k6 실행 검증용)
import http from 'k6/http';
import { check } from 'k6';

export const options = { vus: 3, duration: '5s', thresholds: { http_req_failed: ['rate<0.05'] } };

export default function () {
  const r = http.get('http://127.0.0.1:8080/api/v1/health');
  check(r, { 'status 200': (res) => res.status === 200 });
}
