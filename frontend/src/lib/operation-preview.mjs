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

export const SAMPLE_OPERATOR_NAMES = ['Example operator A', 'Example operator B', 'Example operator C'];
export const SAMPLE_SKILLS = ['Haircut', 'Hair wash', 'Facial'];

export function sampleOperatorProfile(profiles, branch, operator) {
  return profiles[`${branch}:${operator}`] || {
    skills: operator === SAMPLE_OPERATOR_NAMES[0] ? ['Haircut', 'Hair wash'] : operator === SAMPLE_OPERATOR_NAMES[1] ? ['Facial'] : [...SAMPLE_SKILLS],
    state: 'Off shift', busy: false, service: '', counter: '',
  };
}

export function sampleOperatorReadiness({ profile, shift, time, counter, resources, skill }) {
  if (!counter || !profile || !shift || !time || !skill) return { eligible: false, reason: 'Sample assignment or schedule not configured' };
  if (!profile.skills?.includes(skill)) return { eligible: false, reason: 'Skill not configured' };
  if (profile.state !== 'Available' || profile.busy) return { eligible: false, reason: 'Operator off shift, on break or busy' };
  if (!shiftDraftValid(shift) || time < shift.start || time >= shift.end || (shift.breakStart && time >= shift.breakStart && time < shift.breakEnd)) return { eligible: false, reason: 'Outside working interval or scheduled break' };
  if (time < counter.from || time >= counter.to) return { eligible: false, reason: 'Counter outside sample hours' };
  if (!Array.isArray(resources) || counter.resources.some(name => !resources.some(item => item.name === name && item.status === 'Available'))) return { eligible: false, reason: 'Required sample resource unavailable' };
  return { eligible: true, reason: 'Eligible in isolated sample' };
}

export function sampleHandover(profiles, branch, original, replacement, context) {
  const source = sampleOperatorProfile(profiles, branch, original);
  const target = sampleOperatorProfile(profiles, branch, replacement);
  if (original === replacement || !source.busy || source.state !== 'Available' || !context.consent || context.fail || !context.eligible || !target.skills.includes(source.service) || target.state !== 'Available' || target.busy) return profiles;
  return { ...profiles,
    [`${branch}:${original}`]: { ...source, state: 'Off shift', busy: false, counter: '', service: '' },
    [`${branch}:${replacement}`]: { ...target, busy: true, counter: source.counter, service: source.service },
  };
}

// Shift overlap is checked across branches for the same synthetic operator/day.
export function sampleShiftConflict(schedule, branch, operator, day, draft) {
  return Object.entries(schedule).some(([key, shift]) => key !== `${branch}:${operator}:${day}` && key.endsWith(`:${operator}:${day}`) && draft.start < shift.end && shift.start < draft.end);
}

export function sampleCounterOccupied(profiles, branch, counterId, exceptOperator = null) {
  return Object.entries(profiles).some(([key, profile]) => key.startsWith(`${branch}:`) && key !== `${branch}:${exceptOperator}` && profile.busy && String(profile.counter) === String(counterId));
}
