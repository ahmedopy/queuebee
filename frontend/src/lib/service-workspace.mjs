// Scope the existing relationship records to branches the current actor may see.
// Service, BranchService and CounterService remain separate resources.
export function scopeServiceResources({ branches = [], offerings = [], counters = [], mappings = [], branchId = null }) {
  const scopedBranches = branches.filter((branch) => !branchId || String(branch.id) === String(branchId));
  const branchIds = new Set(scopedBranches.map((branch) => String(branch.id)));
  const scopedOfferings = offerings.filter((offering) => branchIds.has(String(offering.branch)));
  const counterIds = new Set(counters
    .filter((counter) => branchIds.has(String(counter.branch)))
    .map((counter) => String(counter.id)));
  const scopedCounters = counters.filter((counter) => counterIds.has(String(counter.id)));
  const counterBranches = new Map(scopedCounters.map((counter) => [String(counter.id), String(counter.branch)]));
  const offeringBranches = new Map(scopedOfferings.map((offering) => [String(offering.id), String(offering.branch)]));
  const scopedMappings = mappings.filter((mapping) => {
    const counterBranch = counterBranches.get(String(mapping.counter));
    return counterBranch !== undefined && counterBranch === offeringBranches.get(String(mapping.branch_service));
  });
  return {
    branches: scopedBranches,
    offerings: scopedOfferings,
    counters: scopedCounters,
    mappings: scopedMappings,
  };
}

export function servicesOfferedAtBranch(services = [], offerings = [], branchId) {
  const serviceIds = new Set(offerings
    .filter((offering) => String(offering.branch) === String(branchId))
    .map((offering) => String(offering.service)));
  return services.filter((service) => serviceIds.has(String(service.id)));
}

// Relationship eligibility is distinct from operational readiness/open state.
export function offeringAvailability(service, offering) {
  if (!service || !offering || String(service.id) !== String(offering.service)) return 'Unknown eligibility';
  if (service.is_active === false) return 'Service inactive';
  if (offering.is_active === false) return 'Branch offering paused';
  return service.is_active === true && offering.is_active === true ? 'Offered' : 'Unknown eligibility';
}

export function canAssignOffering(service, offering, counter) {
  return offeringAvailability(service, offering) === 'Offered' &&
    counter?.is_active === true && offering.branch != null && counter.branch != null &&
    String(offering.branch) === String(counter.branch);
}

export function mappingAvailability(offering, counter, mapping, service = offering && { id: offering.service, is_active: offering.masterActive }) {
  if (!offering || !counter || offering.branch == null || counter.branch == null || String(offering.branch) !== String(counter.branch)) return 'Unknown eligibility';
  if (mapping && ((mapping.counter != null && String(mapping.counter) !== String(counter.id)) || (mapping.branch_service != null && String(mapping.branch_service) !== String(offering.id)))) return 'Unknown eligibility';
  const parent = offeringAvailability(service, offering);
  if (parent !== 'Offered') return parent;
  if (counter.is_active === false) return 'Counter inactive';
  if (!canAssignOffering(service, offering, counter)) return 'Unknown eligibility';
  if (!mapping) return 'Not assigned';
  if (mapping.is_active === false) return 'Mapping paused';
  return mapping.is_active === true ? 'Assigned' : 'Unknown eligibility';
}

export function relationshipCounts(service, offerings, mappings, counters) {
  if (!service || ![offerings, mappings, counters].every(Array.isArray)) return { configured: null, usable: null, open: null };
  const relevant = offerings.filter((row) => String(row.service) === String(service.id));
  const ids = new Set(relevant.map((row) => String(row.id)));
  const configured = mappings.filter((row) => ids.has(String(row.branch_service)));
  const usable = new Set();
  const open = new Set();
  let unknown = typeof service.is_active !== 'boolean' || relevant.some((row) => typeof row.is_active !== 'boolean');
  let unknownOpen = false;
  for (const mapping of configured) {
    const offering = relevant.find((row) => String(row.id) === String(mapping.branch_service));
    const counter = counters.find((row) => String(row.id) === String(mapping.counter));
    const status = mappingAvailability(offering, counter, mapping, service);
    if (status === 'Unknown eligibility') unknown = true;
    if (status !== 'Assigned') continue;
    usable.add(String(counter.id));
    if (counter.is_open === true) open.add(String(counter.id));
    else if (typeof counter.is_open !== 'boolean') unknownOpen = true;
  }
  return { configured: configured.length, usable: unknown ? null : usable.size, open: unknown || unknownOpen ? null : open.size };
}

export function activeCounterMappingCount(service, offerings, mappings, counters) {
  return relationshipCounts(service, offerings, mappings, counters).usable;
}

// A full, verified local list is required before reporting an authoritative zero.
export function branchEligibilitySnapshot(branch, services, offerings, counters, mappings) {
  const scoped = (rows) => Array.isArray(rows) ? rows.filter(row => String(row.branch) === String(branch.id)) : null;
  const localOfferings = scoped(offerings);
  const localCounters = scoped(counters);
  let activeServices = null;
  let usable = null;
  if (localOfferings && Array.isArray(services)) {
    const statuses = localOfferings.map(offering => offeringAvailability(services.find(service => String(service.id) === String(offering.service)), offering));
    if (!statuses.includes('Unknown eligibility')) activeServices = new Set(localOfferings.filter((_, index) => statuses[index] === 'Offered').map(row => String(row.service))).size;
  }
  if (activeServices !== null && localCounters && Array.isArray(mappings)) {
    const localIds = new Set(localOfferings.map(row => String(row.id)));
    const relevant = mappings.filter(row => localIds.has(String(row.branch_service)));
    const states = relevant.map(mapping => {
      const offering = localOfferings.find(row => String(row.id) === String(mapping.branch_service));
      const counter = localCounters.find(row => String(row.id) === String(mapping.counter));
      return mappingAvailability(offering, counter, mapping, services.find(row => String(row.id) === String(offering.service)));
    });
    if (!states.includes('Unknown eligibility')) usable = new Set(relevant.filter((_, index) => states[index] === 'Assigned').map(row => String(row.counter))).size;
  }
  return { activeServices, usable, configuredCounters: localCounters?.length ?? null };
}

export function advancedServiceErrors(draft) {
  const errors = [];
  for (const key of ['price','duration','capacity','noShow']) {
    if (draft[key] === '') continue;
    const value = Number(draft[key]);
    if (!Number.isFinite(value) || (key === 'price' ? value < 0 : !Number.isInteger(value) || value < 1)) errors.push(`${key}: enter a valid ${key === 'price' ? 'non-negative amount' : 'positive whole number'}.`);
  }
  const time = /^([01]\d|2[0-3]):[0-5]\d$/;
  if (!time.test(draft.opens) || !time.test(draft.closes) || draft.opens >= draft.closes) errors.push('Service hours must be chronological.');
  return errors;
}
