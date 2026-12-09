'use client';

import { useState } from 'react';
import { Button, Field, Modal, Notice, TableWrap } from '@/components/ui';
import { PREVIEW_LABELS, ticketService, ticketToken, exceptionDestination } from '@/lib/queue-presentation.mjs';
import styles from './queue-operations.module.css';
import { simulateException, simulateExceptionBatch, sampleWaitingOrder } from '@/lib/queue-simulation.mjs';

// No API calls and no production mutation. Server-side policy, eligibility,
// capacity, customer consent and audit contracts are still required.
export default function QueueExceptionPreview({
  action,
  affected,
  skipped,
  missing = 0,
  counters,
  readiness,
  activeTickets = [],
  onClose,
}) {
  const [reason, setReason] = useState('');
  const [destination, setDestination] = useState('');
  const [reviewed, setReviewed] = useState(false);
  const [capacity, setCapacity] = useState('unknown');
  const [qualified, setQualified] = useState(false);
  const [consent, setConsent] = useState(false);
  const [fail, setFail] = useState(false);
  const [simulation, setSimulation] = useState(null);
  const [remainingCapacity, setRemainingCapacity] = useState('1');
  const [position, setPosition] = useState('original');
  const [sampleHistory, setSampleHistory] = useState([]);
  const needsCounter = ['transfer', 'specific-call', 'handover'].includes(action);
  const sourceIds = new Set(affected.map((ticket) => String(ticket.counter)));
  const options = counters.filter((counter) => !sourceIds.has(String(counter.id)));
  const target = options.find(counter => String(counter.id) === destination);
  const occupied = activeTickets.some(ticket => String(ticket.counter) === destination && ['CALLED', 'SERVING'].includes(ticket.status));
  const impacts = affected.map(ticket => ({ ticket, result: needsCounter ? exceptionDestination(ticket, target, readiness?.[destination], occupied) : 'Unknown · server validation required' }));
  const blocked = impacts.filter(row => row.result.startsWith('Blocked')).length;
  const destinationAvailable = Boolean(target) && blocked < affected.length;
  const scenario = { reason, counter: target, readiness: readiness?.[destination], occupied, capacity, remainingCapacity: Number(remainingCapacity), position, qualified, consent, fail };
  const simulations = simulateExceptionBatch(affected, action, scenario);
  const ready = simulations.some(row => row.state === 'Sample eligible');
  // One destination cannot simultaneously receive multiple occupied tickets.
  const combinedConflict = needsCounter && ['specific-call','handover'].includes(action) && affected.length > 1;
  function invalidate() { setReviewed(false); setSimulation(null); }

  function positionLabel(ticket) {
    if (ticket.status !== 'WAITING') return '';
    const order = sampleWaitingOrder(activeTickets, sampleHistory, ticket);
    const index = order?.indexOf(String(ticket.id)) ?? -1;
    return index < 0 ? 'Sample position unknown' : `Loaded same-service sample position: ${index + 1} of ${order.length}`;
  }


  return (
    <Modal open onClose={onClose} title={`${PREVIEW_LABELS[action]} — preview`} wide>
      <Notice tone="info">Design preview only. No ticket, token, customer or counter will be changed.</Notice>
      <div className={styles.detailGrid}>
        <div>
          {needsCounter && (
            <Field label="Destination counter (preview)" required>
              <select
                value={destination}
                onChange={(event) => {
                  setDestination(event.target.value);
                  invalidate();
                }}
              >
                <option value="">Select a counter</option>
                {options.map((counter) => (
                  <option key={counter.id} value={counter.id} disabled={counter.is_active !== true || counter.is_open !== true}>{counter.label || `Counter ${counter.number}`} {counter.is_active !== true || counter.is_open !== true ? '· unavailable' : ''}</option>
                ))}
              </select>
            </Field>
          )}
          {needsCounter && <>
            <Field label="Sample destination capacity"><select value={capacity} onChange={event => { setCapacity(event.target.value); invalidate(); }}><option value="unknown">Unknown</option><option value="available">Available (sample)</option><option value="full">Full (sample)</option></select></Field>
            {capacity === 'available' && <Field label="Remaining sample destination capacity"><input type="number" min="1" max="100" value={remainingCapacity} onChange={event => { setRemainingCapacity(event.target.value); invalidate(); }} /></Field>}
            <label><input type="checkbox" checked={qualified} onChange={event => { setQualified(event.target.checked); invalidate(); }} /> Qualified replacement in sample</label>
            {['transfer','handover'].includes(action) && <label><input type="checkbox" checked={consent} onChange={event => { setConsent(event.target.checked); invalidate(); }} /> Customer approved sample change</label>}
          </>}
          {['return', 'hold', 'resume'].includes(action) && <Field label="Sample queue positioning"><select value={position} onChange={event => { setPosition(event.target.value); invalidate(); }}><option value="original">Preserve original FIFO position</option><option value="tail">Return at end of eligible queue (scenario only)</option></select></Field>}
          <label><input type="checkbox" checked={fail} onChange={event => { setFail(event.target.checked); invalidate(); }} /> Simulate failure</label>
          <Field label="Reason" required>
            <textarea
              rows={3}
              value={reason}
              onChange={(event) => {
                setReason(event.target.value);
                invalidate();
              }}
            />
          </Field>
          <div className={styles.detailRow}>
            <span>Selected for review</span>
            <strong>{affected.length}</strong>
          </div>
          <div className={styles.detailRow}>
            <span>Skipped or no longer available</span>
            <strong>{skipped.length + missing}</strong>
          </div>
          <div className={styles.detailRow}>
            <span>Blocked / unknown</span>
            <strong>{blocked} / {affected.length - blocked}</strong>
          </div>
          <p className={styles.meta}>Waiting estimate: Unknown · Service duration: Unknown · Total visit duration: Unknown.</p>
          <p className={styles.meta}>
            Eligibility, capacity and permission must be validated by the backend.
            Confirmed staff changes require customer consent. Transfers must preserve
            the original token and history.
          </p>
        </div>
        <div>
          <h3>Affected tickets</h3>
          <TableWrap>
            <thead>
              <tr>
                <th>Token</th>
                <th>Service</th>
                <th>Review</th>
              </tr>
            </thead>
            <tbody>
              {impacts.map(({ ticket, result }) => (
                <tr key={ticket.id}>
                  <td>{ticketToken(ticket)}</td>
                  <td>{ticketService(ticket)}</td>
                  <td>{result}</td>
                </tr>
              ))}
              {skipped.map((ticket) => (
                <tr key={ticket.id}>
                  <td>{ticketToken(ticket)}</td>
                  <td>{ticketService(ticket)}</td>
                  <td>Skipped</td>
                </tr>
              ))}
            </tbody>
          </TableWrap>
          {!affected.length && <p className={styles.meta}>No currently eligible records to preview.</p>}
          {action === 'transfer' && <Notice tone="warning">Ongoing service is excluded. An authorized handover is required instead.</Notice>}
        </div>
      </div>
      {reviewed && <div className={styles.detailGrid}>
        {simulations.map(row => <div key={row.original.id} className={styles.detailRow}><span>{ticketToken(row.original)} · {row.state}</span><strong>{row.reason} · {row.original.status} → {row.proposed.status}</strong></div>)}
        {combinedConflict && <Notice tone="warning">Combined destination occupancy conflict.</Notice>}
        <Button size="sm" disabled={!ready || combinedConflict || simulation !== null} onClick={() => { setSimulation(simulations); setSampleHistory(simulations.filter(row => row.state === 'Sample eligible').map(row => row.proposed)); }}>Apply to isolated sample only</Button>
      </div>}
      {simulation && sampleHistory.map(ticket => <div key={ticket.id} className={styles.detailRow}>
        <div><strong>{ticketToken(ticket)} · {ticket.status} (isolated sample)</strong><p className={styles.meta}>{ticket.sampleQueuePosition || ''} {positionLabel(ticket)} {ticket.sampleCallEvent ? `Call event ${ticket.sampleCallEvent}` : ''}</p></div>
        <div className={styles.actions}>
          {(ticket.status === 'HOLD' ? ['resume', 'cancel'] : ticket.status === 'CALLED' ? ['recall', 'return', 'cancel'] : []).map(nextAction => <Button key={nextAction} size="sm" variant="outline" onClick={() => {
            const result = simulateException(ticket, nextAction, { reason, position, fail });
            if (result.state === 'Sample eligible') setSampleHistory(old => old.map(item => item.id === ticket.id ? result.proposed : item));
          }}>{PREVIEW_LABELS[nextAction]}</Button>)}
        </div>
      </div>)}
      {simulation && <Notice tone="info">Sample outcome: {simulation.filter(row => row.state === 'Sample eligible').length} proposed transition(s), {simulation.filter(row => row.state !== 'Sample eligible').length} unchanged. Real tickets and counters remain untouched.</Notice>}
      {reviewed && <Notice tone="info">Review prepared locally for {PREVIEW_LABELS[action]}. {blocked} blocked, {affected.length - blocked} require backend validation. No token, assignment or queue state changed.</Notice>}
      <div className={styles.actions}>
        <Button className="preview-close" variant="outline" onClick={onClose}>Close preview</Button>
        <Button
          disabled={!reason.trim() || !affected.length || (needsCounter && !destinationAvailable)}
          onClick={() => setReviewed(true)}
        >
          Review impact
        </Button>
      </div>
    </Modal>
  );
}
