'use client';

import { ErrorAlert } from '@/components/error-toast';
import { useEffect, useState } from 'react';
import {
  DoorClosed,
  DoorOpen,
  MonitorPlay,
  PhoneCall,
  RefreshCw
} from 'lucide-react';

import Link from 'next/link';
import NextStep from '@/components/next-step';
import QueueOperations from '@/components/queue-operations';
import QueueTicketActions from '@/components/queue-ticket-actions';
import { useWorkspace } from '@/components/auth-context';
import {
  Button,
  ErrorNotice,
  Modal,
  PageHeading,
  Panel,
  StatusPill
} from '@/components/ui';

import { api, apiAll } from '@/lib/api';
import { getAuthorizedBranches } from '@/lib/branch-access';
import { todayDhaka } from '@/lib/format.mjs';
import { useLive } from '@/hooks/use-live';

function readinessLabel(counter, info, loadError) {
  if (!counter.is_active) {
    return 'Counter inactive';
  }
  if (!counter.is_open) {
    return 'Counter closed';
  }
  if (!info || loadError) {
    return 'Eligibility unavailable — refresh';
  }
  if (info.state === 'INACTIVE') {
    return 'Counter or branch inactive';
  }
  if (info.state === 'BUSY') {
    return 'Counter occupied';
  }
  if (!info.has_eligible_mapping) {
    return 'No active service assignment';
  }
  const count = info.eligible_waiting_count;
  if (count === 0) {
    return 'No eligible waiting tickets';
  }
  return `${count} eligible waiting ${count === 1 ? 'ticket' : 'tickets'}`;
}

export default function Queue({ contextBranchId = null } = {}) {
  const {
    business,
    role,
    branchScope,
    membership,
    access,
    branchAccessKey,
    can,
    canAccessBranch
  } = useWorkspace(),
    id = business?.id,
    [branchId, setBranchId] = useState(''),
    [error, setError] = useState(null),
    [busy, setBusy] = useState(''),
    [closeDay, setCloseDay] = useState(null);

  const contextual = contextBranchId != null;


  const canView = can('queue', 'view') && (!contextual || (can('branches', 'view') && canAccessBranch(contextBranchId))),
    canEdit = can('queue', 'edit'),
    canOperateCounters = can('counters', 'edit');


  useEffect(() => {
    if (contextual) return;
    const query = typeof window !== 'undefined' ? new URLSearchParams(window.location.search).get('branch') : null;
    if (query) setBranchId(query);
  }, [contextual]);

  const {
    data,
    loading,
    error: loadError,
    refresh
  } = useLive(async () => {
    if (!id || !canView) return {
      branches: [],
      counters: [],
      tickets: [],
      days: [],
      selected: null
    };
    const branches = await getAuthorizedBranches({
      businessId: id,
      role,
      membership,
      branchScope,
      access
    });
    const selected = contextual
      ? branches.find(b => String(b.id) === String(contextBranchId))
      : branches.find(b => String(b.id) === String(branchId)) || branches[0];
    if (!selected) return {
      branches,
      counters: [],
      tickets: [],
      days: [],
      selected: null
    };
    const [counters, todayTickets, servingTickets, days, summary] = await Promise.all([apiAll('/counters/', {
      business: id,
      branch: selected.id
    }), apiAll('/tickets/', {
      business: id,
      branch: selected.id,
      local_date: todayDhaka()
    }), apiAll('/tickets/', {
      business: id,
      branch: selected.id,
      status: 'SERVING'
    }), !canEdit || role === 'STAFF' ? Promise.resolve([]) : apiAll('/queue-days/', {
      business: id,
      branch: selected.id,
      local_date: todayDhaka()
    }), api('/queue/summary/', {
      params: {
        business: id,
        branch: selected.id,
        counter_readiness: 1
      }
    })
      .then(result => result ?? null)
      .catch(() => null)]);
    // Prior-day SERVING tickets stay actionable after midnight; never filter them out.
    const tickets = [...new Map([...todayTickets, ...servingTickets].map(t => [String(t.id), t])).values()];
    return {
      branches,
      counters,
      tickets,
      days,
      selected,
      readiness:summary?.counter_readiness??null,
      closingReview:summary?.closing_review
    };
  }, [id, branchId, contextBranchId, role, branchScope, branchAccessKey, canView, canEdit],5000);
  const branches = data?.branches || [],
    selected = data?.selected,
    counters = (data?.counters || []).filter(c=>!c.archived_at),
    tickets = data?.tickets || [],
    days = data?.days || [];
  const activeByCounter = counterId => tickets.find(t => Number(t.counter) === Number(counterId) && ['CALLED', 'SERVING'].includes(t.status));
  const groups = {
    WAITING: [],
    CALLED: [],
    SERVING: [],
    HOLD: []
  };
  for (const t of tickets) if (groups[t.status]) groups[t.status].push(t);
  for (const key of Object.keys(groups)) groups[key].sort((a, b) => Date.parse(a.created_at) - Date.parse(b.created_at) || a.id - b.id);
  async function act(key, path, data) {
    setError(null);
    setBusy(key);
    try {
      await api(path, {
        method: 'POST',
        data: data || {},
        params: {
          business: id
        }
      });
      await refresh();
    } catch (e) {
      setError(e);
      await refresh();
    } finally {
      setBusy('');
    }
  }
  async function toggle(counter) {
    setError(null);
    setBusy(`toggle-${counter.id}`);
    try {
      await api(`/counters/${counter.id}/`, {
        method: 'PATCH',
        params: {
          business: id
        },
        data: {
          is_open: !counter.is_open
        }
      });
      await refresh();
    } catch (e) {
      setError(e);
    } finally {
      setBusy('');
    }
  }
  async function closeQueueDay() {
    if (!closeDay) return;
    await act('close-day', `/queue-days/${closeDay.id}/close/`);
    setCloseDay(null);
  }
  if (!canView || (selected && (!canAccessBranch(selected.id) || (contextual && String(selected.id) !== String(contextBranchId))))) {
    return <ErrorAlert>You do not have permission to view this queue.</ErrorAlert>;
  }
  return <>
    {!contextual && <PageHeading title="Live queue dashboard" />}
    {data?.closingReview?.required&&<div role="status" className="hint">Closing review required: {data.closingReview.tickets} active tickets, {data.closingReview.blocked_journeys} blocked journeys, {data.closingReview.appointments} reservations. Resolve remaining visits using existing queue and appointment actions.</div>}
    <div className="queue-filter-header">
      {!contextual ? <div className="flex-start">
        <strong style={{
          fontSize: 12
        }}>Branch</strong>
        <select
          className="filter-select"
          aria-label="Selected branch"
          value={selected?.id || ''}
          onChange={e => setBranchId(e.target.value)}
        >
          {branches.map(b => <option key={b.id} value={b.id}>{b.name}</option>)}
        </select>
      </div> : <strong>Live queue</strong>}
      <div className="flex-start queue-toolbar-actions">
        <span className="live-indicator">
          <i /> AUTO-REFRESH 5s</span>
        {!contextual && selected?.slug && <Link
          href={`/display/${business?.slug}/${selected.slug}`}
          target="_blank"
          className="btn btn-outline btn-sm"
        >
          <MonitorPlay size={15} /> Open TV display
        </Link>}
        <Button
          variant="outline"
          size="sm"
          icon={RefreshCw}
          onClick={() => refresh()}
          loading={loading}
        >
          Refresh now
        </Button>
      </div>
    </div>
    <ErrorNotice error={error || loadError} onRetry={refresh} />
    {loading && !selected && <p className="hint" role="status">Loading queue…</p>}
    {
      !selected && !loading && !loadError
        ? <NextStep
          title={contextual ? 'Branch queue unavailable' : 'No branch available'}
          description={contextual ? 'This branch is unavailable in your authorized workspace.' : role === 'OWNER' ? 'Create a branch to start your queue.' : 'Ask your owner to create or assign a branch.'}
          actionLabel={!contextual && can('branches', 'edit') ? 'Create branch' : null}
          href={!contextual && can('branches', 'edit') ? '/app/branches' : undefined}
        />
        : <>
          {!loading && selected && !counters.length && !loadError && <NextStep
            title="No counters in this branch"
            description={
              !can('counters', 'edit') ? 'Ask someone with counter editing permission to configure a counter.' : 'Create a counter and connect it to an eligible service to start serving.'
            }
            actionLabel={!can('counters', 'edit') ? 'Refresh counters' : 'Configure counters'}
            href={!can('counters', 'edit') ? undefined : '/app/counters'}
            onAction={!can('counters', 'edit') ? refresh : undefined}
          />}
          {!loading && selected && counters.length > 0 && !counters.some(c => c.is_open && c.is_active !== false) && !loadError && <NextStep
            compact
            title={counters.some(c => c.is_active !== false) ? 'Counters are closed' : 'Counters are inactive'}
            description={
              counters.some(c => c.is_active !== false) ? 'Open a counter to start calling the next ticket.' : 'A counter must be activated before it can be opened.'
            }
            actionLabel={
              counters.some(c => c.is_active !== false) && canOperateCounters
                ? 'Open counter'
                : can('counters', 'edit') ? 'Manage counters' : undefined
            }
            href={counters.some(c => c.is_active !== false) || !can('counters', 'edit') ? undefined : '/app/counters'}
            onAction={
              canOperateCounters && counters.some(c => c.is_active !== false) ? () => toggle(counters.find(c => c.is_active !== false && !c.is_open)) : undefined
            }
          />}
          {selected && canView && canAccessBranch(selected.id) && (
            <QueueOperations
              key={`${id}:${branchAccessKey}:${selected.id}:${canEdit}`}
              branch={selected}
              counters={counters}
              tickets={tickets}
              groups={groups}
              readiness={data?.readiness}
              role={role}
              canEdit={canEdit}
              busy={busy}
              act={act}
              onRefresh={refresh}
              stale={Boolean(loadError)}
              renderCounters={(visibleCounters, renderToken, focusControl) => (
                <Panel title="Service counters" action={focusControl}>
                  <div className="queue-counters">
                    {visibleCounters.map(c => {
                      const current = activeByCounter(c.id);
                      const info = data?.readiness?.[String(c.id)];
                      return <div className={`counter-card ${!c.is_open ? 'offline' : ''}`} key={c.id}>
                        <div className="counter-top">
                          <div className="counter-title">
                            <div className="counter-mini-icon">
                              <DoorOpen size={18} />
                            </div>
                            <div>
                              <strong>
                                {c.label || `Counter ${c.number}`}
                              </strong>
                              <small>Counter #{c.number}</small>
                            </div>
                          </div>
                          <StatusPill status={!c.is_active ? 'INACTIVE' : c.is_open ? 'OPEN' : 'CLOSED'} />
                        </div>
                        <div className="counter-card-center">
                          {
                            current
                              ? <>
                                <strong>
                                  {renderToken(current)}
                                </strong>
                                <span>
                                  {current.status === 'CALLED' ? 'Customer called' : 'Service in progress'}
                                </span>
                                <span>{current.service_name || current.service || 'Service'}</span>
                              </>
                              : <>
                                <strong
                                  style={{
                                    fontSize: 16,
                                    color: '#8ca39e'
                                  }}
                                >Idle</strong>
                                <span aria-live="polite">
                                  {readinessLabel(c, info, loadError)}
                                </span>
                                {!!info?.eligible_services?.length && <span className="cell-sub">
                                  {info.eligible_services.join(', ')}
                                </span>}
                              </>
                          }
                        </div>
                        <div className="counter-card-actions">
                          {canOperateCounters && <Button
                            variant="outline"
                            disabled={!c.is_active}
                            size="sm"
                            loading={busy === `toggle-${c.id}`}
                            onClick={() => toggle(c)}
                            icon={c.is_open ? DoorClosed : DoorOpen}
                          >
                            {c.is_open ? 'Close' : 'Open'}
                          </Button>}
                          {canEdit && <Button
                            size="sm"
                            disabled={!c.is_open || !c.is_active || !!current || !!busy || !!loadError || info?.can_call_next !== true}
                            loading={busy === `call-${c.id}`}
                            onClick={() => act(`call-${c.id}`, `/counters/${c.id}/call-next/`)}
                            icon={PhoneCall}
                          >Call next</Button>}
                          {current && (
                            <QueueTicketActions
                              ticket={current}
                              canEdit={canEdit && !loadError}
                              busy={busy}
                              act={act}
                            />
                          )}
                        </div>
                      </div>;
                    })}
                    {!visibleCounters.length && !loading && <p className="queue-no-counter-note">No counters to operate yet.</p>}
                  </div>
                </Panel>
              )}
            />
          )}
          {role !== 'STAFF' && canEdit && <Panel
            title="Today's queue days"
            subtitle="Closing a queue expires waiting/called tickets. Serving tickets can still finish."
            className="form-section"
          >
            <div className="row-list">
              {
                !days.length
                  ? <p className="hint">No queue days created for this branch yet.</p>
                  : days.map(q => <div className="row-list-item" key={q.id}>
                    <div>
                      <div className="row-title">QueueDay #{q.id} · {q.local_date}</div>
                      <span className="row-sub">Offering #{q.branch_service} · last issued #{q.last_number}</span>
                    </div>
                    <div className="button-row">
                      <StatusPill status={q.status} />
                      {q.status === 'OPEN' && <Button
                        variant="danger-outline"
                        size="sm"
                        onClick={() => setCloseDay(q)}
                      >Close queue</Button>}
                    </div>
                  </div>)
              }
            </div>
          </Panel>}
        </>
    }
    {canEdit && <Modal
      open={!!closeDay}
      onClose={() => setCloseDay(null)}
      title="Close this queue day?"
      description="This operation cannot be reversed for the current date."
    >
      <div className="stack-sm">
        <p className="muted">Waiting and called tickets will expire. Tickets already being served will be allowed to complete. New joins for this queue day will be blocked.</p>
        <div className="button-row" style={{
          justifyContent: 'flex-end'
        }}>
          <Button variant="outline" onClick={() => setCloseDay(null)}>Cancel</Button>
          <Button
            variant="danger"
            loading={busy === 'close-day'}
            onClick={closeQueueDay}
          >Close queue day</Button>
        </div>
      </div>
    </Modal>}
  </>;
}
