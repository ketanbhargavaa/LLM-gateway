// A sudden 5x traffic spike, then back to normal. Does the gateway stay up and recover?
//   RATE=100 (the baseline; the spike is 5x)
import { TREND_STATS, buildSummary, servedByThresholds, chat, setupKey } from './lib.js';

const RATE = Number(__ENV.RATE || 100);

export const options = {
  summaryTrendStats: TREND_STATS,
  scenarios: {
    spike: {
      executor: 'ramping-arrival-rate',
      startRate: RATE,
      timeUnit: '1s',
      preAllocatedVUs: RATE,
      maxVUs: RATE * 20,
      stages: [
        { target: RATE, duration: '20s' },     // normal
        { target: RATE * 5, duration: '10s' }, // spike
        { target: RATE * 5, duration: '20s' }, // hold
        { target: RATE, duration: '10s' },     // back to normal
        { target: RATE, duration: '20s' },     // recovery
      ],
    },
  },
  thresholds: {
    ...servedByThresholds(),
    'http_req_failed{kind:chat}': ['rate<0.01'], // under 1% errors, even during the spike
    checks: ['rate>0.99'],
  },
};

export const setup = setupKey;
export default chat;
export const handleSummary = buildSummary('spike', { baseline_rate: RATE, spike_rate: RATE * 5 });
