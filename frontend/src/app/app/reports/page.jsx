
'use client';

import { useState } from 'react';
import dynamic from 'next/dynamic';
import ReportBreakdown from '@/components/report-breakdown';
import styles from '@/components/analytics-workspace.module.css';
import {
  Activity,
  BarChart3,
  CheckCheck,
  Clock3,
  ClipboardList,
  RefreshCw,
  TicketCheck,
  Timer,
  Users,
  XCircle,
} from 'lucide-react';

import { useWorkspace } from '@/components/auth-context';
import {
  Button,
  EmptyState,
  ErrorNotice,
  PageHeading,
  Panel,
  StatCard,
} from '@/components/ui';
import { api, apiAll, DEMO_MODE } from '@/lib/api';
import { duration, todayDhaka } from '@/lib/format.mjs';
import { useLive } from '@/hooks/use-live';

const AnalyticsPreview = dynamic(() => import('@/components/analytics-preview'));
const AnalyticsLive = dynamic(() => import('@/components/analytics-live'));

export default function Reports() {
  const {
    business,
    role,
    branchScope,
    access,
    branchAccessKey,
    can,
    canAccessBranch,
  } = useWorkspace();

  const id = business?.id;

  const [date, setDate] = useState(todayDhaka());
  const [branchId, setBranchId] = useState('');
  const [preview, setPreview] = useState(false);

  const { data, error, loading, refresh } = useLive(
    async () => {
      if (!id || !can('reports', 'view')) {
        return {
          branches: [],
          report: null,
        };
      }

      const branches = (
        await apiAll('/branches/', { business: id })
      ).filter((branch) => canAccessBranch(branch.id));

      const chosen =
        branches.find(b => String(b.id) === String(branchId)) ||
        null;

      const report = await api('/reports/overview/', {
        params: {
          business: id,
          date,
          branch: chosen?.id || undefined,
        },
      });

      return {
        branches,
        report,
      };
    },
    [
      id,
      date,
      branchId,
      branchScope,
      branchAccessKey,
      role,
      can('reports', 'view'),
    ],
  );

  if (!can('reports', 'view')) {
    return (
      <>
        <PageHeading title="Reports" />
        <p>You do not have permission to view reports.</p>
      </>
    );
  }

  if (preview) {
    return (
      <>
        <PageHeading title={DEMO_MODE ? "Queue reports — preview" : "Advanced analytics"} />
        {DEMO_MODE ? <AnalyticsPreview key={`${id}:${branchAccessKey}`} onBack={() => setPreview(false)} /> :
        <AnalyticsLive key={`${id}:${branchAccessKey}`} onBack={() => setPreview(false)} />}
      </>
    );
  }

  const r = data?.report || {};
  const branches = data?.branches || [];

  const stats = [
    {
      label: 'Total tickets',
      key: 'total',
      icon: ClipboardList,
    },
    {
      label: 'Waiting',
      key: 'waiting',
      icon: Clock3,
      tone: 'yellow',
    },
    {
      label: 'Called',
      key: 'called',
      icon: TicketCheck,
      tone: 'purple',
    },
    {
      label: 'Serving',
      key: 'serving',
      icon: Activity,
      tone: 'green',
    },
    {
      label: 'Completed',
      key: 'completed',
      icon: CheckCheck,
      tone: 'green',
    },
    {
      label: 'No-show',
      key: 'no_show',
      icon: XCircle,
      tone: 'red',
    },
    {
      label: 'Cancelled',
      key: 'cancelled',
      icon: XCircle,
    },
    {
      label: 'Expired',
      key: 'expired',
      icon: Timer,
    },
  ];

  const serviceCounts = r.service_counts || r.services || [];

  const max = Math.max(
    1,
    ...serviceCounts.map(
      (service) => Number(service.count || service.total) || 0,
    ),
  );

  return (
    <>
      <PageHeading title="Queue reports" />

      <Panel
        title="Report filters"
        subtitle="All date calculations use Asia/Dhaka local time."
        className="report-filter-panel"
      >
        <div className="filter-row report-filter-row">
          <label className="field">
            <span className="field-label">Date</span>

            <input
              className="filter-input"
              aria-label="Report date"
              type="date"
              value={date}
              onChange={(event) => setDate(event.target.value)}
              max={todayDhaka()}
            />
          </label>

          <label className="field">
            <span className="field-label">Branch</span>

            <select
              className="filter-select"
              aria-label="Report branch"
              value={branchId}
              onChange={(event) => setBranchId(event.target.value)}
            >
              <option value="">
                {role === 'OWNER' || access?.allBranches
                  ? 'All branches'
                  : 'All assigned branches'}
              </option>

              {branches.map((branch) => (
                <option key={branch.id} value={branch.id}>
                  {branch.name}
                </option>
              ))}
            </select>
          </label>
          <Button
            variant="outline"
            size="sm"
            icon={RefreshCw}
            onClick={() => refresh()}
          >
            Refresh
          </Button>
          <Button
            size="sm"
            variant="outline"
            onClick={() => setPreview(true)}
          >
            {DEMO_MODE ? "Advanced analytics · Preview" : "Advanced analytics"}
          </Button>
        </div>
      </Panel>

      <ErrorNotice error={error} onRetry={refresh} />

      <div className={`grid-4 compact-stats-grid report-stats-grid ${styles.reportStats}`}>
        {stats.map((stat) => (
          <StatCard
            key={stat.key}
            label={stat.label}
            value={loading ? '…' : r[stat.key] ?? '—'}
            icon={stat.icon}
            tone={stat.tone}
          />
        ))}
      </div>

      <div className={`grid-2 ${styles.timingGrid}`}>
        <Panel
          title="Average wait time"
          subtitle="From arrival until called"
        >
          <div className="kpi-inline">
            <strong>
              {duration(r.average_wait_seconds)}
            </strong>
            <span>Across tickets with a call timestamp</span>
          </div>
        </Panel>

        <Panel
          title="Average service time"
          subtitle="From service start until completion"
        >
          <div className="kpi-inline">
            <strong>
              {duration(r.average_service_seconds)}
            </strong>
            <span>Across completed services</span>
          </div>
        </Panel>
      </div>

      <div className={styles.grid}>
        <ReportBreakdown report={!loading && !error ? data?.report : null} />
        <Panel
          title="Tickets by service"
          subtitle="Service-level volume for the selected date and branch"
        >
          {
            serviceCounts.length
              ? (
                serviceCounts.map((service, index) => (
                  <div
                    className="report-bar-row"
                    key={service.service_id || index}
                  >
                    <span>
                      {service.service ||
                        service.service_name ||
                        service.name ||
                        'Service'}
                    </span>

                    <div className="report-bar-track">
                      <div
                        style={{
                          width: `${(100 *
                            (Number(service.count ?? service.total) || 0)) /
                            max
                            }%`,
                        }}
                      />
                    </div>

                    <strong>
                      {service.count ?? service.total ?? 0}
                    </strong>
                  </div>
                ))
              )
              : (
                <EmptyState
                  icon={BarChart3}
                  title="No service breakdown available"
                  description="When the report API supplies service_counts, the breakdown appears here. The backend example only guarantees headline metrics."
                />
              )
          }
        </Panel>
      </div>
    </>
  );
}
