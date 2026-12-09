'use client';

import { useWorkspace } from '@/components/auth-context';
import { useLive } from '@/hooks/use-live';
import { api } from '@/lib/api';
import { readCompleteConfiguration } from '@/lib/complete-configuration.mjs';
import { branchIdsFromMembership } from '@/lib/permissions.mjs';
import { todayDhaka } from '@/lib/format.mjs';

export function belongsToBranch(record, branchId) {
  return String(record.branch) === String(branchId);
}

export function assignedToBranch(member, branchId) {
  const ids = branchIdsFromMembership(member);

  return ids === null || ids.some((id) => String(id) === String(branchId));
}

// Only existing read endpoints are used. Missing/denied/error data is null,
// never a fabricated empty list or zero. No background polling is added.
export function useBranchResources(branchId, section) {
  const { business, can, canAccessBranch, branchAccessKey } = useWorkspace();
  const businessId = business?.id;
  const allowed = Boolean(
    businessId && can('branches', 'view') &&
      (!branchId || canAccessBranch(branchId)),
  );
  const overview = section === 'overview' || section === 'listing';
  const services = allowed && can('services', 'view') && (overview || section === 'services');
  const counters = allowed && can('counters', 'view') && (overview || section === 'counters');
  const team = allowed && can('team', 'view') && (overview || section === 'team');
  const reports = allowed && Boolean(branchId) && can('reports', 'view') && section === 'reports';
  const queue = allowed && Boolean(branchId) && can('queue', 'view') && ['overview', 'settings'].includes(section);

  const result = useLive(async () => {
    const requests = {
      offerings: services ? readCompleteConfiguration(api, '/branch-services/', { business: businessId }) : null,
      services: services && (section === 'services' || section === 'overview') ? readCompleteConfiguration(api, '/services/', { business: businessId }) : null,
      mappings: services && counters && section === 'overview' ? readCompleteConfiguration(api, '/counter-services/', { business: businessId }) : null,
      counters: counters ? readCompleteConfiguration(api, '/counters/', { business: businessId }) : null,
      members: team ? readCompleteConfiguration(api, '/memberships/', { business: businessId }) : null,
      today: queue ? readCompleteConfiguration(api, '/tickets/', {
        business: businessId,
        branch: branchId,
        local_date: todayDhaka(),
      }) : null,
      serving: queue ? readCompleteConfiguration(api, '/tickets/', {
        business: businessId,
        branch: branchId,
        status: 'SERVING',
      }) : null,
      report: reports ? api('/reports/overview/', {
        params: { business: businessId, branch: branchId, date: todayDhaka() },
      }) : null,
    };
    const entries = Object.entries(requests);
    const results = await Promise.allSettled(entries.map(([, request]) => request));
    const values = Object.fromEntries(entries.map(([key], index) => [
      key,
      results[index].status === 'fulfilled' ? results[index].value : null,
    ]));
    const failures = results.some((entry) => entry.status === 'rejected');

    return { values, failures };
  }, [businessId, branchId, branchAccessKey, section, allowed, services, counters, team, reports, queue]);

  const data = result.loading || !allowed ? {} : result.data?.values || {};
  const scoped = (records) => Array.isArray(records)
    ? records.filter((record) => canAccessBranch(record.branch) && (!branchId || belongsToBranch(record, branchId)))
    : null;
  const tickets = queue && Array.isArray(data.today) && Array.isArray(data.serving)
    ? scoped([...new Map([...data.today, ...data.serving].map((ticket) => [String(ticket.id), ticket])).values()])
    : null;

  return {
    loading: result.loading,
    failures: result.data?.failures || Boolean(result.error),
    refresh: result.refresh,
    offerings: services ? scoped(data.offerings) : null,
    services: services && (section === 'services' || section === 'overview') ? data.services || null : null,
    mappings: services && counters && section === 'overview' ? data.mappings || null : null,
    counters: counters ? scoped(data.counters) : null,
    members: team && Array.isArray(data.members)
      ? data.members.filter((member) => !branchId || assignedToBranch(member, branchId))
      : null,
    tickets,
    report: reports ? data.report || null : null,
  };
}
