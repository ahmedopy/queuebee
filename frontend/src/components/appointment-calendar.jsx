'use client';

import { useState } from 'react';
import { usePreviewState } from '@/hooks/use-preview-state';
import { ChevronLeft, ChevronRight } from 'lucide-react';
import { Button, Field, Modal, Panel, StatusPill } from '@/components/ui';
import { BulkActions, SelectAll, useBulkSelection, SelectionCheckbox } from './bulk-selection';
import {
  APPOINTMENT_SERVICES, SAMPLE_APPOINTMENTS, SAMPLE_DATE, SAMPLE_OPERATORS,
  SLOT_TIMES, DEFAULT_APPOINTMENT_POLICY, appointmentPolicyErrors, policySlots, policySelection, policySlotAvailable, appointmentSelection, calendarDays, eligibleAppointments, operatorFor, serviceFor, shiftCalendar, sampleSlotAvailable,
} from '@/lib/appointment-preview.mjs';
import styles from './appointment-preview.module.css';

const dateLabel = (date) => new Intl.DateTimeFormat('en-GB', {
  weekday: 'short', day: 'numeric', month: 'short', timeZone: 'UTC',
}).format(new Date(`${date}T12:00:00Z`));

function AppointmentButton({ record, onOpen, selection, canEdit, showDate = false }) {
  return (
    <div className={styles.eventRow}>
      {canEdit && (
        <SelectionCheckbox
          label={`Select ${record.id}`}
          checked={selection.has(record.id)}
          disabled={record.status !== 'Reserved'}
          onChange={(checked) => selection.toggle(record.id, checked)}
        />
      )}
      <button type="button" className={styles.event} onClick={() => onOpen(record)}>
        <strong>{serviceFor(record.service).name}</strong>
        <small>{operatorFor(record.staff).name} · {record.status}</small>
        {showDate && <small>{dateLabel(record.date)} · {record.time} · {record.id}</small>}
      </button>
    </div>
  );
}

export default function AppointmentCalendar({ branch, canEdit }) {
  const [policy, setPolicy] = usePreviewState('appointment-policy', DEFAULT_APPOINTMENT_POLICY);
  const [policyDraft, setPolicyDraft] = useState(null);
  const config = policyDraft || policy;
  const errors = appointmentPolicyErrors(config);
  const changePolicy = (key, value) => setPolicyDraft(old => ({ ...(old || policy), [key]: value }));
  const slots = [...new Set([...policySlots(policy), ...SAMPLE_APPOINTMENTS.map(item => item.time)])].sort();
  function slotAvailable(date, time, staff, service, excludeId) {
    const selection = policySelection(appointmentSelection(service === 'combo' ? [] : [service], service === 'combo'), policy);
    return policySlotAvailable({ date, time, stages: selection.stages, staffByService: Object.fromEntries(selection.stages.map(stage => [stage.id, staff])), excludeId }, policy);
  }
  const [date, setDate] = useState(SAMPLE_DATE);
  const [view, setView] = useState('Week');
  const [service, setService] = useState('');
  const [staff, setStaff] = useState('');
  const [resource, setResource] = useState('');
  const [detail, setDetail] = useState(null);
  const [action, setAction] = useState('');
  const [notice, setNotice] = useState('');
  const [reason, setReason] = useState('');
  const [replacementDate, setReplacementDate] = useState(SAMPLE_DATE);
  const [replacementTime, setReplacementTime] = useState('');
  const days = calendarDays(date, view);
  const records = SAMPLE_APPOINTMENTS.filter((item) => days.includes(item.date)
    && (!service || item.service === service)
    && (!staff || item.staff === staff)
    && (!resource || operatorFor(item.staff).resource === resource));
  const selection = useBulkSelection(canEdit ? eligibleAppointments(records) : [],
    JSON.stringify([branch.id, date, view, service, staff, resource, canEdit]));

  function openDetail(record) {
    setAction('');
    setDetail(record);
    setReason('');
    setReplacementDate(record.date);
    setReplacementTime('');
  }

  function availableForFilters(day, time) {
    return SAMPLE_OPERATORS.some((operator) => (!staff || staff === operator.id)
      && (!resource || resource === operator.resource)
      && slotAvailable(day, time, operator.id, service || 'haircut'));
  }

  function closeDialog() {
    setDetail(null);
    setAction('');
  }

  return (
    <div className={styles.root}>
      <div className={styles.banner}><strong>Design preview</strong> Illustrative schedule · no live changes</div>
      <Panel title="Appointment calendar">
        <div className={styles.toolbar}>
          <h2>{dateLabel(days[0])}{days.length > 1 && ` – ${dateLabel(days.at(-1))}`}</h2>
          <div className={styles.actions}>
            <Button size="sm" variant="outline" onClick={() => setDate(SAMPLE_DATE)}>Today (sample)</Button>
            <Button size="sm" variant="outline" icon={ChevronLeft} aria-label="Previous period" onClick={() => setDate(shiftCalendar(date, view, -1))} />
            <Button size="sm" variant="outline" icon={ChevronRight} aria-label="Next period" onClick={() => setDate(shiftCalendar(date, view, 1))} />
            {['Day', 'Week', 'Month'].map((mode) => (
              <Button key={mode} size="sm" variant={view === mode ? 'primary' : 'outline'} aria-pressed={view === mode} onClick={() => setView(mode)}>{mode}</Button>
            ))}
          </div>
        </div>
        <div className={styles.filters}>
          <select aria-label="Filter services" className="filter-select" value={service} onChange={(event) => setService(event.target.value)}>
            <option value="">All services</option>
            {APPOINTMENT_SERVICES.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
          </select>
          <select aria-label="Filter staff" className="filter-select" value={staff} onChange={(event) => setStaff(event.target.value)}>
            <option value="">All staff</option>
            {SAMPLE_OPERATORS.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
          </select>
          <select aria-label="Filter resources" className="filter-select" value={resource} onChange={(event) => setResource(event.target.value)}>
            <option value="">All resources</option>
            {SAMPLE_OPERATORS.map((item) => <option key={item.id} value={item.resource}>{item.resource}</option>)}
          </select>
          <Button size="sm" variant="outline" onClick={() => { setService(''); setStaff(''); setResource(''); }}>Clear filters</Button>
        </div>
        {canEdit && (
          <div className={styles.selection}>
            <SelectAll selection={selection} label="Select all eligible appointments" />
            <BulkActions selection={selection} actions={[
              { label: 'Cancel selected · Preview', onSelect: () => { setDetail(null); setReason(''); setAction('Cancel selected'); } },
            ]} />
          </div>
        )}
        {view === 'Month' ? (
          <div className={styles.month}>
            {days.map((day) => (
              <button key={day} type="button" className={styles.monthDay} onClick={() => { setDate(day); setView('Day'); }}>
                <strong>{dateLabel(day)}</strong>
                <small>{records.filter((item) => item.date === day).length} sample bookings</small>
              </button>
            ))}
          </div>
        ) : (
          <div className={styles.calendarRegion} role="region" aria-label="Appointment calendar" tabIndex={0}>
            <table className={styles.calendar}>
              <thead><tr><th scope="col">Time</th>{days.map((day) => <th key={day} scope="col">{dateLabel(day)}</th>)}</tr></thead>
              <tbody>
                {slots.map((time) => (
                  <tr key={time}>
                    <th scope="row">{time}</th>
                    {days.map((day) => {
                      const events = records.filter((item) => item.date === day && item.time === time);
                      return <td key={day}>{events.length ? events.map((record) => <AppointmentButton key={record.id} record={record} onOpen={openDetail} selection={selection} canEdit={canEdit} />) : <span className={styles.available}>{availableForFilters(day, time) ? 'Sample opening' : '—'}</span>}</td>;
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <div className={styles.agenda}>
          {records.length ? records.map((record) => <AppointmentButton key={record.id} record={record} onOpen={openDetail} selection={selection} canEdit={canEdit} showDate />) : <p>No matching sample appointments.</p>}
        </div>
        <div className={styles.notice}>Reserved capacity is protected. Walk-ins use compatible available slots; no priority queue. Sample openings refer to matching resources (Haircut when no service is selected). They do not establish live availability.</div>
      </Panel>
      <Panel title="Appointment configuration · Preview only">
        <details>
          <summary>Slot, staff, resource & check-in policies</summary>
          <div className={styles.filters}>
            <Field label="Slot length"><select value={config.durationMode} disabled={!canEdit} onChange={event => changePolicy('durationMode', event.target.value)}><option value="service">Service-derived duration</option><option value="fixed">30 minute blocks</option></select></Field>
            {[["capacity", "Maximum reservations per slot"], ["minAdvance", "Minimum advance (hours)"], ["maxAdvance", "Maximum advance (days)"], ["cancelCutoff", "Cancellation cutoff (hours)"], ["rescheduleCutoff", "Reschedule cutoff (hours)"], ["early", "Early arrival (min)"], ["late", "Late arrival (min)"], ["noShow", "No-show threshold (min)"], ["walkIn", "Walk-in capacity (%)"]].map(([key, label]) => (
              <Field key={key} label={label}><input disabled={!canEdit} type="number" min="0" value={config[key]} onChange={event => changePolicy(key, event.target.value)} /></Field>
            ))}
            {[["opens", "Opens"], ["breakFrom", "Break begins"], ["breakTo", "Break ends"], ["closes", "Closes"]].map(([key, label]) => (
              <Field key={key} label={label}><input type="time" disabled={!canEdit} value={config[key]} onChange={event => changePolicy(key, event.target.value)} /></Field>
            ))}
            <label><input type="checkbox" checked={config.reasonRequired} disabled={!canEdit} onChange={event => changePolicy('reasonRequired', event.target.checked)} /> Require cancellation / reschedule reason</label>
          </div>
          {SAMPLE_OPERATORS.map(operator => <label key={operator.id} className={styles.eventRow}>
            <input type="checkbox" disabled={!canEdit} checked={config.operators[operator.id]} onChange={event => changePolicy('operators', { ...config.operators, [operator.id]: event.target.checked })} /> {operator.name} · {operator.resource}
          </label>)}
          {errors.map(error => <p key={error} role="alert">{error}</p>)}
          {canEdit && <div className="form-actions">
            <Button size="sm" variant="outline" onClick={() => setPolicyDraft({ ...DEFAULT_APPOINTMENT_POLICY })}>Reset draft</Button>
            <Button size="sm" disabled={errors.length > 0} onClick={() => { setPolicy(config); setPolicyDraft(null); }}>Apply to sample scheduling</Button>
          </div>}
          <p className={styles.notice}>Preview only · shared synthetic policy drives sample slot availability and check-in. No live reservation, schedule or policy changed.</p>
        </details>
      </Panel>
      {view === 'Month' && <Panel title="Appointments in this view" className={styles.monthList}>
        {records.length ? records.map((record) => (
          <div className={styles.detailRow} key={record.id}>
            <div className={styles.actions}>
              {canEdit && <SelectionCheckbox label={`Select ${record.id}`} checked={selection.has(record.id)} disabled={record.status !== 'Reserved'} onChange={(checked) => selection.toggle(record.id, checked)} />}
              <Button size="sm" variant="outline" onClick={() => openDetail(record)}>{record.id}</Button>
              <span>{dateLabel(record.date)} · {record.time} · {serviceFor(record.service).name}</span>
            </div>
            <StatusPill status={record.status === 'Completed' ? 'COMPLETED' : 'WAITING'}>{record.status}</StatusPill>
          </div>
        )) : <p>No matching sample appointments.</p>}
      </Panel>}
      {notice && <div className={styles.notice} role="status">{notice}</div>}
      <Modal open={Boolean(detail || action)} onClose={closeDialog} title={action || `Appointment ${detail?.id || ''}`} description="Design preview — no real appointment changes">
        <div className={styles.detail}>
          {detail && <>
            <div className={styles.detailRow}><span>Branch</span><strong>{branch.name}</strong></div>
            <div className={styles.detailRow}><span>Time</span><strong>{dateLabel(detail.date)} · {detail.time}</strong></div>
            <div className={styles.detailRow}><span>Service</span><strong>{serviceFor(detail.service).name}</strong></div>
            <div className={styles.detailRow}><span>Staff / resource</span><strong>{operatorFor(detail.staff).name} · {operatorFor(detail.staff).resource}</strong></div>
            <div className={styles.detailRow}><span>Status</span><strong>{detail.status}</strong></div>
          </>}
          {!action && canEdit && detail?.status === 'Reserved' && <div className={styles.actions}>
            {['Reschedule', 'Cancel appointment', 'Mark no-show'].map((label) => <Button key={label} size="sm" variant="outline" onClick={() => setAction(label)}>{label} · Preview</Button>)}
          </div>}
          {action && <>
            <p>{detail ? 'One sample appointment' : `${selection.selected.length} eligible sample appointments`} affected. Real actions require server validation, scheduling policy and customer consent where applicable.</p>
            {action === 'Reschedule' && detail && <div className={styles.form}>
              <label>Proposed date <input type="date" value={replacementDate} min={SAMPLE_DATE} onChange={(event) => { setReplacementDate(event.target.value); setReplacementTime(''); }} /></label>
              <label>Proposed time <select value={replacementTime} onChange={(event) => setReplacementTime(event.target.value)}>
                <option value="">Choose sample slot</option>
                {policySlots(policy).filter((time) => slotAvailable(replacementDate, time, detail.staff, detail.service, detail.id)).map((time) => <option key={time}>{time}</option>)}
              </select></label>
              <p>Customer approval is required before a confirmed time changes.</p>
            </div>}
            <label className={styles.form}>Reason <input value={reason} onChange={(event) => setReason(event.target.value)} placeholder="Sample reason" /></label>
            <Button variant="outline" disabled={!reason.trim() || (action === 'Reschedule' && !replacementTime)} onClick={() => { setNotice(`${action}: impact reviewed. No appointment changed.`); closeDialog(); }}>Finish preview</Button>
          </>}
        </div>
      </Modal>
    </div>
  );
}
