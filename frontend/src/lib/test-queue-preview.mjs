// Isolated synthetic queue: no production record, endpoint, or launch capability.
export function emptyTestQueue() {
  return { tickets: [], next: 1, events: [], exercised: [] };
}

export function testQueueAction(state, action, id) {
  const record = state.tickets.find(ticket => ticket.id === id);
  if (action === 'join') {
    const ticket = { id: `TEST-${state.next}`, status: 'WAITING' };
    return { ...state, next: state.next + 1, tickets: [...state.tickets, ticket], events: [...state.events, `${ticket.id} joined`], exercised: [...new Set([...state.exercised, action])] };
  }
  const occupied = state.tickets.some(ticket => ['CALLED', 'SERVING'].includes(ticket.status));
  const target = action === 'call' ? state.tickets.find(ticket => ticket.status === 'WAITING') : record;
  const transitions = { call: ['WAITING', 'CALLED'], start: ['CALLED', 'SERVING'], complete: ['SERVING', 'COMPLETED'], cancel: ['WAITING', 'CANCELLED'], 'no-show': ['CALLED', 'NO_SHOW'] };
  const pair = transitions[action];
  if (!target || !pair || target.status !== pair[0] || (action === 'call' && occupied)) return state;
  return { ...state, tickets: state.tickets.map(ticket => ticket.id === target.id ? { ...ticket, status: pair[1] } : ticket), events: [...state.events, `${target.id}: ${pair[0]} → ${pair[1]}`], exercised: [...new Set([...state.exercised, action])] };
}

export function testQueueReview(state, checks) {
  const passed = ['join', 'call', 'start', 'complete', 'cancel', 'no-show'].every(action => state.exercised.includes(action));
  return { passed, missing: checks.filter(check => check.value !== true).map(check => check.label), launchAuthorized: false };
}
