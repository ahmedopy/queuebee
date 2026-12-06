// Seeded SaaS resource tiers. Prices are intentionally absent: no billing
// amounts or payment processor have been specified for QueueBee yet.
export const PLANS = Object.freeze([
  Object.freeze({ code: 'STARTER', name: 'Starter', description: 'One location, simple queues', max_branches: 1, max_counters: 2, max_staff: 3, accent: 'mint' }),
  Object.freeze({ code: 'BUSINESS', name: 'Business', description: 'For growing service teams', max_branches: 3, max_counters: 10, max_staff: 15, accent: 'blue' }),
  Object.freeze({ code: 'ENTERPRISE', name: 'Enterprise', description: 'Manage multiple busy branches', max_branches: 10, max_counters: 50, max_staff: 100, accent: 'gold' }),
]);
export const PLAN_CODES = PLANS.map(p => p.code);
export const isPlanCode = code => PLAN_CODES.includes(code);
export const getPlan = code => PLANS.find(p => p.code === code) || null;
export const planCodeOf = subscription => subscription?.plan_code || (typeof subscription?.plan === 'string' ? subscription.plan : subscription?.plan?.code) || null;
export function downgradeBlockers(planCode, usage = {}) {
  const plan = getPlan(planCode);
  if (!plan) return ['Unknown plan'];
  const checks = [
    ['Active branches', usage.branches ?? 0, plan.max_branches],
    ['Active counters', usage.counters ?? 0, plan.max_counters],
    ['Active members', usage.members ?? 0, plan.max_staff],
  ];
  return checks.filter(([,count,limit]) => count > limit).map(([label,count,limit]) => `${label}: ${count} in use, ${limit} allowed`);
}
