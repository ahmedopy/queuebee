// Pure sample configuration and transitions; never send these objects to a live API.
export const COUNTER_DRAFT = Object.freeze({ type: 'Physical', queue: 'Shared', classification: 'Regular', capacity: '1', from: '09:00', to: '20:00', operators: [], resources: [] });

export function counterDraftErrors(draft) {
  const errors = [];
  if (!Number.isInteger(Number(draft.capacity)) || Number(draft.capacity) < 1) errors.push('Capacity must be a positive whole number.');
  if (!draft.from || !draft.to || draft.from >= draft.to) errors.push('Choose valid same-day operating hours.');
  if (draft.type === 'Virtual' && draft.resources.includes('Treatment room')) errors.push('A virtual counter cannot reserve a treatment room in this sample.');
  return errors;
}

export function shiftDraftValid(draft) {
  return Boolean(draft.start && draft.end && draft.start < draft.end &&
    ((!draft.breakStart && !draft.breakEnd) || (draft.breakStart && draft.breakEnd && draft.start <= draft.breakStart && draft.breakStart < draft.breakEnd && draft.breakEnd <= draft.end)));
}

export function operatorTransition(state, action, { busy = false, consent = false, qualified = false } = {}) {
  if (state === 'Off shift' && action === 'Check in') return 'Available';
  if (state === 'On break' && action === 'Resume') return 'Available';
  if (state === 'Available' && ['Scheduled break', 'Unscheduled break'].includes(action) && !busy) return 'On break';
  if (state === 'Available' && action === 'Check out' && !busy) return 'Off shift';
  if (state === 'Available' && action === 'Handover' && busy && consent && qualified) return 'Off shift';
  return state;
}
