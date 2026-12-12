// The headline scenario: steady traffic while the primary provider is broken and later healed.
// Passes only if NO client request fails. Needs the gateway in mock mode.
//   RATE=100 DURATION=90s PROVIDER=openai   (broken for the middle third by default;
//   override with BREAK_AT=30s HEAL_AT=60s)
import { TREND_STATS, buildSummary, servedByThresholds, chat, setMockFailureRate, setupKey } from './lib.js';

const RATE = Number(__ENV.RATE || 100);
const DURATION = __ENV.DURATION || '90s';
const PROVIDER = __ENV.PROVIDER || 'openai';

function toSeconds(text) {
  const m = /^(\d+)(s|m)$/.exec(text);
  if (!m) throw new Error(`bad duration "${text}": use a value like 90s or 2m`);
  return Number(m[1]) * (m[2] === 'm' ? 60 : 1);
}

// By default the outage covers the middle third of the run, whatever the duration is.
const TOTAL = toSeconds(DURATION);
const BREAK_AT = __ENV.BREAK_AT || `${Math.round(TOTAL / 3)}s`;
const HEAL_AT = __ENV.HEAL_AT || `${Math.round((TOTAL * 2) / 3)}s`;
if (!(toSeconds(BREAK_AT) < toSeconds(HEAL_AT) && toSeconds(HEAL_AT) < TOTAL)) {
  throw new Error(`need BREAK_AT (${BREAK_AT}) < HEAL_AT (${HEAL_AT}) < DURATION (${DURATION})`);
}

export const options = {
  summaryTrendStats: TREND_STATS,
  scenarios: {
    load: {
      executor: 'constant-arrival-rate',
      rate: RATE,
      timeUnit: '1s',
      duration: DURATION,
      preAllocatedVUs: Math.max(20, Math.ceil(RATE / 2)),
      maxVUs: RATE * 4,
      exec: 'traffic',
    },
    break_provider: {
      executor: 'per-vu-iterations', vus: 1, iterations: 1, startTime: BREAK_AT, exec: 'breakIt',
    },
    heal_provider: {
      executor: 'per-vu-iterations', vus: 1, iterations: 1, startTime: HEAL_AT, exec: 'healIt',
    },
  },
  thresholds: {
    ...servedByThresholds(),
    'http_req_failed{kind:chat}': ['rate==0'], // not a single failed request
    checks: ['rate==1'],
    // proof that traffic really moved to the fallback provider while the primary was down
    // at least a second's worth of requests must have been answered by the fallback,
    // otherwise the outage never really happened
    'served_by{provider:mock-gemini}': [`count>${RATE}`],
  },
};

export const setup = setupKey;
export function traffic(data) { chat(data); }
export function breakIt() { setMockFailureRate(PROVIDER, 1.0); }
export function healIt() { setMockFailureRate(PROVIDER, 0.0); }

export const handleSummary = buildSummary('outage', {
  rate: RATE, duration: DURATION, break_at: BREAK_AT, heal_at: HEAL_AT, provider: PROVIDER,
});
