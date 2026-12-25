import axios from 'axios';

export const http = axios.create({ baseURL: '/api', timeout: 180000, headers: { Accept: 'application/json' } });
export function message(error) {
  const s = error.response?.status;
  const detail = error.response?.data?.detail;
  if (s === 401) return 'Invalid credentials or session expired. Please sign in again.';
  if (s === 403) return 'Your role does not have permission for this action.';
  if (s === 404) return 'Resource not found or unavailable to your organization.';
  if (s === 429) return 'Rate limit reached. Wait ' + (error.response.headers['retry-after'] || '60') + ' seconds before retrying.';
  if (s === 409) return typeof detail === 'string' ? detail : 'State conflict. Reload the run before continuing.';
  if (s === 422) return Array.isArray(detail) ? detail.map(d => (d.loc || []).slice(1).join('.') + ': ' + d.msg).join('; ') : (typeof detail === 'string' ? detail : 'Invalid input.');
  if (s === 504 || error.code === 'ECONNABORTED') return 'Request timed out. Inspect the existing result before retrying a write.';
  if (s >= 500) return typeof detail === 'string' && s < 504 ? detail : 'Backend or evidence service unavailable. Check the backend terminal.';
  return 'Could not reach the backend. Check that FastAPI is running on port 8000.';
}
const esc = encodeURIComponent;
export function makeApi(token, expired) {
  async function call(method, path, data, signal) {
    try {
      const response = await http.request({method, url:path, data, signal, headers: token ? {Authorization:'Bearer '+token} : {}});
      return response.data;
    } catch (error) {
      if (error.response?.status === 401 && token) expired?.();
      throw error;
    }
  }
  const base = id => '/incidents/' + esc(id);
  return {
    login: credentials => call('POST','/auth/login',credentials),
    me: () => call('GET','/auth/me'),
    health: () => call('GET','/health'),
    incidents: signal => call('GET','/incidents',undefined,signal),
    incident: (id,signal) => call('GET',base(id),undefined,signal),
    create: data => call('POST','/incidents',data),
    patch: (id,data) => call('PATCH',base(id),data),
    logs: (id,signal) => call('GET',base(id)+'/logs',undefined,signal),
    traces: (id,signal) => call('GET',base(id)+'/traces',undefined,signal),
    addRaw: (id,data) => call('POST',base(id)+'/logs/raw',data),
    addStructured: (id,data) => call('POST',base(id)+'/logs',data),
    search: (id,data) => call('POST',base(id)+'/search',data),
    investigate: (id,data) => call('POST',base(id)+'/investigate',data),
    analysis: (id,signal) => call('GET',base(id)+'/analysis',undefined,signal),
    evidence: (id,signal) => call('GET',base(id)+'/evidence',undefined,signal),
    startRun: (id,data) => call('POST',base(id)+'/agent-runs',data),
    run: id => call('GET','/agent-runs/'+esc(id)),
    decide: (id,data) => call('POST','/agent-runs/'+esc(id)+'/decision',data),
    metrics: () => call('GET','/day5/metrics'),
    evaluate: data => call('POST','/day5/evaluate',data)
  };
}
export const writable = role => role === 'engineer' || role === 'admin';
export const approver = role => role === 'admin';
export const newId = () => crypto.randomUUID();
