'use client';

import { ErrorAlert } from '@/components/error-toast';
import Link from 'next/link';
import dynamic from 'next/dynamic';
import {
  Activity, ArrowLeft, CheckCheck, Clock3, MonitorPlay, QrCode, Settings2, Users,
} from 'lucide-react';
import { useWorkspace } from '@/components/auth-context';
import { DEMO_MODE } from '@/lib/api';
import { todayDhaka } from '@/lib/format.mjs';
import { Button, CopyButton, Panel, StatCard, StatusPill } from '@/components/ui';
import { useBranchResources } from './branch-resources';
import { branchEligibilitySnapshot } from '@/lib/service-workspace.mjs';
import styles from './branch-workspace.module.css';

// Load each management workspace only when its tab is selected.
const ServicesWorkspace = dynamic(() => import('./services-workspace'));
const CountersWorkspace = dynamic(() => import('./counters-workspace'));
const TeamWorkspace = dynamic(() => import('./team-workspace'));

const BranchPolicy = dynamic(() => import('./branch-policy'));
const BranchPolicyLive = dynamic(() => import('./branch-policy-live'));
const AppointmentCalendar = dynamic(() => import('./appointment-calendar'));
const AppointmentLive = dynamic(() => import('./appointment-live'));

// Load the existing live queue only when the contextual queue tab is opened.
const ContextQueue = dynamic(() => import('@/app/app/queue/page'));

const SECTIONS = [
  { key: 'overview', label: 'Overview' },
  { key: 'services', label: 'Services & packages', permission: 'services' },
  { key: 'counters', label: 'Counters & resources', permission: 'counters' },
  { key: 'team', label: 'Team', permission: 'team' },
  { key: 'queue', label: 'Live queue', permission: 'queue' },
  { key: 'appointments', label: 'Appointments', permission: 'queue', ownerPreview: DEMO_MODE },
  { key: 'reports', label: 'Reports', permission: 'reports' },
  { key: 'settings', label: 'Settings' },
];

function MetricRow({ label, value }) {
  return (
    <div className={styles.summaryRow}>
      <span>{label}</span>
      <strong>{value ?? '—'}</strong>
    </div>
  );
}

function WorkspaceContent({ branch, section, onEdit }) {
  const { can, role } = useWorkspace();
  const resources = useBranchResources(branch.id, ['services', 'counters', 'team', 'queue'].includes(section) ? 'context-workspace' : section);
  const count = (status) => resources.tickets?.filter((ticket) => ticket.status === status).length;
  const waitSamples = (resources.tickets || []).filter(ticket=>ticket.local_date===todayDhaka()&&ticket.called_at&&ticket.created_at&&Number.isFinite(Date.parse(ticket.called_at)-Date.parse(ticket.created_at))&&Date.parse(ticket.called_at)>=Date.parse(ticket.created_at)).map(ticket=>(Date.parse(ticket.called_at)-Date.parse(ticket.created_at))/60000);
  const averageWait = waitSamples.length ? `${Math.round(waitSamples.reduce((sum,value)=>sum+value,0)/waitSamples.length)} min` : 'No calls yet';
  const activeCount = (rows) => rows?.every(row => typeof row.is_active === 'boolean') ? rows.filter(row => row.is_active === true).length : null;
  const openCounters = resources.counters?.every(row => typeof row.is_active === 'boolean' && typeof row.is_open === 'boolean') ? resources.counters.filter(row => row.is_active === true && row.is_open === true).length : null;
  const eligibility = branchEligibilitySnapshot(branch, resources.services, resources.offerings, resources.counters, resources.mappings);
  const queueHref = `/app/queue?branch=${encodeURIComponent(branch.id)}`;

  return (
    <>
      {resources.failures && (
        <ErrorAlert as="div" className="notice notice-error" message="Some branch data is unavailable.">
          Some branch data is unavailable.
          <Button size="sm" variant="outline" onClick={resources.refresh}>Retry</Button>
        </ErrorAlert>
      )}
      {section === 'overview' && (
        <>
          {can('queue', 'view') && (
            <div className="grid-4 compact-stats-grid">
              <StatCard label="Waiting" value={count('WAITING')} icon={Clock3} tone="yellow" />
              <StatCard label="Serving" value={count('SERVING')} icon={Activity} tone="green" />
              <StatCard label="Completed today" value={count('COMPLETED')} icon={CheckCheck} tone="green" />
              <StatCard label="Average wait today" value={resources.tickets == null ? "—" : averageWait} icon={Clock3} />
            </div>
          )}
          <div className={styles.overviewGrid}>
            {can('queue', 'view') && (
              <Panel title="Today's summary" subtitle="Current snapshot">
                <MetricRow label="Waiting" value={count('WAITING')} />
                <MetricRow label="Called" value={count('CALLED')} />
                <MetricRow label="No-show" value={count('NO_SHOW')} />
                <MetricRow label="Cancelled" value={count('CANCELLED')} />
              </Panel>
            )}
            <Panel title="Branch configuration">
              <MetricRow label="Branch status" value={<StatusPill status={branch.is_active ? 'ACTIVE' : 'INACTIVE'} />} />
              {can('services', 'view') && <MetricRow label="Active offerings" value={eligibility.activeServices} />}
              {can('counters', 'view') && <MetricRow label="Open counters" value={openCounters} />}
              {can('counters', 'view') && can('services', 'view') && <MetricRow label="Counters with usable eligibility" value={eligibility.usable} />}
              {can('team', 'view') && <MetricRow label="Active team members" value={activeCount(resources.members)} />}
              <p className={styles.previewText}>Queue eligibility is checked by the existing live queue.</p>
            </Panel>
            <Panel title="Quick actions">
              <div className={styles.quickLinks}>
                {can('services', 'view') && <Link className="btn btn-outline btn-sm" href={`/app/branches/${branch.id}?section=services`}>Manage services</Link>}
                {can('counters', 'view') && <Link className="btn btn-outline btn-sm" href={`/app/branches/${branch.id}?section=counters`}>Manage counters</Link>}
                {can('team', 'view') && <Link className="btn btn-outline btn-sm" href={`/app/branches/${branch.id}?section=team`}><Users size={15} /> Manage team</Link>}
                {can('queue', 'view') && <Link className="btn btn-outline btn-sm" href={queueHref}>Open live queue</Link>}
                {can('branches', 'edit') && <Button size="sm" variant="outline" icon={Settings2} onClick={onEdit}>Edit branch</Button>}
              </div>
            </Panel>
          </div>
        </>
      )}
      {section === 'services' && can('services', 'view') && (
        <ServicesWorkspace branchId={branch.id} />
      )}
      {section === 'counters' && can('counters', 'view') && (
        <CountersWorkspace branchId={branch.id} />
      )}
      {section === 'team' && can('team', 'view') && (
        <TeamWorkspace branchId={branch.id} />
      )}
      {section === 'queue' && can('queue', 'view') && (
        <ContextQueue contextBranchId={branch.id} />
      )}
      {DEMO_MODE && section === 'appointments' && role === 'OWNER' && can('queue', 'view') && <AppointmentCalendar branch={branch} canEdit={can('queue', 'edit')} />}
      {!DEMO_MODE && section === 'appointments' && can('queue', 'view') && <AppointmentLive branch={branch} canEdit={can('queue', 'edit')} role={role} />}
      {section === 'reports' && can('reports', 'view') && (
        <Panel title="Today's branch report" action={<Button size="sm" variant="outline" onClick={resources.refresh}>Refresh</Button>}>
          {resources.loading ? <div className="loading-state">Loading report…</div> : !resources.report ? (
            <p className={styles.previewText}>Report unavailable.</p>
          ) : (
            <>
              <div className="grid-4 compact-stats-grid">
                {['total', 'waiting', 'called', 'serving', 'completed', 'no_show', 'cancelled', 'expired'].map((key) => (
                  <StatCard key={key} label={key.replaceAll('_', ' ')} value={resources.report.counts?.[key] ?? resources.report[key]} />
                ))}
              </div>
              <Link className="btn btn-outline btn-sm" href="/app/reports">Open full reports</Link>
            </>
          )}
        </Panel>
      )}
      {section === 'settings' && (
        DEMO_MODE ? <BranchPolicy branch={branch} onEdit={onEdit} tickets={resources.tickets} /> : <BranchPolicyLive branch={branch} onEdit={onEdit} />
      )}
    </>
  );
}

export default function BranchWorkspace({ branch, requestedSection, onEdit, onQr }) {
  const { business, can, role, branchAccessKey } = useWorkspace();
  const sections = SECTIONS.filter((section) =>
    (!section.permission || can(section.permission, 'view')) &&
    (!section.ownerPreview || role === 'OWNER'),
  );
  const section = sections.find((item) => item.key === requestedSection)?.key || 'overview';
  const path = `/app/branches/${encodeURIComponent(branch.id)}`;
  const publicPath = `/q/${business.slug}/${branch.slug}`;

  return (
    <>
      <div className={styles.breadcrumb}>
        <Link className="link-teal" href="/app/branches"><ArrowLeft size={12} /> Branches</Link>
        <span aria-hidden="true">/</span>
        <span>{branch.name}</span>
      </div>
      <div className={styles.header}>
        <div>
          <div className={styles.branchIdentity}>
            <h2>{branch.name}</h2>
            <StatusPill status={branch.is_active ? 'ACTIVE' : 'INACTIVE'} />
          </div>
          <p className={styles.address}>{branch.address || 'No address set'}</p>
        </div>
        <div className={styles.headerActions}>
          <Button variant="outline" size="sm" icon={QrCode} onClick={onQr}>QR code</Button>
          <CopyButton value={typeof window === 'undefined' ? publicPath : `${window.location.origin}${publicPath}`} label="Customer link" />
          {can('queue', 'view') && (
            <Link className="btn btn-outline btn-sm" href={`/display/${business.slug}/${branch.slug}`} target="_blank" rel="noopener noreferrer"><MonitorPlay size={16} /> TV display</Link>
          )}
        </div>
      </div>
      <nav className={styles.tabList} aria-label="Branch workspace sections">
        {sections.map((item) => (
          <Link
            key={item.key}
            className={`${styles.tab} ${section === item.key ? styles.activeTab : ''}`}
            href={`${path}?section=${item.key}`}
            aria-current={section === item.key ? 'page' : undefined}
            scroll={false}
          >
            {item.label}
          </Link>
        ))}
      </nav>
      <WorkspaceContent key={`${branchAccessKey}:${branch.id}:${section}`} branch={branch} section={section} onEdit={onEdit} />
    </>
  );
}
