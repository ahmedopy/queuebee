'use client';

import { useState } from 'react';
import { Button, Field, Modal, Notice, TableWrap } from '@/components/ui';
import { PREVIEW_LABELS, ticketService, ticketToken, exceptionDestination } from '@/lib/queue-presentation.mjs';
import styles from './queue-operations.module.css';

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
  const needsCounter = ['transfer', 'specific-call', 'handover'].includes(action);
  const sourceIds = new Set(affected.map((ticket) => String(ticket.counter)));
  const options = counters.filter((counter) => !sourceIds.has(String(counter.id)));
  const target = options.find(counter => String(counter.id) === destination);
  const occupied = activeTickets.some(ticket => String(ticket.counter) === destination && ['CALLED', 'SERVING'].includes(ticket.status));
  const impacts = affected.map(ticket => ({ ticket, result: needsCounter ? exceptionDestination(ticket, target, readiness?.[destination], occupied) : 'Unknown · server validation required' }));
  const blocked = impacts.filter(row => row.result.startsWith('Blocked')).length;
  const destinationAvailable = Boolean(target) && blocked < affected.length;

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
                  setReviewed(false);
                }}
              >
                <option value="">Select a counter</option>
                {options.map((counter) => (
                  <option key={counter.id} value={counter.id} disabled={counter.is_active !== true || counter.is_open !== true}>{counter.label || `Counter ${counter.number}`} {counter.is_active !== true || counter.is_open !== true ? '· unavailable' : ''}</option>
                ))}
              </select>
            </Field>
          )}
          <Field label="Reason" required>
            <textarea
              rows={3}
              value={reason}
              onChange={(event) => {
                setReason(event.target.value);
                setReviewed(false);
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
