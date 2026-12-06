export const ROLES = ['OWNER', 'MANAGER', 'STAFF'];
export const ACTIVE_STATUSES = ['WAITING', 'CALLED', 'SERVING'];
export const TICKET_STATUSES = ['WAITING', 'CALLED', 'SERVING', 'COMPLETED', 'CANCELLED', 'NO_SHOW', 'EXPIRED'];
export const todayDhaka = () => new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Dhaka', year: 'numeric', month: '2-digit', day: '2-digit' }).format(new Date());
export function dateDisplay(value) { if (!value) return '—'; const d = new Date(value); return Number.isNaN(d.getTime()) ? String(value) : new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'Asia/Dhaka' }).format(d); }
export function timeDisplay(value) { if (!value) return '—'; const d = new Date(value); return Number.isNaN(d.getTime()) ? '—' : new Intl.DateTimeFormat('en-US', { hour: 'numeric', minute: '2-digit', hour12: true, timeZone: 'Asia/Dhaka' }).format(d); }
export function duration(value) { if (value == null) return '—'; const n = Math.round(Number(value)); if (!Number.isFinite(n)) return '—'; return n >= 60 ? `${Math.floor(n/60)}m ${n%60}s` : `${n}s`; }
export function slugify(value) { return String(value || '').toLowerCase().normalize('NFKD').replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g,'').slice(0, 80); }
export function listResults(result) { if (Array.isArray(result)) return result; if (Array.isArray(result?.results)) return result.results; return []; }
export const statusLabel = (status) => ({ NO_SHOW: 'No-show', WAITING: 'Waiting', CALLED: 'Called', SERVING: 'Serving', COMPLETED: 'Completed', CANCELLED: 'Cancelled', EXPIRED: 'Expired', OPEN: 'Open', CLOSED: 'Closed' }[status] || status || 'Unknown');
export function membershipFor(user, businessId, business) {
  const all = user?.memberships || user?.business_memberships || user?.businesses || [];
  const found = all.find(m => Number(m.business?.id ?? m.business_id ?? m.business) === Number(businessId));
  return found || (business?.role ? {role:business.role, branch:business.branch ?? business.branch_id ?? null, is_active:true} : null);
}
export function branchIdOf(membership) { const branch = membership?.branch; return branch && typeof branch === 'object' ? branch.id : branch ?? membership?.branch_id ?? null; }
export function roleCanManage(role) { return role === 'OWNER' || role === 'MANAGER'; }
export function isAuthorizedBranch(role, membership, branchId) { return role === 'OWNER' || !branchIdOf(membership) || Number(branchIdOf(membership)) === Number(branchId); }
export function businessParam(businessId, params={}) { return {...params, business:businessId}; }
