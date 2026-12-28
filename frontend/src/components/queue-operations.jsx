'use client';

import { rowActivationProps } from '@/lib/row-activation.mjs';

import { useState } from 'react';
import dynamic from 'next/dynamic';
import Link from 'next/link';
import { useWorkspace } from './auth-context';
import { api, DEMO_MODE } from '@/lib/api';
import { useLive } from '@/hooks/use-live';
import { Activity, ArrowLeft, CheckCheck, Clock3, PhoneCall } from 'lucide-react';
import { Button, Modal, Panel, Pagination, StatCard, StatusPill, TableWrap } from '@/components/ui';
import { BulkActions, SelectAll, SelectionCheckbox, useBulkSelection } from '@/components/bulk-selection';
import { selectionStatus } from '@/lib/selection.mjs';
import { dateDisplay, statusLabel, timeDisplay, todayDhaka } from '@/lib/format.mjs';
import {
  ACTIVE_QUEUE_STATES,
  PREVIEW_LABELS,
  bulkPreviewImpact,
  elapsedMinutes,
  filterQueueTickets,
  previewActions,
  queueCounts,
  ticketService,
  ticketToken,
} from '@/lib/queue-presentation.mjs';
import QueueTicketActions from './queue-ticket-actions';
import LiveQueueAction, {liveActions,LIVE_LABELS} from './live-queue-action';
import styles from './queue-operations.module.css';

const QueueExceptionPreview = dynamic(() => import('./queue-exception-preview'));
const PAGE_SIZE = 20;
const GROUP_LABELS = {
  WAITING: 'Waiting room',
  CALLED: 'Called tickets',
  SERVING: 'In service',
  HOLD: 'On hold',
};

function TicketDetail({
  ticket,
  branch,
  counters,
  canEdit,
  busy,
  act,
  onBack,
  onPreview,
  onLive,
  manager,
}) {
  const {business}=useWorkspace();
  const {data:history,error:historyError}=useLive(()=>DEMO_MODE?Promise.resolve(null):api(`/tickets/${ticket.id}/history/`,{params:{business:business?.id,branch:branch.id}}),[business?.id,branch.id,ticket.id],5000);
  const counter = counters.find((row) => String(row.id) === String(ticket.counter));
  const times = [
    ['Joined queue', ticket.created_at],
    ['Called', ticket.called_at],
    ['Service started', ticket.started_at],
    ['Completed', ticket.completed_at],
    ['Closed', ticket.closed_at && !ticket.completed_at ? ticket.closed_at : null],
  ].filter(([, value]) => value);

  return (
    <>
      <div className={styles.detailHeading}>
        <h2>Ticket {ticketToken(ticket)}</h2>
        <StatusPill status={ticket.status} />
        <Button variant="outline" size="sm" icon={ArrowLeft} onClick={onBack}>Back to live queue</Button>
      </div>
      <div className={styles.detailGrid}>
        <Panel title="Current ticket">
          {[
            ['Service', ticketService(ticket)],
            ['Branch', branch.name],
            ['Counter', counter?.label || (ticket.counter_number ? `Counter ${ticket.counter_number}` : 'Not assigned')],
            ['Assigned operator', ticket.assigned_staff_id ? `Staff ${ticket.assigned_staff_id}` : 'Not assigned / unavailable'],
            ['Queue date', ticket.local_date || '—'],
            ['Waiting estimate', history?.metrics?.estimated_wait_minutes == null ? 'Unknown' : `${history.metrics.estimated_wait_minutes} min`],
            ['Estimated service duration', history?.metrics?.estimated_service_minutes == null ? 'Unknown' : `${history.metrics.estimated_service_minutes} min`],
            ['Elapsed ticket duration', history?.metrics?.elapsed_minutes == null ? 'Unknown' : `${history.metrics.elapsed_minutes} min`],
          ].map(([label, value]) => (
            <div className={styles.detailRow} key={label}>
              <span>{label}</span>
              <strong>{value}</strong>
            </div>
          ))}
          <div className={styles.actions}>
            <QueueTicketActions ticket={ticket} canEdit={canEdit} busy={busy} act={act} />
            {canEdit&&ticket.advanced_operations&&liveActions(ticket,manager).map(action=><Button key={action} size="sm" variant="outline" disabled={!!busy} onClick={()=>onLive(action,[ticket])}>{LIVE_LABELS[action]}</Button>)}
            {canEdit && !ticket.advanced_operations && previewActions(ticket).map((action) => (
              <Button
                key={action}
                size="sm"
                variant="outline"
                disabled={!!busy}
                onClick={() => onPreview(action, ticket.id)}
              >
                {PREVIEW_LABELS[action]} · Preview
              </Button>
            ))}
          </div>
        </Panel>
        <Panel title="Ticket history">
          {times.map(([label, value]) => (
            <div className={styles.detailRow} key={label}>
              <span>{label}</span>
              <strong>{dateDisplay(value)} · {timeDisplay(value)}</strong>
            </div>
          ))}
          {!times.length && <p className={styles.meta}>No timestamps available.</p>}
          <p className={styles.meta}>
            {DEMO_MODE ? "Preview timestamps." : historyError ? "Event history could not be loaded." : "Server-recorded ticket events are listed below."} Terminal tickets cannot reopen.
          </p>
          {history?.events?.map(event=><div className={styles.detailRow} key={event.id}><span>{event.reason}{event.detail?` · ${event.detail}`:""}</span><strong>{dateDisplay(event.created_at)} · {timeDisplay(event.created_at)}</strong></div>)}
          {history?.truncated&&<p className={styles.meta}>Showing the latest 100 events.</p>}
        </Panel>
      </div>
    </>
  );
}

export default function QueueOperations({
  branch,
  counters,
  tickets,
  groups,
  readiness,
  role,
  canEdit,
  busy,
  act,
  onRefresh,
  stale,
  renderCounters,
}) {
  const { can,business } = useWorkspace();
  const manager=role==='OWNER'||role==='MANAGER';
  const [mode, setMode] = useState('table');
  const [status, setStatus] = useState('WAITING');
  const [service, setService] = useState('');
  const [counterFilter, setCounterFilter] = useState('');
  const [focus, setFocus] = useState('');
  const [page, setPage] = useState(1);
  const [detailId, setDetailId] = useState(null);
  const [preview, setPreview] = useState(null);
  const [live,setLive]=useState(null);
  const advanced=tickets.some(t=>t.advanced_operations===true);
  const counts = queueCounts(tickets, todayDhaka());
  const activeStates=advanced?[...ACTIVE_QUEUE_STATES,'HOLD']:ACTIVE_QUEUE_STATES;
  counts.HOLD=groups.HOLD?.length||0;
  const activeTickets = activeStates.flatMap((key) => groups[key]||[]);
  const services = [...new Set(activeTickets.map(ticketService))].sort();
  const filters = { status, service, counter: counterFilter };
  const filtered = filterQueueTickets(activeTickets, filters);
  const eligibleIds = canEdit && !stale && (!advanced||manager)
    ? filtered
      .filter((ticket) => (advanced&&manager?['WAITING','CALLED','HOLD']:['WAITING','CALLED']).includes(ticket.status))
      .map((ticket) => ticket.id)
    : [];
  const scope = JSON.stringify([branch.id, status, service, counterFilter, mode, focus, canEdit, stale]);
  const selection = useBulkSelection(eligibleIds, scope);
  const currentPage = Math.min(page, Math.max(1, Math.ceil(filtered.length / PAGE_SIZE)));
  const pageRows = filtered.slice((currentPage - 1) * PAGE_SIZE, currentPage * PAGE_SIZE);
  const pageIds = pageRows.filter((ticket) => eligibleIds.includes(ticket.id)).map((ticket) => ticket.id);
  const pageSelection = selectionStatus(selection.selected, pageIds);
  const focusedCounter = counters.find((counter) => String(counter.id) === focus);
  const current = focusedCounter && activeTickets.find((ticket) =>
    String(ticket.counter) === focus && ['CALLED', 'SERVING'].includes(ticket.status),
  );
  const detail = tickets.find((ticket) => String(ticket.id) === detailId);
  const freshEdit = canEdit && !stale;
  const focusedReadiness = focusedCounter && readiness?.[String(focusedCounter.id)];
  const candidateNames = !stale && Array.isArray(focusedReadiness?.eligible_services) ? focusedReadiness.eligible_services : null;
  const nextCandidates = candidateNames ? groups.WAITING.filter((ticket) => candidateNames.includes(ticketService(ticket))) : null;
  const observedAt = Date.now();
  const queueDate = todayDhaka();
  const completedAtCounter = focusedCounter
    ? tickets.filter((ticket) =>
      ticket.status === 'COMPLETED' &&
      ticket.local_date === queueDate &&
      String(ticket.counter) === focus,
    ).length
    : 0;

  function changeFilter(setter, value) {
    setter(value);
    setPage(1);
    setPreview(null);
  }

  function openPreview(action, id) {
    if (!freshEdit || busy) return;
    setPreview({
      action,
      ids: id == null ? [...selection.selected] : [String(id)],
      single: id != null,
      scope,
    });
  }

  function openLive(action,rows){if(freshEdit&&!busy)setLive({action,ids:rows.map(t=>String(t.id)),scope});}
  const liveRows=live?.scope===scope?live.ids.map(id=>tickets.find(t=>String(t.id)===id)).filter(Boolean):[];
  function bulkActions(){
    if(advanced&&manager){
      const rows=selection.selected.map(id=>tickets.find(t=>String(t.id)===String(id))).filter(Boolean);
      return ['hold','resume','cancel','return'].filter(action=>rows.length&&rows.every(row=>liveActions(row,manager).includes(action))).map(action=>({label:LIVE_LABELS[action],onSelect:()=>openLive(action,rows)}));
    }
    return ['transfer','hold','cancel'].map(action=>({label:`${PREVIEW_LABELS[action]} · Preview`,onSelect:()=>openPreview(action)}));
  }
  const validPreview = freshEdit && preview?.scope === scope ? preview : null;
  let impact = null;
  if (validPreview?.single) {
    const row = tickets.find((ticket) => String(ticket.id) === validPreview.ids[0]);
    const eligible = row && previewActions(row).includes(validPreview.action);
    impact = {
      affected: eligible ? [row] : [],
      skipped: row && !eligible ? [row] : [],
      missing: row ? 0 : 1,
    };
  } else if (validPreview) {
    impact = bulkPreviewImpact(filtered, validPreview.ids, validPreview.action);
  }

  function clearFilters() {
    setStatus('');
    setService('');
    setCounterFilter('');
    setPage(1);
    setPreview(null);
  }

  function closeDetail() {
    setDetailId(null);
    setPreview(null);
  }

  function renderCheckbox(ticket) {
    return (
      <SelectionCheckbox
        checked={selection.has(ticket.id)}
        disabled={!eligibleIds.includes(ticket.id) || !!busy}
        label={`Select ${ticketToken(ticket)}`}
        onChange={(checked) => selection.toggle(ticket.id, checked)}
      />
    );
  }

  function tokenLink(ticket) {
    return (
      <button
        type="button"
        className={styles.tokenButton}
        onClick={() => setDetailId(String(ticket.id))}
      >
        {ticketToken(ticket)}
      </button>
    );
  }

  return (
    <div className={styles.workspace}>
      {stale && (
        <p role="status" className={styles.meta}>
          Showing last known queue data. Refresh before using new operational previews.
        </p>
      )}
      {detail && !validPreview && (
        <Modal open wide title={`Ticket ${ticketToken(detail)}`} onClose={closeDetail}>
        <TicketDetail
          ticket={detail}
          branch={branch}
          counters={counters}
          canEdit={freshEdit}
          busy={busy}
          act={act}
          onBack={closeDetail}
          onPreview={openPreview}
          onLive={openLive}
          manager={manager}
        />
        </Modal>
      )}
        <>
          {detailId && !detail && <p className={styles.meta}>That ticket is no longer in the loaded snapshot.</p>}
          <div className={styles.toolbar}>
            <strong>{role === 'STAFF' ? 'Counter focus · Operator workspace' : role === 'MANAGER' ? 'Floor manager · Branch operations' : role === 'OWNER' ? 'Business operations' : 'Queue operations'}</strong>
            {role === 'STAFF' ? <span className={styles.meta}>Select an authorized counter. Staff assignment, shifts and availability are not available.</span> : <div className={styles.actions}>
              {can('branches', 'view') && <Link className="btn btn-outline btn-sm" href={`/app/branches/${encodeURIComponent(branch.id)}`}>Branch workspace</Link>}
              {can('counters', 'view') && <Link className="btn btn-outline btn-sm" href={`/app/branches/${encodeURIComponent(branch.id)}?section=counters`}>Counters</Link>}
              {can('reports', 'view') && <Link className="btn btn-outline btn-sm" href="/app/reports">Reports</Link>}
            </div>}
          </div>
          <div className={styles.metrics}>
            <StatCard
              label={focusedCounter ? 'Eligible waiting' : 'Waiting'}
              value={focusedCounter ? (!stale ? focusedReadiness?.eligible_waiting_count ?? '—' : '—') : counts.WAITING}
              icon={Clock3}
              tone="yellow"
            />
            <StatCard
              label={focusedCounter ? 'Current service' : 'Called'}
              value={focusedCounter ? (current?.status === 'SERVING' ? 1 : 0) : counts.CALLED}
              icon={PhoneCall}
            />
            <StatCard
              label={focusedCounter ? 'Completed today' : 'Serving'}
              value={focusedCounter ? completedAtCounter : counts.SERVING}
              icon={Activity}
              tone="green"
            />
            <StatCard
              label={focusedCounter ? 'Estimated wait' : 'Completed today'}
              value={focusedCounter ? '—' : counts.COMPLETED}
              icon={CheckCheck}
              tone="green"
            />
          </div>
          <div className={styles.operationalGrid}>
            <div className={`${styles.counterArea} ${focusedCounter ? styles.focused : ''}`}>
              {renderCounters(
                focusedCounter ? [focusedCounter] : counters,
                tokenLink,
                <label className={styles.focusControl}>
                  <span className="sr-only">{role === 'STAFF' ? 'Counter focus' : 'Counter view'}</span>
                  <select
                    className="filter-select"
                    value={focus}
                    onChange={(event) => changeFilter(setFocus, event.target.value)}
                  >
                    <option value="">All counters</option>
                    {counters.map((counter) => (
                      <option key={counter.id} value={String(counter.id)}>
                        {counter.label || `Counter ${counter.number}`}
                      </option>
                    ))}
                  </select>
                </label>,
              )}
              {focusedCounter && (
                <>
                  <p className={styles.meta}>Counter focus only · No staff assignment inferred. Eligible waiting counts may overlap across counters; branch waiting is a unique ticket count.</p>
                  <Panel title="Next waiting candidates">
                    <p className={styles.meta}>Service-name matches from the loaded queue and server readiness. Actual next ticket is decided by Call Next on the backend.</p>
                    {nextCandidates === null ? <p className={styles.meta}>Eligibility data unavailable.</p> : nextCandidates.length ? nextCandidates.slice(0, 5).map((ticket) => (
                      <div className={styles.detailRow} key={ticket.id}>
                        {tokenLink(ticket)}<span>{ticketService(ticket)}</span>
                      </div>
                    )) : <p className={styles.meta}>No matching waiting tickets in the loaded snapshot.</p>}
                  </Panel>
                </>
              )}
            </div>
            <div className={styles.ticketArea}>
              <Panel
                title="Queue tickets"
                action={
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => changeFilter(setMode, mode === 'table' ? 'cards' : 'table')}
                  >
                    {mode === 'table' ? 'Cards' : 'Table'}
                  </Button>
                }
              >
                <div className={styles.toolbar}>
                  <select
                    className="filter-select"
                    aria-label="Ticket status"
                    value={status}
                    onChange={(event) => changeFilter(setStatus, event.target.value)}
                  >
                    <option value="">All active ({activeTickets.length})</option>
                    {activeStates.map((key) => (
                      <option key={key} value={key}>{statusLabel(key)} ({counts[key]})</option>
                    ))}
                  </select>
                  <select
                    className="filter-select"
                    aria-label="Service filter"
                    value={service}
                    onChange={(event) => changeFilter(setService, event.target.value)}
                  >
                    <option value="">All services</option>
                    {services.map((name) => <option key={name} value={name}>{name}</option>)}
                  </select>
                  <select
                    className="filter-select"
                    aria-label="Assigned counter filter"
                    value={counterFilter}
                    onChange={(event) => changeFilter(setCounterFilter, event.target.value)}
                  >
                    <option value="">All assignments</option>
                    <option value="unassigned">Unassigned</option>
                    {counters.map((counter) => (
                      <option key={counter.id} value={String(counter.id)}>
                        {counter.label || `Counter ${counter.number}`}
                      </option>
                    ))}
                  </select>
                  {(status || service || counterFilter) && (
                    <Button size="sm" variant="ghost" onClick={clearFilters}>Clear filters</Button>
                  )}
                </div>
                <p className={styles.meta}>
                  Branch ticket list · oldest first within each status. Counter eligibility and routing are decided by the server.
                </p>
                {freshEdit && mode === 'cards' && (
                  <div className={styles.selectionBar}>
                    <SelectAll selection={{
                      ...pageSelection,
                      total: pageIds.length,
                      selectAll: (checked) => selection.toggleGroup(pageIds, checked),
                    }} label="Select all tickets on this page" />
                    <BulkActions
                      selection={selection}
                      allowLoaded
                      disabled={!!busy}
                      actions={bulkActions()}
                    />
                  </div>
                )}
                {mode === 'table' ? (
                  <TableWrap>
                    <thead>
                      <tr>
                        {freshEdit && (
                          <th>
                            <SelectionCheckbox
                              checked={pageSelection.all}
                              mixed={pageSelection.mixed}
                              disabled={!pageIds.length || !!busy}
                              label="Select all tickets on this page"
                              onChange={(checked) => selection.toggleGroup(pageIds, checked)}
                            />
                          </th>
                        )}
                        <th>Token / service</th>
                        <th>Status / counter</th>
                        <th>Joined / wait</th>
                        <th className="bulk-action-cell" data-column-label="Actions">
                          {freshEdit && selection.selected.length ? (
                            <BulkActions
                              selection={selection}
                              disabled={!!busy}
                              allowLoaded
                              actions={bulkActions()}
                            />
                          ) : 'Actions'}
                        </th>
                      </tr>
                    </thead>
                    <tbody>
                      {pageRows.map((ticket) => (
                        <tr
                          key={ticket.id}
                          {...rowActivationProps(() => setDetailId(String(ticket.id)), `View ticket ${ticketToken(ticket)}`)}
                        >
                          {freshEdit && <td>{renderCheckbox(ticket)}</td>}
                          <td>
                            {tokenLink(ticket)}
                            <div className="cell-sub">{ticketService(ticket)}</div>
                          </td>
                          <td>
                            <StatusPill status={ticket.status} />
                            {ticket.counter != null && (
                              <div className="cell-sub">Counter {ticket.counter_number ?? ticket.counter}</div>
                            )}
                          </td>
                          <td>
                            {timeDisplay(ticket.created_at)}
                            {ticket.status === 'WAITING' && !stale && (
                              <div className="cell-sub">{elapsedMinutes(ticket.created_at, observedAt)} elapsed</div>
                            )}
                            {ticket.local_date && ticket.local_date !== queueDate && (
                              <div className="cell-sub">Previous queue day</div>
                            )}
                          </td>
                          <td>
                            <QueueTicketActions ticket={ticket} canEdit={canEdit} busy={busy} act={act} />
                          </td>
                        </tr>
                      ))}
                      {!pageRows.length && (
                        <tr><td colSpan={freshEdit ? 5 : 4}>No matching tickets.</td></tr>
                      )}
                    </tbody>
                  </TableWrap>
                ) : (
                  <div className="queue-columns">
                    {activeStates.filter((key) => !status || key === status).map((key) => (
                      <section key={key} className={`queue-column is-${key.toLowerCase()}`}>
                        <div className="queue-column-head">
                          <strong>{GROUP_LABELS[key]}</strong>
                          <span className="pill-count">
                            {filtered.filter((ticket) => ticket.status === key).length}
                          </span>
                        </div>
                        {pageRows.filter((ticket) => ticket.status === key).map((ticket) => (
                          <div className="ticket-card" key={ticket.id}>
                            <div className="ticket-card-top">
                              <div>
                                {freshEdit && renderCheckbox(ticket)} {tokenLink(ticket)}
                                <small>{ticketService(ticket)} · {timeDisplay(ticket.created_at)}</small>
                              </div>
                              <StatusPill status={ticket.status} />
                            </div>
                            {ticket.counter != null && (
                              <span className="cell-sub">Counter {ticket.counter_number ?? ticket.counter}</span>
                            )}
                            {ticket.local_date && ticket.local_date !== queueDate && (
                              <span className="cell-sub"> · Previous queue day</span>
                            )}
                            <QueueTicketActions ticket={ticket} canEdit={canEdit} busy={busy} act={act} />
                          </div>
                        ))}
                        {!pageRows.some((ticket) => ticket.status === key) && (
                          <p className={styles.meta}>No tickets in this section on the current page.</p>
                        )}
                      </section>
                    ))}
                  </div>
                )}
                <Pagination page={currentPage} setPage={setPage} total={filtered.length} pageSize={PAGE_SIZE} />
              </Panel>
            </div>
          </div>
        </>
      {freshEdit&&live&&liveRows.length===live.ids.length&&live.scope===scope&&<LiveQueueAction
        key={JSON.stringify([live.action,live.ids,liveRows.map(t=>t.status)])} action={live.action} rows={liveRows}
        manager={manager} counters={counters} businessId={business.id} branchId={branch.id} onClose={()=>setLive(null)} onRefresh={onRefresh}/>}
      {validPreview && impact && (
        <QueueExceptionPreview
          key={JSON.stringify([
            validPreview.action,
            validPreview.ids,
            impact.affected.map((ticket) => [ticket.id, ticket.status]),
          ])}
          action={validPreview.action}
          {...impact}
          counters={counters}
          readiness={stale ? null : readiness}
          activeTickets={activeTickets}
          onClose={() => setPreview(null)}
        />
      )}
    </div>
  );
}
