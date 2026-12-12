// Shared helpers for the k6 load tests. Standard k6 modules only (no remote imports).
import http from 'k6/http';
import { check, fail } from 'k6';
import { Counter } from 'k6/metrics';

export const BASE_URL = __ENV.BASE_URL || 'http://localhost:8000';
export const ADMIN_KEY = __ENV.ADMIN_API_KEY;
// k6 only reports the statistics listed here; p99 is not in its default set.
export const TREND_STATS = ['avg', 'min', 'med', 'max', 'p(90)', 'p(95)', 'p(99)'];

const PROVIDERS = ['mock-openai', 'mock-gemini', 'mock-grok', 'openai', 'gemini', 'grok'];
const CACHE_RESULTS = ['HIT', 'MISS', 'BYPASS'];

// k6 creates a broken-out sub-metric only if a threshold mentions it. These always-true
// thresholds exist purely so the summary can say which provider answered how many requests.
export function servedByThresholds() {
  // http_reqs{kind:chat} makes k6 count chat requests separately from admin calls.
  const t = { 'http_reqs{kind:chat}': ['count>=0'] };
  for (const p of PROVIDERS) t[`served_by{provider:${p}}`] = ['count>=0'];
  for (const c of CACHE_RESULTS) t[`served_by{cache:${c}}`] = ['count>=0'];
  return t;
}

export const CACHE_SHARE = Number(__ENV.CACHE_SHARE || 0.3); // fraction of cacheable requests

// Every successful response is counted by the provider that answered and by cache result.
export const servedBy = new Counter('served_by');

const PROMPTS = [
  'What is a circuit breaker?',
  'Explain rate limiting in one sentence.',
  'Why use a response cache?',
  'What does p95 latency mean?',
  'What is a fallback provider?',
];

export function adminHeaders() {
  return { 'Content-Type': 'application/json', Authorization: `Bearer ${ADMIN_KEY}` };
}

export function setupKey() {
  if (!ADMIN_KEY) fail('Set ADMIN_API_KEY (the load test creates its own API key).');
  const res = http.post(
    `${BASE_URL}/admin/keys`,
    JSON.stringify({ name: `k6-${Date.now()}`, rate_limit_per_minute: 100000 }),
    { headers: adminHeaders(), tags: { kind: 'admin' } },
  );
  if (res.status !== 201) fail(`could not create an API key: HTTP ${res.status} ${res.body}`);
  return { key: res.json('key') };
}

export function chat(data) {
  const cacheable = Math.random() < CACHE_SHARE;
  const body = cacheable
    ? { temperature: 0, messages: [{ role: 'user', content: PROMPTS[Math.floor(Math.random() * PROMPTS.length)] }] }
    : { messages: [{ role: 'user', content: `unique question ${Math.random()}` }] };

  const res = http.post(`${BASE_URL}/v1/chat/completions`, JSON.stringify(body), {
    headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${data.key}` },
    tags: { kind: 'chat' },
  });
  const ok = check(res, {
    'status is 200': (r) => r.status === 200,
    'has a reply': (r) => r.status === 200 && r.json('choices.0.message.content') !== null,
  });
  if (ok) {
    servedBy.add(1, {
      provider: res.headers['X-Gateway-Provider'] || 'unknown',
      cache: res.headers['X-Gateway-Cache'] || 'unknown',
    });
  }
  return res;
}

export function setMockFailureRate(provider, rate) {
  return http.put(
    `${BASE_URL}/admin/mock-providers/${provider}`,
    JSON.stringify({ failure_rate: rate }),
    { headers: adminHeaders(), tags: { kind: 'admin' } },
  );
}

// ---- summary: a compact JSON file for the report script, plus readable terminal output ----
function metricValues(data, name) {
  const m = data.metrics[name];
  return m ? m.values : null;
}

function servedByCounts(data) {
  const out = { providers: {}, cache: {} };
  for (const [name, m] of Object.entries(data.metrics)) {
    const match = name.match(/^served_by\{(provider|cache):([^}]+)\}$/);
    if (match && m.values.count > 0) {
      out[match[1] === 'provider' ? 'providers' : 'cache'][match[2]] = m.values.count;
    }
  }
  return out;
}

export function buildSummary(scenario, config, fileSuffix = '') {
  return (data) => {
    const dur = metricValues(data, 'http_req_duration{kind:chat}') || metricValues(data, 'http_req_duration');
    const reqs = metricValues(data, 'http_reqs{kind:chat}') || metricValues(data, 'http_reqs');
    const failed = metricValues(data, 'http_req_failed{kind:chat}') || metricValues(data, 'http_req_failed');
    const checks = metricValues(data, 'checks');
    const seconds = data.state.testRunDurationMs / 1000;
    const thresholdsPassed = Object.values(data.metrics).every(
      (m) => !m.thresholds || Object.values(m.thresholds).every((t) => t.ok),
    );
    const result = {
      scenario,
      tag: __ENV.RESULT_TAG || '',
      config,
      duration_seconds: Math.round(seconds),
      requests: reqs ? reqs.count : 0,
      requests_per_second: reqs ? Number(reqs.rate.toFixed(1)) : 0,
      failed_rate: failed ? failed.rate : null,
      checks_pass_rate: checks ? checks.rate : null,
      latency_ms: dur
        ? { avg: dur.avg, p50: dur.med, p90: dur['p(90)'], p95: dur['p(95)'], p99: dur['p(99)'], max: dur.max }
        : null,
      served_by: servedByCounts(data),
      dropped_iterations: (metricValues(data, 'dropped_iterations') || { count: 0 }).count,
      thresholds_passed: thresholdsPassed,
    };

    const f = (v) => (v === null || v === undefined ? 'n/a' : v.toFixed(1));
    const lines = [
      '',
      `  scenario:  ${scenario}  ${JSON.stringify(config)}`,
      `  requests:  ${result.requests} in ${result.duration_seconds}s  (${result.requests_per_second} req/s)`,
      `  failed:    ${((result.failed_rate || 0) * 100).toFixed(3)}%   dropped iterations: ${result.dropped_iterations}`,
    ];
    if (result.latency_ms) {
      const l = result.latency_ms;
      lines.push(`  latency:   p50 ${f(l.p50)} ms | p95 ${f(l.p95)} ms | p99 ${f(l.p99)} ms | max ${f(l.max)} ms`);
    }
    lines.push(`  served by: ${JSON.stringify(result.served_by.providers)}  cache: ${JSON.stringify(result.served_by.cache)}`);
    lines.push(`  thresholds: ${result.thresholds_passed ? 'PASSED' : 'FAILED'}`, '');

    const dir = __ENV.RESULTS_DIR || 'results';
    const tag = `-${__ENV.RESULT_TAG || 'default'}${fileSuffix}`;
    return {
      stdout: lines.join('\n'),
      [`${dir}/${scenario}${tag}.json`]: JSON.stringify(result, null, 2),
    };
  };
}
