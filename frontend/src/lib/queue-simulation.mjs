import { previewActions, exceptionDestination, ticketService } from './queue-presentation.mjs';

// Synthetic impact evaluation. Never dispatch these objects to a queue API.
const nextState = Object.freeze({ hold: 'HOLD', resume: 'WAITING', cancel: 'CANCELLED', return: 'WAITING', recall: 'CALLED', transfer: 'WAITING', 'specific-call': 'CALLED', handover: 'SERVING', terminate: 'TERMINATED' });
export function simulateException(ticket, action, scenario = {}) {
  const original = { ...ticket };
  const blocked = reason => ({ state: 'Blocked', reason, original, proposed: original });
  const unknown = reason => ({ state: 'Unknown', reason, original, proposed: original });
  if (!previewActions(ticket).includes(action)) return blocked('Action is not valid for the current ticket state');
  if (!String(scenario.reason || '').trim()) return blocked('A reason is required');
  if (['transfer', 'specific-call', 'handover'].includes(action)) {
    const destination = exceptionDestination(ticket, scenario.counter, scenario.readiness, scenario.occupied);
    if (destination.startsWith('Blocked')) return blocked(destination);
    if (destination !== 'Unknown capacity / staff · backend validation required') return unknown(destination);
    if (scenario.capacity === 'full') return blocked('Sample capacity is full');
    if (scenario.capacity !== 'available' || scenario.qualified !== true) return unknown('Sample capacity and qualified staff must be confirmed');
    if (['transfer', 'handover'].includes(action) && scenario.consent !== true) return blocked('Customer consent required before confirmed staff change');
  }
  if (scenario.fail) return blocked('Simulated failure · original sample retained');
  const proposed = { ...ticket, status: nextState[action] };
  if (['transfer','specific-call','handover'].includes(action)) proposed.counter = scenario.counter.id;
  if (['return', 'resume', 'hold'].includes(action)) proposed.counter = null;
  // Preserve the original ticket timestamp; the local ordering helper applies the selected policy.
  if (['return', 'resume'].includes(action)) {
    proposed.sampleQueuePosition = scenario.position === 'tail' ? 'End of eligible sample queue' : 'Original FIFO position';
  }
  if (action === 'recall' || action === 'specific-call') {
    proposed.sampleCallEvent = (ticket.sampleCallEvent || 0) + 1;
  }
  proposed.sampleEvents = [...(ticket.sampleEvents || []), { action, reason: scenario.reason, from: ticket.status, to: proposed.status }];
  return { state: 'Sample eligible', reason: 'Local scenario only; production validation required', original, proposed };
}

export function counterBulkImpact(counters, mappings, offerings, services, ids, action, occupiedIds = null) {
  const selected = new Set(ids.map(String));
  const removing = ['Close selected', 'Deactivate selected', 'Archive selected'].includes(action);
  const affected = counters.filter(counter => selected.has(String(counter.id)));
  const rows = affected.map(counter => {
    if (typeof counter.is_active !== 'boolean' || typeof counter.is_open !== 'boolean') return { id: counter.id, result: 'Unknown' };
    if (action === 'Open selected' && !counter.is_active) return { id: counter.id, result: 'Blocked · inactive' };
    if ((action === 'Open selected' && counter.is_open) || (action === 'Close selected' && !counter.is_open) || (action === 'Activate selected' && counter.is_active) || (action === 'Deactivate selected' && !counter.is_active)) return { id: counter.id, result: 'No change' };
    if (removing && occupiedIds?.includes(String(counter.id))) return { id: counter.id, result: 'Blocked · occupied' };
    return { id: counter.id, result: 'Unknown · server validation required' };
  });
  const risks = [];
  if (removing && [mappings, offerings, services].every(Array.isArray)) {
    for (const offering of offerings) {
      if (offering.is_active !== true || !services.some(service => String(service.id) === String(offering.service) && service.is_active === true)) continue;
      const eligible = new Set(mappings.filter(mapping => mapping.is_active === true && String(mapping.branch_service) === String(offering.id) && counters.some(counter => String(counter.id) === String(mapping.counter) && String(counter.branch) === String(offering.branch) && counter.is_active === true && (action !== 'Close selected' || counter.is_open === true))).map(mapping => String(mapping.counter)));
      if (eligible.size && [...eligible].every(id => selected.has(id))) risks.push(offering.name || offering.service_name || `Offering ${offering.id}`);
    }
  }
  return { rows, risks, missing: selected.size - affected.length };
}

// Batch simulation shares a destination budget. No real queue is modified.
export function simulateExceptionBatch(tickets, action, scenario = {}) {
  let remaining = scenario.capacity === 'available' ? Number(scenario.remainingCapacity ?? 1) : 0;
  if (!Number.isInteger(remaining) || remaining < 0 || remaining > 100) remaining = 0;
  const ordered = [...new Map(tickets.map(ticket => [String(ticket.id), ticket])).values()].sort((a, b) => String(a.created_at || '').localeCompare(String(b.created_at || '')) || String(a.id).localeCompare(String(b.id), undefined, { numeric: true }));
  return ordered.map(ticket => {
    const needsDestination = ['transfer', 'specific-call', 'handover'].includes(action);
    const result = simulateException(ticket, action, { ...scenario, capacity: needsDestination && scenario.capacity === 'available' && remaining < 1 ? 'full' : scenario.capacity });
    if (needsDestination && result.state === 'Sample eligible') remaining -= 1;
    if (['specific-call', 'handover'].includes(action) && result.state === 'Sample eligible') remaining = 0;
    return result;
  });
}

// Position among loaded same-branch/service records only, never a live queue position.
export function sampleWaitingOrder(tickets, updates, reference) {
  if (reference?.branch == null || !reference.service_name && reference.service == null) return null;
  const records = new Map([...tickets, ...updates].map(ticket => [String(ticket.id), ticket]));
  const waiting = [...records.values()].filter(ticket => ticket.status === 'WAITING' &&
    String(ticket.branch) === String(reference.branch) && ticketService(ticket) === ticketService(reference));
  if (waiting.some(ticket => !Number.isFinite(Date.parse(ticket.created_at)))) return null;
  return waiting.sort((a, b) => {
    const tail = ticket => Number(ticket.sampleQueuePosition === 'End of eligible sample queue');
    return tail(a) - tail(b) || Date.parse(a.created_at) - Date.parse(b.created_at) ||
      String(a.id).localeCompare(String(b.id), undefined, { numeric: true });
  }).map(ticket => String(ticket.id));
}
