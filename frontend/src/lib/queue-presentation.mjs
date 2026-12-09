// Presentation helpers only. The server remains responsible for routing,
// eligibility, authorization and all ticket transitions.
export const ACTIVE_QUEUE_STATES = ['WAITING', 'CALLED', 'SERVING'];

const PREVIEW_ACTIONS = {
  WAITING: ['transfer', 'hold', 'cancel', 'specific-call'],
  CALLED: ['recall', 'return', 'cancel'],
  HOLD: ['resume', 'cancel'],
  SERVING: ['handover', 'terminate'],
};

export const PREVIEW_LABELS = {
  transfer: 'Transfer waiting tickets',
  hold: 'Hold waiting tickets',
  resume: 'Resume held ticket',
  cancel: 'Cancel tickets',
  'specific-call': 'Call specific ticket',
  recall: 'Recall ticket',
  return: 'Return to queue',
  handover: 'Service handover',
  terminate: 'Terminate service',
};

export function ticketToken(ticket) {
  return ticket.display_token || `${ticket.prefix_snapshot}-${String(ticket.number).padStart(3, '0')}`;
}

export function ticketService(ticket) {
  return String(ticket.service_name || ticket.service || 'Service');
}

export function filterQueueTickets(tickets, { status = '', service = '', counter = '' } = {}) {
  return tickets.filter((ticket) =>
    (!status || ticket.status === status) &&
    (!service || ticketService(ticket) === service) &&
    (!counter || (counter === 'unassigned' ? ticket.counter == null : String(ticket.counter) === counter)),
  );
}

export function queueCounts(tickets, date) {
  const counts = { WAITING: 0, CALLED: 0, SERVING: 0, COMPLETED: 0 };
  const seen = new Set();

  for (const ticket of tickets) {
    if (seen.has(String(ticket.id))) continue;
    seen.add(String(ticket.id));
    if (ACTIVE_QUEUE_STATES.includes(ticket.status)) counts[ticket.status] += 1;
    if (ticket.status === 'COMPLETED' && ticket.local_date === date) counts.COMPLETED += 1;
  }

  return counts;
}

export function previewActions(ticket) {
  return PREVIEW_ACTIONS[ticket?.status] || [];
}

export function bulkPreviewImpact(tickets, selectedIds, action) {
  const ids = new Set(selectedIds.map(String));
  const affected = [];
  const skipped = [];

  for (const ticket of tickets) {
    if (!ids.has(String(ticket.id))) continue;
    if (['transfer', 'hold', 'cancel'].includes(action) &&
      ['WAITING', 'CALLED'].includes(ticket.status) && previewActions(ticket).includes(action)) {
      affected.push(ticket);
    } else {
      skipped.push(ticket);
    }
    ids.delete(String(ticket.id));
  }

  return { affected, skipped, missing: ids.size };
}

export function elapsedMinutes(createdAt, observedAt) {
  const start = Date.parse(createdAt);
  const end = Number(observedAt);
  if (!Number.isFinite(start) || !Number.isFinite(end) || end < start) return '—';
  return `${Math.floor((end - start) / 60000)} min`;
}

export function exceptionDestination(ticket, counter, readiness, occupied) {
  if (!counter || ticket?.branch == null || counter.branch == null) return 'Unknown branch';
  if (String(ticket.branch) !== String(counter.branch)) return 'Blocked · different branch';
  if (counter.is_active === false || counter.is_open === false) return 'Blocked · inactive or closed counter';
  if (counter.is_active !== true || counter.is_open !== true) return 'Unknown counter state';
  if (occupied) return 'Blocked · occupied counter';
  if (!Array.isArray(readiness?.eligible_services)) return 'Unknown service eligibility';
  if (!readiness.eligible_services.includes(ticketService(ticket))) return 'Blocked · incompatible service';
  return 'Unknown capacity / staff · backend validation required';
}

export function uniqueWaitingCount(tickets) {
  return new Set(tickets.filter(ticket => ticket.status === 'WAITING').map(ticket => String(ticket.id))).size;
}
