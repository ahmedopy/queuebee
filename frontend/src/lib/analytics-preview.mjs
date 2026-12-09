// Synthetic, non-personal records. These never enter real report totals.
export const SAMPLE_VISITS = Object.freeze([{
  id: 'v1',
  date: '2026-12-02',
  branch: 'Dhanmondi',
  service: 'Haircut',
  category: 'Hair',
  staff: 'Sample staff A',
  counter: 'C1',
  type: 'Regular',
  channel: 'QR',
  mode: 'Walk-in',
  status: 'Completed',
  wait: 12,
  minutes: 28,
  rating: 5,
  stages: 1
}, {
  id: 'v2',
  date: '2026-12-02',
  branch: 'Dhanmondi',
  service: 'Haircut',
  category: 'Hair',
  staff: 'Sample staff B',
  counter: 'C2',
  type: 'Regular',
  channel: 'Web',
  mode: 'Appointment',
  status: 'Completed',
  wait: 8,
  minutes: 30,
  rating: 4,
  stages: 2
}, {
  id: 'v3',
  date: '2026-12-01',
  branch: 'Gulshan',
  service: 'Hair wash',
  category: 'Hair',
  staff: 'Sample staff C',
  counter: 'C1',
  type: 'Regular',
  channel: 'QR',
  mode: 'Walk-in',
  status: 'Completed',
  wait: 10,
  minutes: 15,
  rating: null,
  stages: 1
}, {
  id: 'v4',
  date: '2026-12-01',
  branch: 'Uttara',
  service: 'Facial',
  category: 'Skin',
  staff: 'Sample staff A',
  counter: 'C3',
  type: 'Special',
  channel: 'Web',
  mode: 'Appointment',
  status: 'Completed',
  wait: 18,
  minutes: 45,
  rating: 5,
  stages: 1
}, {
  id: 'v5',
  date: '2026-12-02',
  branch: 'Gulshan',
  service: 'Haircut',
  category: 'Hair',
  staff: 'Sample staff B',
  counter: 'C2',
  type: 'Regular',
  channel: 'QR',
  mode: 'Walk-in',
  status: 'Waiting',
  wait: null,
  minutes: null,
  rating: null,
  stages: 0
}, {
  id: 'v6',
  date: '2026-11-28',
  branch: 'Uttara',
  service: 'Facial',
  category: 'Skin',
  staff: 'Sample staff C',
  counter: 'C3',
  type: 'Special',
  channel: 'Web',
  mode: 'Appointment',
  status: 'Cancelled',
  wait: null,
  minutes: null,
  rating: null,
  stages: 0
}, {
  id: 'test-1',
  date: '2026-12-02',
  branch: 'Dhanmondi',
  service: 'Haircut',
  category: 'Hair',
  staff: 'Sample staff A',
  counter: 'C1',
  type: 'Regular',
  channel: 'QR',
  mode: 'Walk-in',
  status: 'Completed',
  wait: 0,
  minutes: 1,
  rating: 5,
  stages: 1,
  test: true
}]);
export const DIMENSIONS = [['branch', 'Branch'], ['service', 'Service'], ['category', 'Category'], ['staff', 'Staff'], ['counter', 'Counter'], ['type', 'Counter type'], ['channel', 'Joining channel'], ['mode', 'Visit mode'], ['status', 'Status']];
export function filterSampleVisits(rows, filters, from, to) {
  if (!from || !to || from > to) return [];
  const unique = new Map();
  for (const row of rows) {
    if (row.test || row.date < from || row.date > to) continue;
    if (!DIMENSIONS.every(([key]) => filters[key] == null || filters[key].includes(row[key]))) continue;
    unique.set(row.stageId ?? row.id, row);
  }
  return [...unique.values()];
}
function average(values) {
  const valid = values.filter(value => typeof value === 'number' && Number.isFinite(value));
  return valid.length ? valid.reduce((sum, value) => sum + value, 0) / valid.length : null;
}
export function summarizeSampleVisits(rows) {
  const completed = rows.filter(row => row.status === 'Completed');
  return {
    completed: new Set(completed.map(row => row.visitId ?? row.id)).size,
    stages: completed.reduce((sum, row) => sum + row.stages, 0),
    wait: average(completed.map(row => row.wait)),
    service: average(completed.map(row => row.minutes)),
    rating: average([...new Map(completed.filter(row => Number.isFinite(row.rating)).map(row => [row.reviewId ?? row.id, row])).values()].map(row => row.rating))
  };
}
export function groupSampleVisits(rows, key) {
  if (!DIMENSIONS.some(([field]) => field === key)) return [];
  return [...new Set(rows.map(row => row[key]))].sort().map(name => ({
    name,
    ...summarizeSampleVisits(rows.filter(row => row[key] === name))
  }));
}

// Quote all fields and neutralize spreadsheet formula prefixes, including whitespace.
function csvCell(value) {
  const text = String(value ?? '');
  const safe = /^[\s\uFEFF]*[=+\-@]|^[\t\r\n]/.test(text) ? `'${text}` : text;
  return `"${safe.replaceAll('"', '""')}"`;
}
export function sampleCsv(rows) {
  const headers = ['Sample data only', 'Visit ID', 'Stage ID', 'Date', ...DIMENSIONS.map(([, label]) => label), 'Wait (min)', 'Service (min)', 'Rating', 'Stages'];
  return [headers, ...rows.map(row => ['PREVIEW — NOT LIVE', row.visitId ?? row.id, row.stageId ?? row.id, row.date, ...DIMENSIONS.map(([key]) => row[key]), row.wait, row.minutes, row.rating, row.stages])].map(row => row.map(csvCell).join(',')).join('\r\n');
}

// Only expose counts from records that belong to an already authorized branch.
// Missing access or missing fetch results are unknown, not zero.
export function branchSnapshot(branch, tickets, counters) {
  const matches = row => String(row.branch?.id ?? row.branch) === String(branch.id);
  const scopedTickets = Array.isArray(tickets) ? [...new Map(tickets.filter(matches).map(row => [String(row.id), row])).values()] : null;
  const localCounters = Array.isArray(counters) ? counters.filter(matches) : null;
  const scopedCounters = localCounters?.every(row => typeof row.is_active === 'boolean') ? localCounters.filter(row => row.is_active === true) : null;
  const count = status => scopedTickets?.filter(row => row.status === status).length ?? null;
  return {
    waiting: count('WAITING'),
    serving: count('SERVING'),
    completed: count('COMPLETED'),
    open: scopedCounters?.every(row => typeof row.is_open === 'boolean') ? scopedCounters.filter(row => row.is_open === true).length : null,
    active: scopedCounters?.length ?? null
  };
}
export function reportBreakdown(report) {
  const keys = ['waiting', 'called', 'serving', 'completed', 'no_show', 'cancelled', 'expired'];
  if (!report || report.total == null || report.total === '') return null;
  const total = Number(report.total);
  if (!Number.isSafeInteger(total) || total < 0) return null;
  const counts = keys.map(key => report[key] == null || report[key] === '' ? NaN : Number(report[key]));
  if (counts.some(count => !Number.isSafeInteger(count) || count < 0) || counts.reduce((a, b) => a + b, 0) !== total) return null;
  return {
    total,
    counts
  };
}

// Additional sample attributes are kept separate from the original fixture so
// historical report tests and CSV behavior retain their existing semantics.
const SAMPLE_HOURS = { v1: 9, v2: 10, v3: 10, v4: 14, v5: 10, v6: 15 };
const SAMPLE_FEEDBACK = { v1: 'Friendly service', v2: 'Clear queue updates', v4: 'Very helpful staff' };
export function detailedSampleAnalytics(rows, dimension) {
  const validRows = [...new Map(rows.filter((row) => !row.test).map((row) => [row.stageId ?? row.id, row])).values()];
  const keyFor = (row) => dimension === 'hour' ? SAMPLE_HOURS[row.visitId ?? row.id] == null ? 'Unknown' : `${String(SAMPLE_HOURS[row.visitId ?? row.id]).padStart(2, '0')}:00`
    : dimension === 'weekday' ? new Intl.DateTimeFormat('en-GB', { weekday: 'long', timeZone: 'UTC' }).format(new Date(`${row.date}T12:00:00Z`))
    : dimension === 'counter' ? `${row.branch} · ${row.counter} · ${row.type}` : row[dimension] || 'Unknown';
  const groups = new Map();
  for (const row of validRows) {
    const key = keyFor(row);
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(row);
  }
  return [...groups.entries()].sort(([a], [b]) => a.localeCompare(b)).map(([name, records]) => {
    const stats = summarizeSampleVisits(records);
    const verified = sampleSatisfaction(records);
    const countStatus = status => new Set(records.filter(row => row.status === status).map(row => row.visitId ?? row.id)).size;
    const times = sampleOperationalTimes(records);
    return {
      name, ...stats, records, visits: new Set(records.map(row => row.visitId ?? row.id)).size,
      waiting: countStatus('Waiting'),
      cancelled: countStatus('Cancelled'),
      noShow: countStatus('No-show'),
      reviews: verified.count,
      ...times,
    };
  });
}

export function sampleSatisfaction(rows) {
  const rated = [...new Map(rows.filter((row) => !row.test && row.status === 'Completed' && Number.isInteger(row.rating) && row.rating >= 1 && row.rating <= 5).map((row) => [row.reviewId ?? row.id, row])).values()];
  return {
    average: average(rated.map((row) => row.rating)),
    count: rated.length,
    distribution: [5, 4, 3, 2, 1].map((star) => ({ star, count: rated.filter((row) => row.rating === star).length })),
    feedback: rated.filter((row) => SAMPLE_FEEDBACK[row.visitId ?? row.id]).map((row) => ({ id: row.id, branch: row.branch, staff: row.staff, service: row.service, rating: row.rating, text: SAMPLE_FEEDBACK[row.visitId ?? row.id] })),
  };
}


// Explicit synthetic observation windows, not estimates of live operations.
export const SAMPLE_ANALYTICS_ROWS = Object.freeze(SAMPLE_VISITS.flatMap(row => {
  const interval = row.id === 'v1' ? { id: 'window-1', staffed: 60, busy: 28, idle: 32, open: 60, closed: 0 }
    : row.id === 'v3' ? { id: 'window-3', staffed: 60, busy: 15, idle: 45, open: 60, closed: 0 } : null;
  if (row.id === 'v2') return [
    { ...row, id: 'v2-1', visitId: 'v2', stageId: 'v2-1', reviewId: 'v2-review', stages: 1 },
    { ...row, id: 'v2-2', visitId: 'v2', stageId: 'v2-2', service: 'Hair wash', minutes: 15, rating: null, stages: 1 },
  ];
  return [{ ...row, visitId: row.id, stageId: row.id, reviewId: row.id, interval }];
}));
export function sampleOperationalTimes(rows) {
  const unknown = { busyMinutes: null, idleMinutes: null, openMinutes: null, closedMinutes: null, utilization: null };
  if (!rows.length || rows.some(row => !row.interval)) return unknown;
  const intervals = [...new Map(rows.map(row => [row.interval.id, row.interval])).values()];
  if (intervals.some(item => !item.id || !['staffed','busy','idle','open','closed'].every(key => Number.isFinite(item[key]) && item[key] >= 0) || item.busy + item.idle !== item.staffed || item.staffed > item.open)) return unknown;
  const sum = key => intervals.reduce((total, item) => total + item[key], 0);
  const staffed = sum('staffed');
  return { busyMinutes: sum('busy'), idleMinutes: sum('idle'), openMinutes: sum('open'), closedMinutes: sum('closed'), utilization: staffed ? sum('busy') / staffed * 100 : null };
}
