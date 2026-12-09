import { SAMPLE_BRANCHES, eligibleSampleStaff, catalogSummary, activeSamplePackages } from './customer-preview.mjs';
// Sample-only scheduling data. Never use this module to reserve a live resource.
export const SAMPLE_DATE = '2026-12-02';
export const SLOT_TIMES = ['09:00', '09:30', '10:00', '10:30', '11:00', '11:30', '12:00', '12:30', '14:00', '14:30', '15:00', '15:30'];
export const APPOINTMENT_SERVICES = [
  { id: 'combo', name: 'Hair care combo', minutes: 45, price: 650, savings: 50 },
  { id: 'haircut', name: 'Haircut', minutes: 30, price: 500, savings: 0 },
  { id: 'wash', name: 'Hair wash', minutes: 15, price: 200, savings: 0 },
];
export const SAMPLE_OPERATORS = [
  { id: 'rafi', name: 'Rafi Hasan', resource: 'Counter 1' },
  { id: 'sumi', name: 'Sumi Akter', resource: 'Counter 2' },
];
export const SAMPLE_APPOINTMENTS = [
  { id: 'AP-104', date: '2026-12-02', time: '10:00', service: 'combo', staff: 'rafi', status: 'Reserved' },
  { id: 'AP-105', date: '2026-12-02', time: '09:00', service: 'haircut', staff: 'sumi', status: 'Completed' },
  { id: 'AP-106', date: '2026-12-01', time: '10:30', service: 'haircut', staff: 'rafi', status: 'Reserved' },
  { id: 'AP-107', date: '2026-12-03', time: '09:30', service: 'wash', staff: 'sumi', status: 'Reserved' },
  { id: 'AP-108', date: '2026-12-04', time: '11:00', service: 'haircut', staff: 'rafi', status: 'Reserved' },
  { id: 'AP-109', date: '2026-11-30', time: '09:00', service: 'haircut', staff: 'rafi', status: 'Reserved' },
];

export function dateOffset(date, days) {
  const value = new Date(`${date}T12:00:00Z`);
  value.setUTCDate(value.getUTCDate() + days);
  return value.toISOString().slice(0, 10);
}

export function calendarDays(date, view) {
  const value = new Date(`${date}T12:00:00Z`);
  if (view === 'Day') return [date];
  if (view === 'Week') {
    const monday = dateOffset(date, -((value.getUTCDay() + 6) % 7));
    return Array.from({ length: 7 }, (_, index) => dateOffset(monday, index));
  }
  const start = `${date.slice(0, 7)}-01`;
  const count = new Date(Date.UTC(value.getUTCFullYear(), value.getUTCMonth() + 1, 0)).getUTCDate();
  return Array.from({ length: count }, (_, index) => dateOffset(start, index));
}

export function shiftCalendar(date, view, direction) {
  if (view !== 'Month') return dateOffset(date, direction * (view === 'Week' ? 7 : 1));
  const value = new Date(`${date.slice(0, 7)}-01T12:00:00Z`);
  value.setUTCMonth(value.getUTCMonth() + direction);
  return value.toISOString().slice(0, 10);
}

export function serviceFor(id) {
  return APPOINTMENT_SERVICES.find((service) => service.id === id);
}

export function operatorFor(id) {
  return SAMPLE_OPERATORS.find((operator) => operator.id === id);
}

export function minuteOf(time) {
  const [hours, minutes] = time.split(':').map(Number);
  return hours * 60 + minutes;
}

export function sampleSlotAvailable({ date, time, staff, service, excludeId }, appointments = SAMPLE_APPOINTMENTS) {
  if (!SLOT_TIMES.includes(time) || !operatorFor(staff) || !serviceFor(service)) return false;
  if (!/^\d{4}-\d{2}-\d{2}$/.test(date) || date < SAMPLE_DATE || date > dateOffset(SAMPLE_DATE, 14)) return false;
  const parsed = new Date(`${date}T12:00:00Z`);
  if (!Number.isFinite(parsed.getTime()) || parsed.toISOString().slice(0, 10) !== date) return false;
  const start = minuteOf(time);
  const end = start + serviceFor(service).minutes;
  // Sample operating windows with lunch break.
  if (![[540, 780], [840, 960]].some(([open, close]) => start >= open && end <= close)) return false;
  return !appointments.some((item) => {
    if (item.id === excludeId || item.date !== date || !['Reserved', 'Checked in'].includes(item.status)) return false;
    if (item.staff !== staff && operatorFor(item.staff)?.resource !== operatorFor(staff)?.resource) return false;
    const otherStart = minuteOf(item.time);
    const otherEnd = otherStart + serviceFor(item.service).minutes;
    return start < otherEnd && otherStart < end;
  });
}

export function eligibleAppointments(records) {
  return records.filter((item) => item.status === 'Reserved').map((item) => item.id);
}

// Multi-stage sample reservation: each stage consumes a qualified operator and resource.
export const APPOINTMENT_SKILLS = Object.freeze({
  rafi: ['haircut', 'wash', 'beard'],
  sumi: ['haircut', 'wash', 'facial'],
});

export function appointmentSelection(ids, packageSelected) {
  const included = packageSelected ? ['haircut', 'wash'] : [];
  const options = [
    ...APPOINTMENT_SERVICES.filter((service) => service.id !== 'combo'),
    { id: 'beard', name: 'Beard trim', minutes: 20, price: 250 },
    { id: 'facial', name: 'Facial', minutes: 45, price: 1200 },
  ];
  const stages = options.filter((item) => [...included, ...ids].includes(item.id));
  const savings = packageSelected ? 50 : 0;
  return { stages, name: stages.map((item) => item.name).join(' + '), minutes: stages.reduce((sum, item) => sum + item.minutes, 0), price: stages.reduce((sum, item) => sum + item.price, 0) - savings, savings };
}

export function appointmentStaffOptions(ids) {
  return SAMPLE_OPERATORS.filter((item) => ids.length > 0 && ids.every((id) => APPOINTMENT_SKILLS[item.id].includes(id)));
}

export function multiStageSlotAvailable({ date, time, stages, staffByService, excludeId }, appointments = SAMPLE_APPOINTMENTS) {
  if (!stages?.length || !SLOT_TIMES.includes(time) || !/^\d{4}-\d{2}-\d{2}$/.test(date) || date < SAMPLE_DATE || date > dateOffset(SAMPLE_DATE, 14)) return false;
  const parsed = new Date(`${date}T12:00:00Z`);
  if (!Number.isFinite(parsed.getTime()) || parsed.toISOString().slice(0, 10) !== date) return false;
  let start = minuteOf(time);
  for (const stage of stages) {
    const staff = staffByService[stage.id];
    const operator = operatorFor(staff);
    if (!operator || !APPOINTMENT_SKILLS[staff].includes(stage.id) || !Number.isFinite(stage.minutes) || stage.minutes <= 0) return false;
    const end = start + stage.minutes;
    if (![[540, 780], [840, 960]].some(([open, close]) => start >= open && end <= close)) return false;
    const conflict = appointments.some((item) => {
      if (item.id === excludeId || item.date !== date || !['Reserved', 'Checked in'].includes(item.status)) return false;
      if (item.staff !== staff && operatorFor(item.staff)?.resource !== operator.resource) return false;
      const otherStart = minuteOf(item.time);
      const otherEnd = otherStart + (serviceFor(item.service)?.minutes ?? Infinity);
      return start < otherEnd && otherStart < end;
    });
    if (conflict) return false;
    start = end;
  }
  return true;
}

export function sampleArrivalAllowed(offsetMinutes, early = 15, late = 10) {
  return Number.isFinite(offsetMinutes) && offsetMinutes >= -early && offsetMinutes <= late;
}

// Shared, synthetic policy. Existing live endpoints and historical fixtures are unchanged.
export const DEFAULT_APPOINTMENT_POLICY = Object.freeze({
  durationMode: 'service', capacity: 4, minAdvance: 1, maxAdvance: 14,
  cancelCutoff: 2, rescheduleCutoff: 2, early: 15, late: 10,
  noShow: 15, walkIn: 50, reasonRequired: true,
  opens: '09:00', closes: '16:00', breakFrom: '13:00', breakTo: '14:00',
  operators: { rafi: true, sumi: true },
  staffHours: { rafi: { from: '09:00', to: '16:00', resource: 'Counter 1' }, sumi: { from: '09:00', to: '16:00', resource: 'Counter 2' } },
  resources: { 'Counter 1': true, 'Counter 2': true },
});
export function appointmentPolicyErrors(policy) {
  const errors = [];
  for (const [key, min, max] of [['capacity',1,50],['minAdvance',0,720],['maxAdvance',1,90],['cancelCutoff',0,720],['rescheduleCutoff',0,720],['early',0,120],['late',0,120],['noShow',0,1440],['walkIn',0,100]]) {
    if (String(policy[key]).trim() === '' || !Number.isInteger(Number(policy[key])) || Number(policy[key]) < min || Number(policy[key]) > max) errors.push(`${key}: enter a whole number from ${min} to ${max}.`);
  }
  if (Number(policy.minAdvance) > Number(policy.maxAdvance) * 24) errors.push('Minimum advance exceeds maximum advance.');
  if (Number(policy.noShow) < Number(policy.late)) errors.push('No-show threshold cannot precede the late arrival limit.');
  const times = ['opens','breakFrom','breakTo','closes'];
  if (!times.every(key => /^([01]\d|2[0-3]):[0-5]\d$/.test(policy[key])) || !(policy.opens < policy.breakFrom && policy.breakFrom < policy.breakTo && policy.breakTo < policy.closes)) errors.push('Hours and break must be in chronological order.');
  if (!['service','fixed'].includes(policy.durationMode)) errors.push('Choose a valid duration mode.');
  for (const operator of SAMPLE_OPERATORS) {
    const shift = policy.staffHours?.[operator.id];
    if (shift && (!/^([01]\d|2[0-3]):[0-5]\d$/.test(shift.from) || !/^([01]\d|2[0-3]):[0-5]\d$/.test(shift.to) || shift.from >= shift.to || !SAMPLE_OPERATORS.some(item => item.resource === shift.resource))) errors.push(`${operator.name}: invalid sample schedule or resource.`);
  }
  return errors;
}
export function policySlots(policy) {
  if (appointmentPolicyErrors(policy).length) return [];
  const times = [];
  for (let start = minuteOf(policy.opens); start < minuteOf(policy.closes); start += 30) {
    if (start >= minuteOf(policy.breakFrom) && start < minuteOf(policy.breakTo)) continue;
    times.push(`${String(Math.floor(start / 60)).padStart(2,'0')}:${String(start % 60).padStart(2,'0')}`);
  }
  return times;
}
export function policySelection(selection, policy) {
  const stages = selection.stages.map(stage => ({ ...stage, minutes: policy.durationMode === 'fixed' ? Math.ceil(stage.minutes / 30) * 30 : stage.minutes }));
  return { ...selection, stages, minutes: stages.reduce((sum, stage) => sum + stage.minutes, 0) };
}
export function policySlotAvailable({date,time,stages,staffByService,excludeId,branch}, policy, appointments = SAMPLE_APPOINTMENTS) {
  if (!stages?.length || !policySlots(policy).includes(time) || !/^\d{4}-\d{2}-\d{2}$/.test(date)) return false;
  const instant = Date.parse(`${date}T${time}:00Z`);
  if (!Number.isFinite(instant) || new Date(instant).toISOString().slice(0,10) !== date) return false;
  const advance = (instant - Date.parse(`${SAMPLE_DATE}T08:00:00Z`)) / 3600000;
  if (advance < Number(policy.minAdvance) || advance > Number(policy.maxAdvance) * 24) return false;
  const capacity = Math.floor(Number(policy.capacity) * (100 - Number(policy.walkIn)) / 100);
  if (capacity < 1) return false;
  const branchRecord = branch ? SAMPLE_BRANCHES.find(item => item.label === branch || item.id === branch) : null;
  if (branch && (!branchRecord?.available || !stages.every(stage => branchRecord.services.includes(stage.id)))) return false;
  const records = appointments.filter(item => item.id !== excludeId && item.date === date && (!branch || !item.branch || item.branch === branch || item.branch === branchRecord?.label || item.branch === branchRecord?.id) && ['Reserved','Checked in'].includes(item.status));
  let start = minuteOf(time);
  const intervals = records.flatMap(item => {
    let begin = minuteOf(item.time);
    const details = item.summary?.stages || [{ id: item.service, minutes: serviceFor(item.service)?.minutes ?? Infinity }];
    return details.map(stage => {
      const end = begin + stage.minutes;
      const intervalStaff = item.staffByService?.[stage.id] || item.staff;
      const interval = { start: begin, end, staff: intervalStaff, resource: item.resourcesByService?.[stage.id] || item.policy?.staffHours?.[intervalStaff]?.resource || operatorFor(intervalStaff)?.resource, id: item.id };
      begin = end;
      return interval;
    });
  });
  for (const stage of stages) {
    const staff = staffByService[stage.id];
    const operator = operatorFor(staff);
    if (!operator || !policy.operators?.[staff] || !APPOINTMENT_SKILLS[staff]?.includes(stage.id) || !Number.isFinite(stage.minutes) || stage.minutes <= 0) return false;
    if (branchRecord && !eligibleSampleStaff([stage.id], 'best-fit', branchRecord.id).some(item => item.id === staff)) return false;
    const shift = policy.staffHours?.[staff];
    const resource = shift?.resource || operator.resource;
    if (policy.resources?.[resource] === false) return false;
    const end = start + stage.minutes;
    if (shift && (start < minuteOf(shift.from) || end > minuteOf(shift.to))) return false;
    if (![[minuteOf(policy.opens),minuteOf(policy.breakFrom)],[minuteOf(policy.breakTo),minuteOf(policy.closes)]].some(([a,b]) => start >= a && end <= b)) return false;
    const overlaps = intervals.filter(other => start < other.end && other.start < end);
    if (new Set(overlaps.map(other => other.id)).size >= capacity || overlaps.some(other => other.staff === staff || other.resource === resource)) return false;
    start = end;
  }
  return true;
}

export function sampleAppointmentCatalogSelection(ids, packageId, packages, branch) {
  const branchRecord = SAMPLE_BRANCHES.find(item => item.label === branch || item.id === branch);
  if (!branchRecord?.available) return null;
  const validPackages = activeSamplePackages(packages, branchRecord.id);
  if (packageId && !validPackages.some(item => item.id === packageId)) return null;
  if (!ids.every(id => branchRecord.services.includes(id))) return null;
  const summary = catalogSummary(ids, packageId ? [packageId] : [], packages, branchRecord.id);
  return { stages: summary.services, name: summary.services.map(item => item.name).join(' + '), minutes: summary.minutes, price: summary.total, savings: summary.savings };
}

export function appointmentResourceSnapshot(stages, staffByService, policy) {
  return Object.fromEntries(stages.map(stage => [stage.id, policy.staffHours?.[staffByService[stage.id]]?.resource || operatorFor(staffByService[stage.id])?.resource || null]));
}

export function updateSampleReservation(records, reservation, action, options = {}) {
  if (!reservation || reservation.status !== 'Reserved') return records;
  const current = records.find(item => item.id === reservation.id);
  if (!current || current.status !== 'Reserved' || current.date !== reservation.date || current.time !== reservation.time || (current.revision || 0) !== (reservation.revision || 0)) return records;
  if (action === 'reschedule') {
    if (!options.consent || !options.valid || options.fail) return records;
    if (options.policy && !policySlotAvailable({ ...current, ...options.replacement, stages: current.summary?.stages, excludeId: current.id }, options.policy, records)) return records;
    return records.map(item => item.id === reservation.id ? { ...item, ...options.replacement, id: item.id, summary: item.summary, policy: item.policy, status: 'Reserved', revision: (item.revision || 0) + 1 } : item);
  }
  const status = { cancel: 'Cancelled', 'no-show': 'No-show', checkin: 'Checked in' }[action];
  if (!status || options.valid !== true) return records;
  return records.map(item => item.id === reservation.id ? { ...item, status } : item);
}


export function createSampleReservation(records, reservation, policy) {
  if (records.some(item => item.id === reservation.id)) return records;
  if (!policySlotAvailable({ ...reservation, stages: reservation.summary?.stages }, policy, records)) return records;
  return [...records, { ...reservation, revision: 0 }];
}
