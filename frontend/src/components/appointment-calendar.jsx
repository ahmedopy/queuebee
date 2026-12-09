'use client';

import { useState } from 'react';
import { usePreviewState } from '@/hooks/use-preview-state';
import { ChevronLeft, ChevronRight } from 'lucide-react';
import { Button, Field, Modal, Panel, StatusPill } from '@/components/ui';
import { BulkActions, SelectAll, useBulkSelection, SelectionCheckbox } from './bulk-selection';
import {
  APPOINTMENT_SERVICES, SAMPLE_APPOINTMENTS, SAMPLE_DATE, SAMPLE_OPERATORS,
  SLOT_TIMES, updateSampleReservation, appointmentResourceSnapshot, DEFAULT_APPOINTMENT_POLICY, appointmentPolicyErrors, policySlots, policySelection, policySlotAvailable, appointmentSelection, calendarDays, eligibleAppointments, operatorFor, serviceFor, shiftCalendar, sampleSlotAvailable,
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
        <strong>{(record.summary?.name || serviceFor(record.service)?.name || 'Unknown sample service')}</strong>
        <small>{(operatorFor(record.staff)?.name || Object.values(record.staffByService || {}).map(id => operatorFor(id)?.name).filter(Boolean).join(' · ') || 'Unknown')} · {record.status}</small>
        {showDate && <small>{dateLabel(record.date)} · {record.time} · {record.id}</small>}
      </button>
    </div>
  );
}

export default function AppointmentCalendar({ branch, canEdit }) {
  const [policy, setPolicy] = usePreviewState('appointment-policy', DEFAULT_APPOINTMENT_POLICY);
  const [reservations, setReservations] = usePreviewState('synthetic-appointment-reservations', SAMPLE_APPOINTMENTS);
  const [sampleBranch, setSampleBranch] = useState('Dhanmondi');
  const [consent, setConsent] = useState(false);
  const [cutoff, setCutoff] = useState(24);
  const branchRecords = reservations.filter(item => !item.branch || item.branch === sampleBranch); 
  const [policyDraft, setPolicyDraft] = useState(null);
  const config = policyDraft || policy;
  const errors = appointmentPolicyErrors(config);
  const changePolicy = (key, value) => setPolicyDraft(old => ({ ...(old || policy), [key]: value }));
  const slots = [...new Set([...policySlots(policy), ...branchRecords.map(item => item.time)])].sort();
  function slotAvailable(date, time, staff, service, excludeId) {
    const record = branchRecords.find(item => item.id === excludeId);
    const selection = record?.summary || policySelection(appointmentSelection(service === 'combo' ? [] : [service], service === 'combo'), policy);
    return policySlotAvailable({ date, time, branch: sampleBranch, stages: selection.stages, staffByService: record?.staffByService || Object.fromEntries(selection.stages.map(stage => [stage.id, staff])), excludeId }, policy, reservations);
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
  const records = branchRecords.filter(item => days.includes(item.date)
    && (!service || item.service === service || item.summary?.stages.some(stage => stage.id === service))
    && (!staff || item.staff === staff || Object.values(item.staffByService || {}).includes(staff))
    && (!resource || operatorFor(item.staff)?.resource === resource || Object.values(item.resourcesByService || {}).includes(resource)));
  const selection = useBulkSelection(canEdit ? eligibleAppointments(records) : [],
    JSON.stringify([branch.id, sampleBranch, date, view, service, staff, resource, canEdit]));

  function openDetail(record) {
    setAction('');
    setDetail(record);
    setReason('');
    setConsent(false);
    setCutoff(24);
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
          <select aria-label="Synthetic branch scenario" className="filter-select" value={sampleBranch} onChange={event => { setSampleBranch(event.target.value); closeDialog(); }}><option>Dhanmondi</option><option>Gulshan</option></select>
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
          {SAMPLE_OPERATORS.map(operator => {
            const shift = config.staffHours?.[operator.id] || { from: config.opens, to: config.closes, resource: operator.resource };
            const update = (key, value) => changePolicy('staffHours', { ...config.staffHours, [operator.id]: { ...shift, [key]: value } });
            return <div key={operator.id} className={styles.filters}>
              <Field label={`${operator.name} starts`}><input type="time" disabled={!canEdit} value={shift.from} onChange={event => update('from', event.target.value)} /></Field>
              <Field label={`${operator.name} ends`}><input type="time" disabled={!canEdit} value={shift.to} onChange={event => update('to', event.target.value)} /></Field>
              <Field label={`${operator.name} resource`}><select disabled={!canEdit} value={shift.resource} onChange={event => update('resource', event.target.value)}>{SAMPLE_OPERATORS.map(item => <option key={item.resource}>{item.resource}</option>)}</select></Field>
            </div>;
          })}
          {SAMPLE_OPERATORS.map(operator => <label key={operator.resource}><input type="checkbox" disabled={!canEdit} checked={config.resources?.[operator.resource] !== false} onChange={event => changePolicy('resources', { ...config.resources, [operator.resource]: event.target.checked })} /> {operator.resource} available (sample)</label>)}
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
              <span>{dateLabel(record.date)} · {record.time} · {(record.summary?.name || serviceFor(record.service)?.name || 'Unknown sample service')}</span>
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
            <div className={styles.detailRow}><span>Service</span><strong>{(detail.summary?.name || serviceFor(detail.service)?.name || 'Unknown')}</strong></div>
            <div className={styles.detailRow}><span>Staff / resource</span><strong>{(operatorFor(detail.staff)?.name || Object.values(detail.staffByService || {}).map(id => operatorFor(id)?.name).filter(Boolean).join(' · '))} · {(operatorFor(detail.staff)?.resource || Object.values(detail.resourcesByService || {}).join(' · '))}</strong></div>
            <div className={styles.detailRow}><span>Status</span><strong>{detail.status}</strong></div>
          </>}
          {!action && canEdit && detail?.status === 'Reserved' && <div className={styles.actions}>
            {['Reschedule', 'Cancel appointment', 'Mark no-show'].map((label) => <Button key={label} size="sm" variant="outline" onClick={() => setAction(label)}>{label} · Preview</Button>)}
          </div>}
          {action && <>
            <p>{detail ? 'One sample appointment' : `${selection.selected.length} eligible sample appointments`} affected. Real actions require server validation, scheduling policy and customer consent where applicable.</p>
            {action === 'Reschedule' && detail && <div className={styles.form}>
              <label>Proposed date <input type="date" value={replacementDate} min={SAMPLE_DATE} onChange={(event) => { setReplacementDate(event.target.value); setReplacementTime(''); setConsent(false); }} /></label>
              <label>Proposed time <select value={replacementTime} onChange={(event) => { setReplacementTime(event.target.value); setConsent(false); }}>
                <option value="">Choose sample slot</option>
                {policySlots(policy).filter((time) => slotAvailable(replacementDate, time, detail.staff, detail.service, detail.id)).map((time) => <option key={time}>{time}</option>)}
              </select></label>
              <label><input type="checkbox" checked={consent} onChange={event => setConsent(event.target.checked)} /> Customer approves replacement slot (sample)</label>
            </div>}
            <label className={styles.form}>Reason <input value={reason} onChange={(event) => setReason(event.target.value)} placeholder="Sample reason" /></label>
            <Field label={action === 'Mark no-show' ? 'Minutes late (sample)' : 'Hours before original slot (sample)'}><input type="number" min="0" value={cutoff} onChange={event => setCutoff(Number(event.target.value))} /></Field>
            <Button variant="outline" disabled={!reason.trim() || !canEdit || (action === 'Reschedule' && (!replacementTime || !consent || cutoff < Number((detail?.policy || policy).rescheduleCutoff))) || (action === 'Mark no-show' && cutoff < Number((detail?.policy || policy).noShow))} onClick={() => {
              const ids = detail ? [detail.id] : selection.selected;
              let changed = 0;
              setReservations(old => old.reduce((next, record) => {
                if (!ids.includes(record.id)) return next;
                if (action === 'Reschedule') {
                  const stages = detail.summary?.stages || policySelection(appointmentSelection(detail.service === 'combo' ? [] : [detail.service], detail.service === 'combo'), policy).stages;
                  const staffByService = detail.staffByService || Object.fromEntries(stages.map(stage => [stage.id, detail.staff]));
                  const valid = policySlotAvailable({ date: replacementDate, time: replacementTime, branch: sampleBranch, stages, staffByService, excludeId: detail.id }, policy, next);
                  const result = updateSampleReservation(next, detail, 'reschedule', { consent, valid, replacement: { date: replacementDate, time: replacementTime, staffByService, resourcesByService: appointmentResourceSnapshot(stages, staffByService, policy) } });
                  if (result !== next) changed += 1;
                  return result;
                }
                const valid = action === 'Mark no-show' ? cutoff >= Number((record.policy || policy).noShow) : cutoff >= Number((record.policy || policy).cancelCutoff);
                const result = updateSampleReservation(next, detail || record, action === 'Mark no-show' ? 'no-show' : 'cancel', { valid });
                if (result !== next) changed += 1;
                return result;
              }, old));
              setNotice(`${action}: ${changed} sample reservation(s) changed, ${ids.length - changed} unchanged. No live appointment changed.`); if (changed) closeDialog();
            }}>Apply to sample</Button>
          </>}
        </div>
      </Modal>
    </div>
  );
}
