// Illustrative fixtures only. Never use these values for a production request.
export const sampleServices = [
  { id: 'haircut', name: 'Haircut', price: 500, minutes: 30 },
  { id: 'wash', name: 'Hair wash', price: 200, minutes: 15 },
  { id: 'beard', name: 'Beard trim', price: 250, minutes: 20 },
  { id: 'facial', name: 'Facial', price: 1200, minutes: 45 },
];

export const samplePackage = { name: 'Hair care combo', ids: ['haircut', 'wash'], price: 650 };

export function individualChoices(ids, packageSelected) {
  const allowed = sampleServices.filter((service) => !packageSelected || !samplePackage.ids.includes(service.id));
  return [...new Set(ids)].filter((id) => allowed.some((service) => service.id === id));
}

export function sampleSummary(ids, packageSelected) {
  const individual = individualChoices(ids, packageSelected);
  const included = packageSelected ? samplePackage.ids : [];
  const services = sampleServices.filter((service) => individual.includes(service.id) || included.includes(service.id));
  const subtotal = services.reduce((sum, service) => sum + service.price, 0);
  const savings = packageSelected ? sampleServices.filter((service) => included.includes(service.id)).reduce((sum, service) => sum + service.price, 0) - samplePackage.price : 0;
  return {
    services,
    subtotal,
    savings,
    total: subtotal - savings,
    minutes: services.reduce((sum, service) => sum + service.minutes, 0),
  };
}

export const sampleStaff = [
  { id: 'rafi', name: 'Rafi Hasan', skills: ['haircut', 'wash', 'beard'], rating: 4.9, reviews: 36, wait: 15, available: true, branches: ['dhanmondi', 'uttara'] },
  { id: 'sumi', name: 'Sumi Akter', skills: ['haircut', 'wash', 'facial'], rating: 4.8, reviews: 42, wait: 8, available: true, branches: ['dhanmondi', 'gulshan'] },
  { id: 'arif', name: 'Arif Hasan', skills: ['beard', 'facial'], rating: null, reviews: 0, wait: 5, available: true, branches: ['dhanmondi', 'gulshan'] },
];

export function eligibleSampleStaff(ids, mode = 'best-fit', branchId = null, time = '10:00') {
  const options = sampleStaff.filter((staff) => ids.length && staff.available && (!branchId || staff.branches.includes(branchId)) && time >= '09:00' && time < '17:00' && ids.every((id) => staff.skills.includes(id)));
  return options.sort((a, b) => mode === 'rated'
    ? (b.rating ?? -1) - (a.rating ?? -1) || b.reviews - a.reviews || a.id.localeCompare(b.id)
    : a.wait - b.wait || (mode === 'best-fit' ? (b.rating ?? 0) - (a.rating ?? 0) : 0) || a.id.localeCompare(b.id));
}

export function previewDiscount(original, type, value) {
  if (!Number.isFinite(original) || original < 0 || String(value).trim() === '' || !Number.isFinite(Number(value)) || Number(value) < 0) return null;
  const number = Number(value);
  if (type === 'percentage' && number > 100) return null;
  if (!['percentage', 'fixed'].includes(type)) return null;
  const discount = Math.min(original, type === 'percentage' ? original * number / 100 : number);
  return { discount, total: original - discount, percent: original ? discount / original * 100 : 0 };
}

export function sampleBonus(summary, scenario, verified) {
  const eligible = verified && scenario === 'new' && summary.total >= 500 && summary.services.length > 0;
  const bonus = eligible ? summary.total * 0.1 : 0;
  return { ...summary, bonus, finalTotal: summary.total - bonus };
}

// Shared synthetic catalog scenario. These IDs never refer to production records.
export const SAMPLE_BRANCHES = Object.freeze([
  { id: 'dhanmondi', label: 'Dhanmondi', services: ['haircut', 'wash', 'beard', 'facial'], available: true, capacity: 30, waiting: 8, travel: 8, distance: 1.2, wait: 10 },
  { id: 'gulshan', label: 'Gulshan', services: ['haircut', 'wash', 'facial'], available: true, capacity: 30, waiting: 12, travel: 24, distance: 4.1, wait: 5 },
  { id: 'uttara', label: 'Uttara', services: ['haircut', 'wash', 'beard'], available: false, capacity: 15, waiting: 0, travel: 40, distance: 8.2, wait: null },
]);
export const SAMPLE_CATALOG_DATE = '2026-12-06';
export const DEFAULT_SAMPLE_PACKAGES = Object.freeze([
  { id: 'hair-care', name: 'Hair care combo', services: ['haircut', 'wash'], branches: ['dhanmondi', 'gulshan'], discountType: 'fixed', discountValue: 50, validFrom: '', validUntil: '', order: 1, highlight: true, active: true },
  { id: 'grooming', name: 'Grooming combo', services: ['haircut', 'beard'], branches: ['dhanmondi', 'uttara'], discountType: 'fixed', discountValue: 100, validFrom: '', validUntil: '', order: 2, highlight: false, active: true },
  { id: 'facial-refresh', name: 'Facial refresh', services: ['facial', 'wash'], branches: ['gulshan'], discountType: 'fixed', discountValue: 100, validFrom: '', validUntil: '', order: 3, highlight: false, active: false },
]);
export const DEFAULT_SAMPLE_BONUS = Object.freeze({ enabled: true, type: 'percentage', value: 10, minimum: 500, from: '', until: '', stacking: true, services: sampleServices.map(row => row.id), branches: SAMPLE_BRANCHES.map(row => row.id) });

export function catalogTotals(ids, services = sampleServices) {
  const unique = [...new Set(ids)];
  const records = unique.map(id => services.find(row => row.id === id));
  const total = key => records.every(row => row && Number.isFinite(row[key]) && row[key] >= 0) ? records.reduce((sum, row) => sum + row[key], 0) : null;
  return { price: total('price'), duration: total('minutes') };
}

export function packageErrors(item, services = sampleServices, branches = SAMPLE_BRANCHES) {
  const errors = [];
  const { price } = catalogTotals(item.services, services);
  if (!item.name?.trim()) errors.push('Package name is required.');
  if (!item.services.length || !item.branches.length) errors.push('Select included services and applicable branches.');
  if (new Set(item.services).size !== item.services.length) errors.push('Duplicate included service.');
  if (item.branches.some(id => !branches.some(branch => branch.id === id && item.services.every(service => branch.services.includes(service))))) errors.push('Every included service must be offered at each selected branch.');
  if (!previewDiscount(price, item.discountType, item.discountValue) || (item.discountType === 'fixed' && Number(item.discountValue) > price)) errors.push('Discount must be non-negative and within the original price.');
  if (item.validFrom && item.validUntil && item.validFrom > item.validUntil) errors.push('Validity end must not precede start.');
  if (!Number.isInteger(Number(item.order)) || Number(item.order) < 1) errors.push('Display order must be a positive integer.');
  return errors;
}

export function activeSamplePackages(packages, branchId, date = SAMPLE_CATALOG_DATE) {
  return packages.filter(item => item.active && item.branches.includes(branchId) && !packageErrors(item).length && (!item.validFrom || item.validFrom <= date) && (!item.validUntil || item.validUntil >= date))
    .sort((a, b) => Number(b.highlight) - Number(a.highlight) || Number(a.order) - Number(b.order) || a.name.localeCompare(b.name) || a.id.localeCompare(b.id));
}

export function catalogSummary(ids, packageIds, packages, branchId) {
  const available = activeSamplePackages(packages, branchId);
  const selectedPackages = [];
  const included = new Set();
  for (const id of [...new Set(packageIds)]) {
    const item = available.find(row => row.id === id);
    if (!item || item.services.some(service => included.has(service))) continue;
    selectedPackages.push(item);
    item.services.forEach(service => included.add(service));
  }
  const branch = SAMPLE_BRANCHES.find(row => row.id === branchId);
  const services = sampleServices.filter(row => branch?.services.includes(row.id) && (included.has(row.id) || ids.includes(row.id)));
  const subtotal = services.reduce((sum, service) => sum + service.price, 0);
  const savings = selectedPackages.reduce((sum, item) => sum + previewDiscount(catalogTotals(item.services).price, item.discountType, item.discountValue).discount, 0);
  return { services, selectedPackages, subtotal, savings, total: subtotal - savings, minutes: services.reduce((sum, service) => sum + service.minutes, 0) };
}

export function bonusErrors(config) {
  const errors = [];
  if (!previewDiscount(100000000, config.type, config.value)) errors.push('Enter a valid bonus value.');
  if (String(config.minimum).trim() === '' || !Number.isFinite(Number(config.minimum)) || Number(config.minimum) < 0) errors.push('Minimum visit value must be non-negative.');
  if (config.from && config.until && config.from > config.until) errors.push('Validity dates are invalid.');
  if (!config.services.length || !config.branches.length) errors.push('Select applicable services and branches.');
  return errors;
}

export function configuredSampleBonus(summary, config, { scenario, verified, branchId, date = SAMPLE_CATALOG_DATE }) {
  const eligible = config.enabled && !bonusErrors(config).length && verified && ['new', 'previously-cancelled'].includes(scenario) &&
    summary.total >= Number(config.minimum) && summary.services.length > 0 && config.branches.includes(branchId) &&
    summary.services.every(service => config.services.includes(service.id)) && (!config.from || config.from <= date) && (!config.until || config.until >= date) &&
    (config.stacking || !summary.savings);
  const bonus = eligible ? previewDiscount(summary.total, config.type, config.value)?.discount || 0 : 0;
  return { ...summary, bonus, finalTotal: summary.total - bonus, bonusEligible: Boolean(eligible) };
}

export function sortSampleBranches(branches, mode, requestedServices = []) {
  const eligible = branches.filter(branch => requestedServices.every(id => branch.services.includes(id)));
  const score = branch => mode === 'Nearest' ? branch.distance : mode === 'Least wait' ? branch.wait ?? Infinity : (branch.wait ?? Infinity) + branch.travel;
  return [...eligible].sort((a, b) => Number(b.available && b.waiting < b.capacity) - Number(a.available && a.waiting < a.capacity) || score(a) - score(b) || a.id.localeCompare(b.id));
}

export function stageProgress(stages, index, phase) {
  return stages.map((stage, position) => ({ ...stage, status: position < index ? 'COMPLETED' : position === index ? phase : 'PENDING' }));
}

// Consistent completed-stage sample ratings used by both management and staff selection.
export const sampleReviews = Object.freeze(sampleStaff.flatMap(staff => Array.from({ length: staff.reviews }, (_, index) => ({
  id: `${staff.id}-review-${index + 1}`,
  staff: staff.id,
  service: staff.skills[index % staff.skills.length],
  rating: index < (staff.id === 'rafi' ? 4 : 8) ? 4 : 5,
  verified: true,
}))));

export function sampleBranchReplacement(confirmed, stageIndex, phase, branchId, { consent = false, fail = false } = {}) {
  if (!confirmed || !['WAITING','CALLED'].includes(phase) || !Number.isInteger(stageIndex) || stageIndex < 0) return { ok: false, reason: 'Current stage cannot transfer safely.' };
  const destination = SAMPLE_BRANCHES.find(branch => branch.id === branchId && branch.id !== confirmed.branchId);
  const pending = confirmed.summary.services.slice(stageIndex);
  if (!destination?.available || destination.waiting >= destination.capacity || !pending.length || !pending.every(service => destination.services.includes(service.id))) return { ok: false, reason: 'No compatible open sample branch.' };
  const assignments = pending.map(service => {
    const staff = eligibleSampleStaff([service.id], 'best-fit', branchId)[0];
    return staff && { service: service.id, staff: staff.id, name: staff.name, branchId };
  });
  if (assignments.some(item => !item)) return { ok: false, reason: 'No qualified sample staff for the remaining stages.' };
  if (!consent || fail) return { ok: false, reason: fail ? 'Simulated replacement failure; original retained.' : 'Explicit customer consent required.' };
  const next = [...confirmed.assignments.slice(0, stageIndex), ...assignments];
  return { ok: true, journey: { ...confirmed, branchId, branch: destination.label, assignments: next, staff: next.map(item => item.name).join(' · '), token: `SAMPLE-${branchId.toUpperCase()}-${(confirmed.transfers || []).length + 1}`, transfers: [...(confirmed.transfers || []), { from: confirmed.branchId, to: branchId, originalToken: confirmed.token || 'A-034', stageIndex }] } };
}
export function sampleRemoteJoinAllowed(branch, { consent, manual, distanceLimit = 5, arrival = 15, remoteLimit = 10 }) {
  return Boolean((consent || manual) && branch?.available && branch.waiting < branch.capacity && branch.distance <= distanceLimit && branch.travel <= arrival && branch.waiting < remoteLimit);
}

export function sampleStageRecovery(confirmed, stageIndex, phase, action, recovery = null) {
  if (!confirmed?.summary?.services?.[stageIndex]) return { ok: false, phase, recovery };
  if (action === 'interrupt' && ['WAITING', 'CALLED', 'SERVING'].includes(phase)) {
    return { ok: true, phase: 'HOLD', recovery: { stageIndex, phase } };
  }
  if (action === 'resume' && phase === 'HOLD' && recovery?.stageIndex === stageIndex && ['WAITING', 'CALLED', 'SERVING'].includes(recovery.phase)) {
    return { ok: true, phase: recovery.phase, recovery: null };
  }
  if (action === 'cancel' && phase === 'HOLD' && recovery?.stageIndex === stageIndex && recovery.phase !== 'SERVING') {
    return { ok: true, phase: 'CANCELLED', recovery: null };
  }
  return { ok: false, phase, recovery };
}
