import { demoRequest } from './demo-api';
import { ApiError } from './api-error';
export { ApiError } from './api-error';
export const DEMO_MODE = process.env.NEXT_PUBLIC_DEMO_MODE === 'true';
const PREFIX = '/api/v1';
let csrfTokenInMemory = null;

function getCookie(name) {
  if (typeof document === 'undefined') return null;
  return document.cookie.split(';').map(x=>x.trim()).find(x=>x.startsWith(`${name}=`))?.slice(name.length+1) || null;
}
export function toUrl(path, params={}) {
  const url = new URL(`${PREFIX}${path.startsWith('/')?path:`/${path}`}`, 'http://queuebee.local');
  Object.entries(params).forEach(([key,value])=> { if (value !== undefined && value !== null && value !== '') url.searchParams.set(key, String(value)); });
  return `${url.pathname}${url.search}`;
}
async function parseResponse(response) {
  if (response.status === 204) return null;
  const raw = await response.text();
  let body={};
  if (raw) { try { body=JSON.parse(raw); } catch { body={detail:'Unexpected server response. Check the Django API connection.'}; } }
  if (!response.ok) throw new ApiError(body.code || `HTTP_${response.status}`, body.detail || body.message || `Request failed (${response.status})`, response.status, body.fields, body);
  return body;
}
export async function ensureCsrf() {
  if (DEMO_MODE) return 'demo';
  // If Django exposes a readable csrftoken cookie, use it. If CSRF_COOKIE_HTTPONLY
  // is enabled, /auth/csrf/ must return a csrfToken in JSON instead.
  const existing = getCookie('csrftoken');
  if (existing) return decodeURIComponent(existing);
  if (csrfTokenInMemory) return csrfTokenInMemory;
  let response;
  try { response = await fetch(`${PREFIX}/auth/csrf/`, {credentials:'include', cache:'no-store'}); }
  catch { throw new ApiError('NETWORK_ERROR','Cannot connect to the Django backend. Check your API origin.'); }
  const body=await parseResponse(response);
  csrfTokenInMemory=body?.csrfToken || body?.csrf_token || body?.token || null;
  const token = getCookie('csrftoken');
  if (!token && !csrfTokenInMemory) throw new ApiError('CSRF_UNAVAILABLE','CSRF token unavailable. Django must set a readable csrftoken cookie or return csrfToken from /auth/csrf/.');
  return token ? decodeURIComponent(token) : csrfTokenInMemory;
}
export async function api(path, {method='GET', data, params={}, signal}={}) {
  const upper=method.toUpperCase();
  if (DEMO_MODE) return demoRequest(path,{method:upper,data,params});
  const headers={Accept:'application/json'};
  if (data !== undefined) headers['Content-Type']='application/json';
  if (!['GET','HEAD','OPTIONS'].includes(upper)) headers['X-CSRFToken']=await ensureCsrf();
  let response;
  try { response=await fetch(toUrl(path,params),{method:upper,headers,body:data===undefined?undefined:JSON.stringify(data),credentials:'include',cache:'no-store',signal}); }
  catch(err) { if (err?.name==='AbortError') throw err; throw new ApiError('NETWORK_ERROR','Connection interrupted. Showing the most recent available information.'); }
  return parseResponse(response);
}
export async function apiAll(path, params={}, maxPages=20) {
  const rows=[];
  let page=1;
  while(page<=maxPages) {
    const data=await api(path,{params:{...params,page_size:100,page}});
    if (Array.isArray(data)) return data;
    if (!Array.isArray(data?.results)) return [];
    rows.push(...data.results);
    if (!data.next || !data.results.length) break;
    page+=1;
  }
  return rows;
}

export function describeError(error) {
  if (!error) return '';

  function flatten(value, label = '') {
    if (value === null || value === undefined) {
      return [];
    }

    if (Array.isArray(value)) {
      return value.flatMap(item => flatten(item, label));
    }

    if (typeof value === 'object') {
      return Object.entries(value).flatMap(([key, item]) => {
        const field = key.replaceAll('_', ' ');

        const nextLabel = [
          'detail',
          'message',
          'non_field_errors',
          'errors'
        ].includes(key)
          ? label
          : label
            ? `${label} — ${field}`
            : field;

        return flatten(item, nextLabel);
      });
    }

    const message = String(value).trim();

    if (!message || message === '[object Object]') {
      return [];
    }

    return [
      label ? `${label}: ${message}` : message
    ];
  }

  const messages = [];
  const payload = error.payload || {};

  messages.push(
    ...flatten(payload.detail ?? payload.message ?? error.message)
  );

  messages.push(
    ...flatten(error.fields)
  );

  // Handle DRF responses containing field errors
  // directly at the top level.
  if (!payload.detail && !payload.message) {
    const {
      code,
      status,
      fields,
      ...remainingFields
    } = payload;

    messages.push(...flatten(remainingFields));
  }

  const uniqueMessages = [...new Set(messages)];

  return uniqueMessages.length
    ? uniqueMessages.join(' · ')
    : 'Unable to complete the request. Please try again.';
}
