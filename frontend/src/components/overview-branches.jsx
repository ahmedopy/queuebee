import Link from 'next/link';
import { ArrowRight } from 'lucide-react';
import { Panel, StatusPill, TableWrap } from '@/components/ui';
import { branchSnapshot } from '@/lib/analytics-preview.mjs';
import styles from './analytics-workspace.module.css';
import { branchEligibilitySnapshot } from '@/lib/service-workspace.mjs';
import { branchIdsFromMembership } from '@/lib/permissions.mjs';
export default function OverviewBranches({
  branches,
  tickets,
  counters,
  canManage,
  canQueue,
  configuration,
  canSeeServices,
  canSeeTeam,
  canSeeCounters
}) {
  const snapshots = branches.map((branch) => {
    const eligibility = branchEligibilitySnapshot(branch, configuration?.services, configuration?.offerings, counters, configuration?.mappings);
    const members = Array.isArray(configuration?.members) ? configuration.members.filter(member => {
      const ids = branchIdsFromMembership(member);
      return ids === null || ids.some(id => String(id) === String(branch.id));
    }) : null;
    const operatorCoverage = members?.every(member => typeof member.is_active === 'boolean') ? members.filter(member => member.is_active === true).length : null;
    return { branch, ...branchSnapshot(branch, tickets, counters), ...eligibility, operatorCoverage };
  });
  const waiting = snapshots.every((row) => row.waiting != null)
    ? snapshots.reduce((sum, row) => sum + row.waiting, 0) : null;
  const attention = snapshots.flatMap(row => [
    row.branch.is_active === false && { label: 'Inactive branch', section: 'settings', allowed: canManage },
    row.active === 0 && { label: 'No active counters', section: 'counters', allowed: canSeeCounters },
    row.activeServices === 0 && { label: 'No active service offerings', section: 'services', allowed: canSeeServices },
    row.usable === 0 && { label: 'No usable counter mapping', section: 'services', allowed: canSeeServices },
    row.operatorCoverage === 0 && { label: 'No active branch membership', section: 'team', allowed: canSeeTeam },
  ].filter(Boolean).map(gap => ({ ...gap, branch: row.branch })));
  return <Panel
    title="Branch operations"
    action={canManage && <Link className="btn btn-outline btn-sm" href="/app/branches">All branches <ArrowRight size={14} /></Link>}
  >
    <div className={styles.toolbar} aria-label="Branch Control Tower">
      <strong>Branch Control Tower</strong>
      <span>Authorized branches: {branches.length}</span>
      <span>Waiting: {waiting ?? '—'}</span>
      <span>Operationally open: —</span>
      <span>Average wait: —</span>
    </div>
    <div
      className={styles.tableRegion}
      role="region"
      aria-label="Authorized branch operations"
      tabIndex={0}
    >
      <TableWrap>
        <thead>
          <tr>
            <th>Branch</th>
            <th className="numeric-cell">Waiting</th>
            <th className="numeric-cell">Serving</th>
            <th className="numeric-cell">Completed today</th>
            <th className="numeric-cell">Open / active counters</th>
            <th>Configuration</th>
            <th>Actions</th>
          </tr>
        </thead>
        <tbody>
          {snapshots.map(snapshot => {
            const { branch } = snapshot;
            return <tr key={branch.id}>
            <td>
              <strong>
                {branch.name}
              </strong>
            </td>
            <td className="numeric-cell">
              {snapshot.waiting ?? '—'}
            </td>
            <td className="numeric-cell">
              {snapshot.serving ?? '—'}
            </td>
            <td className="numeric-cell">
              {snapshot.completed ?? '—'}
            </td>
            <td className="numeric-cell">
              {snapshot.open == null ? '—' : `${snapshot.open} / ${snapshot.active}`}
              <small className="cell-sub">Configured: {Array.isArray(counters) ? counters.filter((row) => String(row.branch?.id ?? row.branch) === String(branch.id)).length : '—'}</small>
              <small className="cell-sub">Active services: {snapshot.activeServices ?? '—'} · Usable counters: {snapshot.usable ?? '—'}</small>
              <small className="cell-sub">Active branch members: {snapshot.operatorCoverage ?? '—'}</small>
            </td>
            <td>
              <StatusPill status={branch.is_active === true ? 'ACTIVE' : branch.is_active === false ? 'INACTIVE' : 'UNKNOWN'} />
              <small className="cell-sub">Operational status · Unknown</small>
              <small className="cell-sub">Load · Not configured</small>
            </td>
            <td>
              <div className={styles.actions}>
                {canManage && <Link className="btn btn-outline btn-sm" href={`/app/branches/${encodeURIComponent(branch.id)}`}>Manage <ArrowRight size={13} /></Link>}
                {canQueue && <Link
                  className="btn btn-outline btn-sm"
                  href={`/app/queue?branch=${encodeURIComponent(branch.id)}`}
                >Live queue</Link>}
              </div>
            </td>
          </tr>;
          })}
        </tbody>
      </TableWrap>
    </div>
    <div className={styles.row}>
      <strong>Needs attention</strong>
      <span>{attention.length} known configuration gaps</span>
    </div>
    {attention.map(({ branch, label, section, allowed }) => (
      <div className={styles.row} key={`${branch.id}:${label}`}>
        <span>{branch.name} · {label}</span>
        {canManage && allowed && <Link className="btn btn-outline btn-sm" href={`/app/branches/${encodeURIComponent(branch.id)}?section=${section}`}>Review readiness</Link>}
      </div>
    ))}
    <p className={styles.muted}>Configuration reads are permission-scoped and may be incomplete. Membership coverage is not live operator availability. Admission, capacity and wait estimates remain unknown without authoritative data.</p>
  </Panel>;
}
