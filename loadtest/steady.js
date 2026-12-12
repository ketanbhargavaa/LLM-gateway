// Steady load at a fixed arrival rate. Measures latency and errors at a known request rate.
//   RATE=200 DURATION=60s  (defaults: 100 req/s for 60s)
import { TREND_STATS, buildSummary, servedByThresholds, chat, setupKey } from './lib.js';

const RATE = Number(__ENV.RATE || 100);
const DURATION = __ENV.DURATION || '60s';
const P95_MS = Number(__ENV.P95_MS || 250);
const P99_MS = Number(__ENV.P99_MS || 500);

export const options = {
  summaryTrendStats: TREND_STATS,
  scenarios: {
    steady: {
      executor: 'constant-arrival-rate',
      rate: RATE,
      timeUnit: '1s',
      duration: DURATION,
      preAllocatedVUs: Math.max(20, Math.ceil(RATE / 2)),
      maxVUs: RATE * 4,
    },
  },
  thresholds: {
    ...servedByThresholds(),
    'http_req_failed{kind:chat}': ['rate<0.001'], // under 0.1% errors
    'http_req_duration{kind:chat}': [`p(95)<${P95_MS}`, `p(99)<${P99_MS}`],
    checks: ['rate>0.999'],
  },
};

export const setup = setupKey;
export default chat;
export const handleSummary = buildSummary('steady', { rate: RATE, duration: DURATION }, `-${RATE}`);
