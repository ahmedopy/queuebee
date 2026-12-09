'use client';

import Link from 'next/link';
import dynamic from 'next/dynamic';
import { useEffect, useState } from 'react';
import OverviewBranches from '@/components/overview-branches';
import {
  Activity,
  ArrowRight,
  ArrowUpRight,
  BarChart3,
  Building2,
  ClipboardList,
  Clock3,
  TicketCheck,
} from 'lucide-react';

import { useWorkspace } from '@/components/auth-context';
import NextStep from '@/components/next-step';
import {
  Button,
  EmptyState,
  ErrorNotice,
  Panel,
  PageHeading,
  StatCard,
  StatusPill,
} from '@/components/ui';
import { useLive } from '@/hooks/use-live';
import { api, DEMO_MODE } from '@/lib/api';
import { readCompleteConfiguration } from '@/lib/complete-configuration.mjs';
import { getAuthorizedBranches } from '@/lib/branch-access';
import { todayDhaka, timeDisplay } from '@/lib/format.mjs';

const BusinessSettingsPreview = dynamic(() => import('@/components/business-settings-preview'));
const BusinessSettingsLive = dynamic(() => import('@/components/business-settings-live'));

export default function Overview() {
  const {
    business,
    role,
    branchScope,
    membership,
    access,
    branchAccessKey,
    can,
    canAccessBranch,
  } = useWorkspace();
  const id = business?.id;
  const [settingsOpen, setSettingsOpen] = useState(false);
  const canOpenSettings = role === 'OWNER' && can('overview', 'view') &&
    access?.source === 'backend' && String(access.businessId) === String(id);

  useEffect(() => {
    function openBusinessSettings() {
      if (canOpenSettings) {
        setSettingsOpen(true);
      }
    }

    window.addEventListener(
      'queuebee:open-business-settings',
      openBusinessSettings,
    );

    return () => {
      window.removeEventListener(
        'queuebee:open-business-settings',
        openBusinessSettings,
      );
    };
  }, [canOpenSettings]);

  const canSeeQueue = can('queue', 'view');
  const canSeeCounters = can('counters', 'view');
  const canSeeBranches =
    can('branches', 'view') ||
    canSeeQueue ||
    canSeeCounters ||
    can('services', 'view') ||
    can('reports', 'view') ||
    can('team', 'view');

  const { data, loading, error, refresh } = useLive(
    async () => {
      if (!id) {
        return { branches: [], counters: [], tickets: [] };
      }

      const [branches, counters, todayTickets, servingTickets] =
        await Promise.all([
          canSeeBranches
            ? getAuthorizedBranches({
              businessId: id,
              role,
              membership,
              branchScope,
              access,
            })
            : [],
          canSeeCounters ? readCompleteConfiguration(api, '/counters/', { business: id }) : [],
          canSeeQueue
            ? readCompleteConfiguration(api, '/tickets/', { business: id, local_date: todayDhaka() })
            : [],
          canSeeQueue
            ? readCompleteConfiguration(api, '/tickets/', { business: id, status: 'SERVING' })
            : [],
        ]);

      const tickets = Array.isArray(todayTickets) && Array.isArray(servingTickets) ? [
        ...new Map(
          [...todayTickets, ...servingTickets].map((ticket) => [
            String(ticket.id),
            ticket,
          ]),
        ).values(),
      ] : null;

      return {
        branches: branches.filter((branch) => canAccessBranch(branch.id)),
        counters,
        tickets,
      };
    },
    [
      id,
      role,
      branchScope,
      branchAccessKey,
      canSeeQueue,
      canSeeCounters,
      canSeeBranches,
    ],
    15000,
  );

  const canSeeServices = can('services', 'view');
  const canSeeTeam = can('team', 'view');
  const configuration = useLive(async () => {
    if (!id || !canSeeBranches) return null;
    const requests = {
      services: canSeeServices ? readCompleteConfiguration(api, '/services/', { business: id }) : null,
      offerings: canSeeServices ? readCompleteConfiguration(api, '/branch-services/', { business: id }) : null,
      mappings: canSeeServices && canSeeCounters ? readCompleteConfiguration(api, '/counter-services/', { business: id }) : null,
      members: canSeeTeam ? readCompleteConfiguration(api, '/memberships/', { business: id }) : null,
    };
    const results = await Promise.allSettled(Object.values(requests));
    return Object.fromEntries(Object.keys(requests).map((key, index) => [key, results[index].status === 'fulfilled' ? results[index].value : null]));
  }, [id, branchAccessKey, canSeeBranches, canSeeServices, canSeeCounters, canSeeTeam]);
  const branches = data?.branches || [];
  const counters = data?.counters || [];
  const tickets = data?.tickets || [];

  const waiting = tickets.filter((ticket) => ticket.status === 'WAITING').length;
  const called = tickets.filter((ticket) => ticket.status === 'CALLED').length;
  const serving = tickets.filter((ticket) => ticket.status === 'SERVING').length;
  const completed = tickets.filter(
    (ticket) => ticket.status === 'COMPLETED',
  ).length;

  // Keep the overview lightweight: these actions rely on already fetched data.
  // More detailed service/mapping dependencies are checked on the Counters page.
  const noBranches = !loading && canSeeBranches && branches.length === 0;
  const availableCounters = counters.filter(
    (counter) =>
      branches.some((branch) => String(branch.id) === String(counter.branch)) &&
      counter.is_active !== false,
  );
  const noCounters =
    !loading && canSeeCounters && Array.isArray(data?.counters) && branches.length > 0 && availableCounters.length === 0;
  const allClosed =
    !loading &&
    canSeeCounters &&
    availableCounters.length > 0 &&
    !availableCounters.some((counter) => counter.is_open);

  const nextAction = noBranches
    ? {
      title: 'Set up your branch',
      description:
        can('branches', 'edit')
          ? 'Start with a branch so customers know where to join.'
          : 'Ask your owner to create or assign a branch.',
      label: can('branches', 'edit') ? 'Create branch' : null,
      href: '/app/branches',
    }
    : noCounters
      ? {
        title: 'Get a counter ready',
        description:
          !can('counters', 'edit')
            ? 'Ask your owner or manager to create and activate a counter.'
            : 'Add an active counter before your team starts serving.',
        label: can('counters', 'edit') ? 'Set up counters' : null,
        href: '/app/counters',
      }
      : allClosed
        ? {
          title: 'Open a counter to start serving',
          description: 'Counters are available but none is open right now.',
          label: can('counters', 'edit') ? 'Open counters' : null,
          href: '/app/counters',
        }
        : null;

  const quick = [
    {
      href: '/app/queue',
      title: 'Manage live queue',
      desc: 'Call and serve tickets',
      icon: Activity,
    },
    {
      href: '/app/counters',
      title: role === 'STAFF' ? 'Open counters' : 'Set up counters',
      desc: 'Open desks for service',
      icon: ClipboardList,
    },
    {
      href: '/app/branches',
      title: 'Share your QR',
      desc: 'Let customers check in',
      icon: Building2,
    },
  ].filter((action) => {
    const page = action.href === '/app/queue'
      ? 'queue'
      : action.href === '/app/counters'
        ? 'counters'
        : 'branches';

    return can(page, 'view');
  });

  if (settingsOpen && canOpenSettings) {
    const SettingsPanel = DEMO_MODE ? BusinessSettingsPreview : BusinessSettingsLive;
    return (
      <>
        <PageHeading title="Business settings" />
        <SettingsPanel
          key={`${id}:${branchAccessKey}`}
          branches={branches}
          onBack={() => setSettingsOpen(false)}
        />
      </>
    );
  }

  return (
    <>
      <PageHeading title="Overview" />
      <ErrorNotice error={error} onRetry={refresh} />

      {nextAction && (
        <NextStep
          compact
          title={nextAction.title}
          description={nextAction.description}
          actionLabel={nextAction.label}
          href={nextAction.label ? nextAction.href : undefined}
        />
      )}

      <div className="grid-4 compact-stats-grid">
        <StatCard
          label="Waiting now"
          value={loading ? '…' : canSeeQueue && Array.isArray(data?.tickets) ? waiting : '—'}
          icon={Clock3}
          tone="yellow"
          note="Tickets ready to be called"
        />
        <StatCard
          label="Called"
          value={loading ? '…' : canSeeQueue && Array.isArray(data?.tickets) ? called : '—'}
          icon={TicketCheck}
          tone="purple"
          note="Waiting at a counter"
        />
        <StatCard
          label="Being served"
          value={loading ? '…' : canSeeQueue && Array.isArray(data?.tickets) ? serving : '—'}
          icon={Activity}
          tone="green"
          note="Service in progress"
        />
        <StatCard
          label="Completed today"
          value={loading ? '…' : canSeeQueue && Array.isArray(data?.tickets) ? completed : '—'}
          icon={BarChart3}
          note="Tickets served today"
        />
      </div>

      {canSeeBranches && branches.length > 0 && (
        <OverviewBranches
          branches={branches.filter((branch) => canAccessBranch(branch.id))}
          tickets={canSeeQueue && !loading && !error ? data?.tickets : null}
          counters={canSeeCounters && !loading && !error ? data?.counters : null}
          configuration={configuration.loading || configuration.error ? null : configuration.data}
          canSeeServices={canSeeServices}
          canSeeTeam={canSeeTeam}
          canSeeCounters={canSeeCounters}
          canManage={can('branches', 'view')}
          canQueue={canSeeQueue}
        />
      )}

      <div className="split-2-1">
        <div>
          <Panel
            title="Quick actions"
            subtitle="Everything your team needs, within reach"
            action={canOpenSettings && (
              <Button size="sm" variant="outline" onClick={() => setSettingsOpen(true)}>
                {DEMO_MODE ? "Business settings · Preview" : "Business settings"}
              </Button>
            )}
          >
            <div className="quick-action-grid">
              {quick.map((action) => {
                const Icon = action.icon;

                return (
                  <Link
                    href={action.href}
                    key={action.href}
                    className="quick-action"
                  >
                    <div className="quick-icon">
                      <Icon size={19} />
                    </div>
                    <div>
                      <strong>{action.title}</strong>
                      <small>{action.desc}</small>
                    </div>
                    <ArrowUpRight size={15} />
                  </Link>
                );
              })}
            </div>
          </Panel>

          <Panel
            title="Recent tickets"
            subtitle="Today's latest ticket activity"
            action={
              canSeeQueue
                ? (
                  <Link className="link-teal" href="/app/queue">
                    View all <ArrowRight size={15} />
                  </Link>
                )
                : null
            }
          >
            <div className="row-list">
              {
                tickets.length === 0
                  ? (
                    <EmptyState
                      title="No tickets yet"
                      description={
                        canSeeQueue
                          ? 'Share your branch QR link to receive the first one.'
                          : 'Queue details are not available for your role.'
                      }
                    />
                  )
                  : (
                    [...tickets]
                      .sort(
                        (first, second) =>
                          new Date(second.created_at) - new Date(first.created_at),
                      )
                      .slice(0, 6)
                      .map((ticket) => (
                        <div className="row-list-item" key={ticket.id}>
                          <div>
                            <strong className="token-mono">
                              {ticket.display_token ||
                                `${ticket.prefix_snapshot}-${String(ticket.number).padStart(3, '0')}`}
                            </strong>
                            <span className="cell-sub">
                              {ticket.service_name || ticket.service || 'Service'}
                              {' · '}
                              {timeDisplay(ticket.created_at)}
                            </span>
                          </div>
                          <StatusPill status={ticket.status} />
                        </div>
                      ))
                  )
              }
            </div>
          </Panel>
        </div>

        <div>
          {branches.length === 0 && (
            <Panel title="Your branches">
              <EmptyState
                title="No branches available"
                description={canSeeBranches
                  ? 'Complete setup or check your assigned branches.'
                  : 'No branches are available to your role.'}
              />
            </Panel>
          )}

          <Panel title="Today's focus" subtitle="A simple path to a smooth day">
            <div className="activity-steps">
              <div className="activity-step">
                <span className="activity-number">1</span>
                <div>
                  <h4>Make sure your counters are open</h4>
                  <p>Staff can only call tickets from an open counter.</p>
                </div>
              </div>
              <div className="activity-step">
                <span className="activity-number">2</span>
                <div>
                  <h4>Share your branch QR link</h4>
                  <p>Customers join from their own phones, without logging in.</p>
                </div>
              </div>
              <div className="activity-step">
                <span className="activity-number">3</span>
                <div>
                  <h4>Call, serve, and complete</h4>
                  <p>Your customer and TV screens stay in sync automatically.</p>
                </div>
              </div>
            </div>
          </Panel>
        </div>
      </div>
    </>
  );
}
