import test from 'node:test';
import assert from 'node:assert/strict';
import { applyHours, configurationChecks, exampleHours, parseBranchCsv, validateHours } from '../src/lib/branch-policy.mjs';
test('apply hours updates only selected weekdays without mutating the original', () => {
  const original = exampleHours();
  const changed = applyHours(original, ['Monday', 'Friday'], {
    open: true,
    from: '10:00',
    to: '18:00',
    last: '17:30'
  });
  assert.deepEqual(changed.find(row => row.day === 'Sunday'), original[0]);
  assert.equal(changed.find(row => row.day === 'Friday').open, true);
  assert.equal(original.find(row => row.day === 'Friday').open, false);
  assert.deepEqual(validateHours(changed), []);
});
test('invalid opening hours and last admission are rejected; closed days need no times', () => {
  assert.deepEqual(validateHours([{
    day: 'Monday',
    open: true,
    from: '09:00',
    to: '08:00',
    last: '07:00'
  }, {
    day: 'Tuesday',
    open: true,
    from: '09:00',
    to: '17:00',
    last: '18:00'
  }, {
    day: 'Wednesday',
    open: true,
    from: '9:00',
    to: '17:00',
    last: '16:00'
  }, {
    day: 'Friday',
    open: false,
    from: '',
    to: '',
    last: ''
  }]), ['Monday', 'Tuesday', 'Wednesday']);
});
test('CSV parses quoted addresses and escaped quotes and excludes duplicates', () => {
  const rows = parseBranchCsv('\uFEFFname,slug,address\r\n"New ""East""",east,"Road 1, Dhaka"\r\nOther,east,\r\nExisting,old,\r\nOkay,okay,', [{
    slug: 'OLD'
  }]);
  assert.equal(rows[0].name, 'New "East"');
  assert.equal(rows[0].address, 'Road 1, Dhaka');
  assert.ok(rows[0].errors.includes('Duplicate CSV slug'));
  assert.ok(rows[1].errors.includes('Duplicate CSV slug'));
  assert.ok(rows[2].errors.includes('Duplicate loaded branch slug'));
  assert.deepEqual(rows[3].errors, []);
});
test('CSV rejects bad headers, malformed quotes and unbounded input', () => {
  assert.throws(() => parseBranchCsv('name,slug,slug\nA,a,a'), /columns/);
  assert.throws(() => parseBranchCsv('name,slug,address\n"A,a,b'), /Unclosed/);
  assert.throws(() => parseBranchCsv('x'.repeat(256001)), /limit/);
  assert.throws(() => parseBranchCsv('name,slug,address\n' + 'A,a,\n'.repeat(501)), /500/);
  const [row] = parseBranchCsv('name,slug,address\n,Not Valid,');
  assert.equal(row.errors.length, 2);
});
test('configuration checks fail closed for unavailable records and do not certify launch', () => {
  const checks = configurationChecks({
    branch: {
      id: 1,
      name: 'A',
      slug: 'a'
    }
  });
  assert.equal(checks[0].value, true);
  assert.ok(checks.slice(2).every(check => check.value === null));
});
test('readiness ignores other branches, inactive resources and incompatible mappings', () => {
  const branch = {
    id: 1,
    name: 'A',
    slug: 'a'
  };
  const services = [{
    id: 1,
    is_active: true
  }, {
    id: 2,
    is_active: false
  }];
  const offerings = [{
    id: 1,
    branch: 1,
    service: 1,
    is_active: true
  }, {
    id: 2,
    branch: 2,
    service: 1,
    is_active: true
  }, {
    id: 3,
    branch: 1,
    service: 2,
    is_active: true
  }];
  const counters = [{
    id: 1,
    branch: 1,
    is_active: true
  }, {
    id: 2,
    branch: 2,
    is_active: true
  }, {
    id: 3,
    branch: 1,
    is_active: false
  }];
  const mismatched = configurationChecks({
    branch,
    services,
    offerings,
    counters,
    mappings: [{
      counter: 1,
      branch_service: 2
    }, {
      counter: 2,
      branch_service: 1
    }],
    members: []
  });
  assert.equal(mismatched[4].value, false);
  const matching = configurationChecks({
    branch,
    services,
    offerings,
    counters,
    mappings: [{
      counter: 1,
      branch_service: 1
    }],
    members: [{
      is_active: true
    }]
  });
  assert.equal(matching[4].value, true);
  assert.equal(matching[6].value, null);
});
