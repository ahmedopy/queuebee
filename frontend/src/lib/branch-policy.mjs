import { relationshipCounts } from './service-workspace.mjs';
// Local preview helpers. These never authorize or persist a real change.
export const WEEKDAYS = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];
export function exampleHours() {
  return WEEKDAYS.map(day => ({
    day,
    open: day !== 'Friday',
    from: '09:00',
    to: '20:00',
    last: '19:30'
  }));
}
export function validateHours(hours) {
  const validTime = value => typeof value === 'string' && /^(?:[01]\d|2[0-3]):[0-5]\d$/.test(value);
  return hours.filter(row => row.open && (![row.from, row.to, row.last].every(validTime) || row.from >= row.to || row.last < row.from || row.last > row.to)).map(row => row.day);
}
export function applyHours(hours, selectedDays, values) {
  const selected = new Set(selectedDays);
  return hours.map(row => selected.has(row.day) ? {
    ...row,
    open: values.open,
    from: values.from,
    to: values.to,
    last: values.last
  } : row);
}

// Bounded CSV parser supporting quoted commas, escaped quotes and CRLF.
// No spreadsheet formulas are evaluated, and no records are uploaded.
export function parseBoundedCsv(text) {
  if (new TextEncoder().encode(text).length > 256_000) throw new Error('CSV exceeds the 256 KB preview limit.');
  const rows = [];
  let row = [],
    field = '',
    quoted = false,
    afterQuote = false;
  const finishField = () => {
    row.push(field.trim());
    field = '';
    afterQuote = false;
  };
  const finishRow = () => {
    finishField();
    if (row.some(Boolean)) rows.push(row);
    row = [];
    if (rows.length > 501) throw new Error('Preview at most 500 branch records at a time.');
  };
  const source = text.replace(/^\uFEFF/, '').replace(/\r\n?/g, '\n');
  for (let i = 0; i < source.length; i += 1) {
    const ch = source[i];
    if (quoted) {
      if (ch === '"' && source[i + 1] === '"') {
        field += '"';
        i += 1;
      } else if (ch === '"') {
        quoted = false;
        afterQuote = true;
      } else field += ch;
    } else if (ch === ',' || ch === '\n') {
      if (ch === ',') finishField();else finishRow();
    } else if (afterQuote) {
      if (ch !== ' ' && ch !== '\t') throw new Error('Invalid character after a quoted CSV field.');
    } else if (ch === '"') {
      if (field.trim()) throw new Error('Invalid CSV quotation.');
      field = '';
      quoted = true;
    } else field += ch;
  }
  if (quoted) throw new Error('Unclosed quoted CSV field.');
  if (field || row.length || afterQuote) finishRow();
  return rows;
}

export function parseBranchCsv(text, existing = []) {
  const rows = parseBoundedCsv(text);
  const header = rows.shift()?.map(value => value.toLowerCase());
  if (!header || header.length !== 3 || new Set(header).size !== 3 || !['name', 'slug', 'address'].every(key => header.includes(key))) {
    throw new Error('Use the columns name, slug, address.');
  }
  const seen = new Set(existing.map(branch => String(branch.slug || '').toLowerCase()));
  const repeated = new Set();
  const records = rows.map((cells, index) => {
    const [name, slug, address] = ['name', 'slug', 'address'].map(key => cells[header.indexOf(key)] || '');
    const errors = [];
    if (cells.length !== 3) errors.push('Expected three fields');
    if (!name || name.length > 100) errors.push('Invalid name');
    if (!/^[a-z0-9-]+$/.test(slug) || slug.length > 80) errors.push('Invalid slug');
    if (address.length > 200) errors.push('Address too long');
    if (seen.has(slug.toLowerCase())) errors.push('Duplicate loaded branch slug');
    return {
      id: String(index + 1),
      name,
      slug,
      address,
      errors
    };
  });
  const counts = new Map();
  records.forEach(({
    slug
  }) => counts.set(slug, (counts.get(slug) || 0) + 1));
  counts.forEach((count, slug) => {
    if (count > 1) repeated.add(slug);
  });
  return records.map(record => repeated.has(record.slug) ? {
    ...record,
    errors: [...record.errors, 'Duplicate CSV slug']
  } : record);
}
export function configurationChecks({
  branch,
  services,
  offerings,
  counters,
  mappings,
  members
}) {
  const scoped = rows => Array.isArray(rows) ? rows.filter(item => String(item.branch) === String(branch.id)) : null;
  const active = rows => rows?.filter(item => item.is_active === true);
  const localOfferings = active(scoped(offerings));
  const localCounters = active(scoped(counters));
  const validOfferings = localOfferings && Array.isArray(services) ? localOfferings.filter(item => services.some(service => service.is_active === true && String(service.id) === String(item.service))) : null;
  const eligible = validOfferings && localCounters && Array.isArray(mappings) ? localCounters.filter(counter => mappings.some(mapping => mapping.is_active !== false && String(mapping.counter) === String(counter.id) && validOfferings.some(item => String(item.id) === String(mapping.branch_service)))) : null;
  const check = (label, value, section, detail) => ({
    label,
    value,
    section,
    detail
  });
  return [check('Business details', true, null, 'Current business'), check('Branch identity', Boolean(branch.name && branch.slug), 'settings', branch.name), check('Services & offerings', validOfferings ? validOfferings.length > 0 : null, 'services', validOfferings ? `${validOfferings.length} active offerings` : 'Unavailable'), check('Counters', localCounters ? localCounters.length > 0 : null, 'counters', localCounters ? `${localCounters.length} active counters` : 'Unavailable'), check('Counter eligibility', eligible ? eligible.length > 0 && eligible.length === localCounters.length : null, 'services', eligible ? `${eligible.length}/${localCounters.length} active counters mapped` : 'Unavailable'), check('Team assignments', Array.isArray(members) ? members.some(item => item.is_active === true) : null, 'team', 'Membership scope, not live staff availability'), check('Review & launch', null, 'queue', 'Backend readiness, QR and plan checks required')];
}

// Extend the existing saved-record checklist without certifying unsupported gates.
export function granularConfigurationChecks(input) {
  const checks = configurationChecks({
    ...input,
    mappings: Array.isArray(input.mappings) ? input.mappings.filter((mapping) => mapping.is_active === true) : input.mappings,
  });
  if (checks[4].value === false && input.mappings?.some((mapping) => typeof mapping.is_active !== 'boolean')) {
    checks[4] = { ...checks[4], value: null, detail: 'Mapping activity not verified' };
  }
  const { branch } = input;
  if ([input.services, input.offerings, input.counters, input.mappings].every(Array.isArray)) {
    const localOfferings = input.offerings.filter(row => String(row.branch) === String(branch.id));
    const localCounters = input.counters.filter(row => String(row.branch) === String(branch.id));
    const counts = input.services.map(service => relationshipCounts(service, localOfferings, input.mappings, localCounters));
    const missing = localOfferings.some(row => !input.services.some(service => String(service.id) === String(row.service)));
    if (missing || counts.some(row => row.usable == null)) {
      checks[4] = { ...checks[4], value: null, detail: 'Eligibility data incomplete' };
    }
    if (missing || localOfferings.some(row => typeof row.is_active !== 'boolean') || input.services.some(row => typeof row.is_active !== 'boolean')) {
      checks[2] = { ...checks[2], value: null, detail: 'Service activity not verified' };
    }
    if (localCounters.some(row => typeof row.is_active !== 'boolean')) checks[3] = { ...checks[3], value: null, detail: 'Counter activity not verified' };
  }
  const item = (label, value, section, detail) => ({ label, value, section, detail });
  return [
    ...checks.slice(0, 2),
    item('Location / contact', null, 'settings', branch.address ? 'Address saved; contact not verified' : 'Location and contact not verified'),
    item('Timezone & operating hours', null, 'settings', 'Persisted policy unavailable'),
    item('Holiday exceptions', null, 'settings', 'Persisted holiday policy unavailable'),
    ...checks.slice(2, 5),
    { ...checks[5], label: 'Authorized branch operator', value: input.members?.some(member => member.is_active === true) ? true : input.members?.every(member => member.is_active === false) ? false : null },
    item('Branch QR validation', null, 'overview', 'Generated URL must be verified'),
    item('Subscription limits', null, 'plan', 'Authoritative usage required'),
    item('Sample queue test', null, 'queue', 'Isolated test-queue capability required'),
    checks[6],
  ];
}

export const BRANCH_TRANSITIONS = Object.freeze({
  DRAFT: ['READY'],
  READY: ['DRAFT', 'OPEN', 'ARCHIVED'],
  OPEN: ['CLOSED', 'PAUSED', 'EMERGENCY'],
  CLOSED: ['OPEN', 'ARCHIVED', 'EMERGENCY'],
  PAUSED: ['OPEN', 'CLOSED', 'EMERGENCY'],
  EMERGENCY: ['CLOSED', 'OPEN'],
  ARCHIVED: [],
});

// All entity identifiers below are local preview references, never API fields.
export const IMPORT_ENTITIES = Object.freeze({
  Branches: ['name', 'slug', 'address'],
  Services: ['name', 'slug', 'description'],
  BranchServices: ['branch_slug', 'service_slug', 'token_prefix'],
  Counters: ['branch_slug', 'number', 'label'],
  CounterServices: ['branch_slug', 'counter_number', 'service_slug'],
  Staff: ['email', 'branch_slug', 'role'],
});

export function validateImportRows(entity, text, references = {}) {
  if (!Object.hasOwn(IMPORT_ENTITIES, entity)) throw new Error('Choose a supported preview entity.');
  const required = IMPORT_ENTITIES[entity];
  const rows = parseBoundedCsv(text);
  const header = rows.shift()?.map((value) => value.toLowerCase());
  const optional = entity === 'Branches' ? ['code'] : [];
  if (!header || new Set(header).size !== header.length || !required.every((key) => header.includes(key)) || header.some((key) => !required.includes(key) && !optional.includes(key))) {
    throw new Error(`Use columns: ${required.join(', ')}${optional.length ? '; optional: code' : ''}.`);
  }
  const slug = (value) => /^[a-z0-9-]{1,80}$/.test(value);
  const positive = (value) => /^\d+$/.test(value) && Number.isSafeInteger(Number(value)) && Number(value) > 0;
  const identity = {
    Branches: (row) => row.slug,
    Services: (row) => row.slug,
    BranchServices: (row) => `${row.branch_slug}|${row.service_slug}`,
    Counters: (row) => `${row.branch_slug}|${Number(row.number)}`,
    CounterServices: (row) => `${row.branch_slug}|${Number(row.counter_number)}|${row.service_slug}`,
    Staff: (row) => `${row.email.toLowerCase()}|${row.branch_slug}`,
  }[entity];
  const records = rows.map((cells, index) => {
    const values = Object.fromEntries(header.map((key, i) => [key, cells[i] || '']));
    const errors = [];
    const warnings = [];
    if (cells.length !== header.length) errors.push('Unexpected field count');
    for (const key of required) {
      if (!['address', 'description'].includes(key) && !values[key]) errors.push(`${key} is required`);
    }
    for (const key of ['slug', 'branch_slug', 'service_slug']) {
      if (key in values && !slug(values[key])) errors.push(`Invalid ${key}`);
    }
    if (values.name && values.name.length > 100) errors.push('Name too long');
    if (values.address && values.address.length > 200) errors.push('Address too long');
    if ('number' in values && !positive(values.number)) errors.push('Invalid counter number');
    if ('counter_number' in values && !positive(values.counter_number)) errors.push('Invalid counter number');
    if ('token_prefix' in values && !/^[A-Z]{1,3}$/.test(values.token_prefix)) errors.push('Invalid token prefix (1–3 uppercase letters)');
    if ('email' in values && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(values.email)) errors.push('Invalid email address');
    if ('role' in values && !['MANAGER', 'STAFF'].includes(values.role)) errors.push('Role must be MANAGER or STAFF in this preview');
    if (entity === 'Branches' && references.branches?.some((item) => String(item.slug).toLowerCase() === values.slug.toLowerCase())) errors.push('Duplicate loaded branch slug');
    const checkReference = (label, candidates, match) => {
      if (!Array.isArray(candidates)) warnings.push(`${label}: backend validation required`);
      else if (!candidates.some(match)) errors.push(`Unknown ${label} in loaded references`);
    };
    if (values.branch_slug) checkReference('branch', references.branches, (item) => item.slug === values.branch_slug);
    if (values.service_slug) checkReference('service', references.services, (item) => item.slug === values.service_slug);
    if (entity === 'CounterServices') {
      checkReference('counter', references.counters, (item) => item.branch_slug === values.branch_slug && Number(item.number) === Number(values.counter_number));
      checkReference('branch service', references.offerings, (item) => item.branch_slug === values.branch_slug && item.service_slug === values.service_slug);
    }
    return { id: String(index + 1), values, name: values.name || values.label || values.email || values.service_slug, slug: values.slug || values.branch_slug, errors, warnings };
  });
  const count = (key) => records.reduce((result, row) => {
    const value = key(row.values);
    if (value) result.set(value, (result.get(value) || 0) + 1);
    return result;
  }, new Map());
  const identities = count(identity);
  const codes = count((row) => entity === 'Branches' ? row.code?.toLowerCase() : null);
  const prefixes = count((row) => entity === 'BranchServices' ? `${row.branch_slug}|${row.token_prefix}` : null);
  return records.map((row) => {
    const errors = [...row.errors];
    if (identities.get(identity(row.values)) > 1) errors.push('Duplicate preview identifier');
    if (codes.get(row.values.code?.toLowerCase()) > 1) errors.push('Duplicate branch code');
    if (prefixes.get(`${row.values.branch_slug}|${row.values.token_prefix}`) > 1) errors.push('Duplicate token prefix within branch');
    return { ...row, errors };
  });
}

export const SAMPLE_BUSINESS_DEFAULTS = Object.freeze({
  hours: '09:00', closes: '20:00', timeout: '5', timezone: 'Asia/Dhaka',
  visibility: 'public', capacity: '30', closing: 'finish', remote: false,
  distance: '2', arrival: '15', remoteLimit: '10',
});
export const BRANCH_POLICY_KEYS = ['timezone', 'visibility', 'capacity', 'timeout', 'closing', 'remote', 'distance', 'arrival', 'remoteLimit'];
export function branchPreviewDefaults(shared) {
  return Object.fromEntries(BRANCH_POLICY_KEYS.map(key => [key, shared[key] ?? SAMPLE_BUSINESS_DEFAULTS[key]]));
}
export function branchSyncReview(branches, selected, groups, current, proposed, drafts) {
  const selectedIds = new Set(selected.map(String));
  return branches.flatMap(branch => groups.map(group => {
    const draft = drafts[String(branch.id)] || {};
    const override = group === 'hours' ? draft.scheduleOverride === true : draft.overrides?.[group] === true;
    const before = group === 'hours'
      ? override ? draft.hours : inheritedSampleHours(current)
      : override ? draft.policy?.[group] : branchPreviewDefaults(current)[group];
    const after = group === 'hours' ? inheritedSampleHours(proposed) : branchPreviewDefaults(proposed)[group];
    return { branchId: String(branch.id), group, before, after,
      state: !selectedIds.has(String(branch.id)) ? 'Skipped · not selected' : override ? 'Skipped · explicit branch override' : 'Eligible · sample only' };
  }));
}

export function inheritedSampleHours(defaults) {
  return exampleHours().map(row => ({ ...row, from: defaults.hours, to: defaults.closes, last: defaults.closes }));
}
export function effectiveSampleSetting(defaultValue, overrideValue, overridden) {
  return overridden === true ? overrideValue : defaultValue;
}

// Staged CSV entities use the same validator as individual CSV files. Only
// locally valid parent records may satisfy a dependent entity reference.
export function validateStagedImport(sheets, existing = {}) {
  const references = { ...existing };
  const result = {};
  const referenceKey = { Branches: 'branches', Services: 'services', BranchServices: 'offerings', Counters: 'counters' };
  for (const entity of Object.keys(IMPORT_ENTITIES)) {
    if (!Object.hasOwn(sheets, entity)) continue;
    try {
      const rows = validateImportRows(entity, sheets[entity], references);
      result[entity] = { rows, error: null };
      const key = referenceKey[entity];
      if (key) references[key] = [...(references[key] || []), ...rows.filter(row => !row.errors.length).map(row => row.values)];
    } catch (error) {
      result[entity] = { rows: [], error: error.message };
    }
  }
  return result;
}

// Selected sync is an explicit local branch override, never a global default write.
export function applyBranchSync(branches, selected, groups, current, proposed, drafts) {
  const safeGroups = [...new Set(groups)].filter(key => key === 'hours' || BRANCH_POLICY_KEYS.includes(key));
  const rows = branchSyncReview(branches, selected, safeGroups, current, proposed, drafts);
  const next = { ...drafts };
  const changes = [];
  for (const row of rows) {
    if (!row.state.startsWith('Eligible') || JSON.stringify(row.before) === JSON.stringify(row.after)) continue;
    const old = next[row.branchId] || {};
    next[row.branchId] = row.group === 'hours'
      ? { ...old, hours: structuredClone(row.after), scheduleOverride: true }
      : { ...old, policy: { ...old.policy, [row.group]: row.after }, overrides: { ...old.overrides, [row.group]: true } };
    changes.push({ ...row, state: 'Applied as local branch override' });
  }
  return { drafts: next, changes };
}

export function settingsChanges(before, after, keys) {
  return keys.filter(key => JSON.stringify(before[key]) !== JSON.stringify(after[key]))
    .map(key => ({ group: key, before: before[key], after: after[key] }));
}
