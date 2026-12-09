'use client';

import { ErrorAlert } from '@/components/error-toast';
import { useState } from 'react';
import { usePreviewState } from '@/hooks/use-preview-state';
import { Button, Field, Modal, Notice, Panel, StatusPill, TableWrap, Toggle } from '@/components/ui';
import { useWorkspace } from '@/components/auth-context';
import { BulkActions, SelectAll, SelectionCheckbox, useBulkSelection } from './bulk-selection';
import { applyHours, exampleHours, validateHours, BRANCH_TRANSITIONS, SAMPLE_BUSINESS_DEFAULTS, inheritedSampleHours, effectiveSampleSetting, branchPreviewDefaults } from '@/lib/branch-policy.mjs';
import styles from './branch-policy.module.css';
const DEFAULTS = {
  timezone: 'Asia/Dhaka',
  visibility: 'public',
  capacity: '30',
  timeout: '5',
  closing: 'finish',
  remote: false,
  distance: '2',
  arrival: '15',
  remoteLimit: '10'
};
const DEFAULT_DAY = {
  open: true,
  from: '09:00',
  to: '20:00',
  last: '19:30'
};
function Row({
  label,
  value
}) {
  return <div className={styles.row}>
    <span>
      {label}
    </span>
    <strong>
      {value}
    </strong>
  </div>;
}
function PreviewLabel() {
  return <span className={styles.inlineNote}><span className={styles.preview}>Design preview</span> Example defaults · no live changes.</span>;
}
export default function BranchPolicy({
  branch,
  onEdit,
  tickets
}) {
  const {
    business,
    can,
    canAccessBranch
  } = useWorkspace();
  const canEdit = can('branches', 'edit') && canAccessBranch(branch.id);
  const [mode, setMode] = useState('identity');
  const [lifecycle, setLifecycle] = useState('DRAFT');
  const [nextLifecycle, setNextLifecycle] = useState('');
  const [lifecycleReason, setLifecycleReason] = useState('');
  const [transferChoice, setTransferChoice] = useState('');
  const [alternativeChoice, setAlternativeChoice] = useState('');
  const [closureReview, setClosureReview] = useState(false);
  const impactCount = status => Array.isArray(tickets) ? new Set(tickets.filter(ticket => ticket.status === status).map(ticket => String(ticket.id))).size : 'Unknown';
  const [sharedDefaults] = usePreviewState(`business-defaults:${business?.id}`, SAMPLE_BUSINESS_DEFAULTS);
  const [branchDrafts, setBranchDrafts] = usePreviewState(`branch-defaults:${business?.id}`, {});
  const stored = branchDrafts[String(branch.id)] || {};
  const [, setAudit] = usePreviewState(`settings-audit:${business?.id}`, []);
  function updateStored(key, value) {
    setBranchDrafts(old => {
      const record = old[String(branch.id)] || {};
      const fallback = { hours: exampleHours(), policy: DEFAULTS, overrides: {}, scheduleOverride: false, holidays: [] };
      return { ...old, [String(branch.id)]: { ...record, [key]: typeof value === 'function' ? value(record[key] ?? fallback[key]) : value } };
    });
  }
  const hoursDraft = stored.hours || exampleHours();
  const policyDraft = stored.policy || DEFAULTS;
  const overrides = stored.overrides || {};
  const scheduleOverride = stored.scheduleOverride === true;
  const setHours = value => updateStored('hours', value);
  const setPolicy = value => updateStored('policy', value);
  const setOverrides = value => updateStored('overrides', value);
  const setScheduleOverride = value => updateStored('scheduleOverride', value);
  const inherited = branchPreviewDefaults(sharedDefaults);
  const policy = Object.fromEntries(Object.keys(DEFAULTS).map(key => [key, effectiveSampleSetting(inherited[key], policyDraft[key], overrides[key])]));
  const hours = scheduleOverride ? hoursDraft : inheritedSampleHours(sharedDefaults);
  const holidays = stored.holidays || [];
  const setHolidays = value => updateStored('holidays', value);
  const [holiday, setHoliday] = useState({
    date: '',
    name: ''
  });
  const [batch, setBatch] = useState(DEFAULT_DAY);
  const [dialog, setDialog] = useState('');
  const [reason, setReason] = useState('');
  const [until, setUntil] = useState('');
  const days = useBulkSelection(canEdit ? hours.map(row => row.day) : [], String(branch.id));
  const holidaySelection = useBulkSelection(canEdit ? holidays.map(item => item.date) : [], `holidays:${branch.id}`);
  const invalidDays = validateHours(hours);
  const invalidPolicy = [policy.capacity, policy.timeout, ...(policy.remote ? [policy.distance, policy.arrival, policy.remoteLimit] : [])].some(value => !Number.isFinite(Number(value)) || Number(value) <= 0 || !String(value).trim());
  function auditChange(group, before, after, beforeSource, afterSource) {
    if (JSON.stringify(before) === JSON.stringify(after) && beforeSource === afterSource) return;
    setAudit(old => [{ id: (old[0]?.id || 0) + 1, section: 'Branch override', scope: 'Local branch preview', changes: [{ branchId: String(branch.id), group, before: { value: before, source: beforeSource }, after: { value: after, source: afterSource } }] }, ...old]);
  }
  const set = (key, value) => {
    if (!canEdit) return;
    auditChange(key, policy[key], value, overrides[key] ? 'Override' : 'Inherited', 'Override');
    setPolicy(old => ({ ...old, [key]: value }));
    setOverrides(old => ({ ...old, [key]: true }));
  };
  function resetField(key) {
    auditChange(key, policy[key], inherited[key], overrides[key] ? 'Override' : 'Inherited', 'Inherited');
    setPolicy(old => ({ ...old, [key]: DEFAULTS[key] }));
    setOverrides(old => ({ ...old, [key]: false }));
  }
  function updateSchedule(nextHours) {
    auditChange('hours', hours, nextHours, scheduleOverride ? 'Override' : 'Inherited', 'Override');
    setScheduleOverride(true);
    setHours(nextHours);
  }
  const updateDay = (day, key, value) => updateSchedule(hours.map(row => row.day === day ? { ...row, [key]: value } : row));
  function resetSchedule() {
    auditChange('hours', hours, inheritedSampleHours(sharedDefaults), scheduleOverride ? 'Override' : 'Inherited', 'Inherited');
    setHours(exampleHours());
    setScheduleOverride(false);
  }
  function reset() {
    resetSchedule();
    Object.keys(overrides).filter(key => overrides[key]).forEach(key => auditChange(key, policy[key], inherited[key], 'Override', 'Inherited'));
    setPolicy(DEFAULTS);
    setOverrides({});
    setScheduleOverride(false);
    setHolidays([]);
    days.clear();
    holidaySelection.clear();
  }
  function openImpact(action) {
    setReason('');
    setUntil('');
    setTransferChoice('');
    setAlternativeChoice('');
    setClosureReview(false);
    setDialog(action);
  }
  if (!can('branches', 'view') || !canAccessBranch(branch.id)) return null;
  return <>
    <div className={styles.toolbar}>
      <div className="button-row" aria-label="Branch settings sections">
        <Button
          type="button"
          size="sm"
          variant={mode === 'identity' ? 'primary' : 'outline'}
          aria-pressed={mode === 'identity'}
          onClick={() => setMode('identity')}
        >Identity &amp; defaults</Button>
        <Button
          type="button"
          size="sm"
          variant={mode === 'hours' ? 'primary' : 'outline'}
          aria-pressed={mode === 'hours'}
          onClick={() => setMode('hours')}
        >Hours &amp; admission</Button>
      </div>
      <div className={styles.actions}>
        <PreviewLabel />
        {canEdit && <Button
          type="button"
          size="sm"
          variant="outline"
          onClick={reset}
        >Reset preview defaults</Button>}
      </div>
    </div>
    {mode === 'identity' ? <div className={styles.grid}>
      <div>
        <Panel
          title="Identity & defaults"
          action={canEdit && <Button size="sm" onClick={onEdit}>Edit branch</Button>}
        >
          <Row label="Branch name" value={branch.name} />
          <Row label="Slug" value={branch.slug} />
          <Row label="Address" value={branch.address || 'No address set'} />
          <Row label="Activation" value={<StatusPill status={branch.is_active ? 'ACTIVE' : 'INACTIVE'} />} />
          <div className={styles.fields}>
            <Field label="Timezone (preview)">
              <select
                disabled={!canEdit}
                value={policy.timezone}
                onChange={event => set('timezone', event.target.value)}
              >
                <option>Asia/Dhaka</option>
                <option>Asia/Kolkata</option>
                <option>Asia/Singapore</option>
                <option>UTC</option>
              </select>
            </Field>
            <Field label="Directory visibility (preview)">
              <select
                disabled={!canEdit}
                value={policy.visibility}
                onChange={event => set('visibility', event.target.value)}
              >
                <option value="public">Public</option>
                <option value="link">Link only</option>
                <option value="hidden">Hidden</option>
              </select>
            </Field>
          </div>
          <p className={styles.note}>Actual branch identity uses the existing edit form. Timezone and visibility are not saved.</p>
        </Panel>
        <Panel title="Emergency closure">
          <Notice>Stopping new joins, closing for hours, temporary closure and closing a queue day are separate actions.</Notice>
          {canEdit && <div className={styles.actions}>
            <Button size="sm" variant="danger-outline" onClick={() => openImpact('Emergency closure')}>Emergency closure (preview)</Button>
          </div>}
        </Panel>
      </div>
      <Panel title="Operating rules (preview)">
        <Row label="Admission state" value="Not available from backend" />
        <Row label="Schedule" value="Illustrative weekly hours" />
        <Row label="Queue capacity" value={`${policy.capacity || '—'} visits`} />
        <Row label="No-show timeout" value={`${policy.timeout || '—'} minutes`} />
        <p className={styles.note}>Business defaults and branch overrides require backend support. Payment timing remains business-wide.</p>
        <div className={styles.actions}>
          <Button size="sm" variant="outline" onClick={() => setMode('hours')}>View schedule</Button>
          {canEdit && <>
            <Button size="sm" variant="outline" onClick={() => openImpact('Pause new joins')}>Pause new joins</Button>
            <Button size="sm" variant="outline" onClick={() => openImpact('Temporary closure')}>Temporary closure</Button>
          </>}
        </div>
      </Panel>
    </div> : <div className={styles.grid}>
      <div>
        <Panel
          title="Weekly hours"
        >
          <div className={styles.hours}>
            <TableWrap>
              <thead>
                <tr>
                  {canEdit && <th>
                    <SelectionCheckbox
                      label="Select all weekdays"
                      checked={days.all}
                      mixed={days.mixed}
                      onChange={days.selectAll}
                    />
                  </th>}
                  <th>Day</th>
                  <th>From</th>
                  <th>To</th>
                  <th>Last admission</th>
                  <th className="bulk-action-cell" data-column-label="Open">
                    {canEdit && days.selected.length ? (
                      <BulkActions selection={days} actions={[
                        { label: 'Apply hours to selected days', onSelect: () => setDialog('Apply hours') },
                      ]} />
                    ) : 'Open'}
                  </th>
                </tr>
              </thead>
              <tbody>
                {hours.map(row => <tr key={row.day}>
                  {canEdit && <td>
                    <SelectionCheckbox
                      label={`Select ${row.day}`}
                      checked={days.has(row.day)}
                      onChange={value => days.toggle(row.day, value)}
                    />
                  </td>}
                  <td>
                    {row.day}
                  </td>
                  {['from', 'to', 'last'].map(key => <td key={key}>
                    <input
                      type="time"
                      aria-label={`${row.day} ${key === 'last' ? 'last admission' : key}`}
                      disabled={!canEdit || !row.open}
                      value={row[key]}
                      onChange={event => updateDay(row.day, key, event.target.value)}
                    />
                  </td>)}
                  <td>
                    <Toggle
                      checked={row.open}
                      disabled={!canEdit}
                      label={`${row.day} open`}
                      onChange={value => updateDay(row.day, 'open', value)}
                    />
                  </td>
                </tr>)}
              </tbody>
            </TableWrap>
          </div>
          {invalidDays.length > 0 && <ErrorAlert message="Check opening, closing and last admission." className={styles.note}>Check opening, closing and last admission: {invalidDays.join(', ')}. Overnight schedules need backend policy.</ErrorAlert>}
        </Panel>
        <Panel title="Schedule preview">
          <Row label="Next opening" value="Requires authoritative schedule" />
          <Row label="Holiday exceptions" value={`${holidays.length} draft dates`} />
          {canEdit && <Button size="sm" variant="outline" onClick={() => setDialog('Holidays')}>Manage holidays</Button>}
        </Panel>
      </div>
      <Panel title="Capacity & admission">
        <div className={styles.fields}>
          {[['capacity', 'Queue capacity'], ['timeout', 'No-show timeout (min)']].map(([key, label]) => <Field key={key} label={label}>
            <input
              type="number"
              min="1"
              step="1"
              disabled={!canEdit}
              value={policy[key]}
              onChange={event => set(key, event.target.value)}
            />
          </Field>)}
          <Field label="Closing policy">
            <select
              disabled={!canEdit}
              value={policy.closing}
              onChange={event => set('closing', event.target.value)}
            >
              <option value="finish">Finish existing visits</option>
              <option value="review">Review remaining visits</option>
            </select>
          </Field>
          <Field label="Remote joining">
            <select
              disabled={!canEdit}
              value={String(policy.remote)}
              onChange={event => set('remote', event.target.value === 'true')}
            >
              <option value="false">Disabled</option>
              <option value="true">Enabled (preview)</option>
            </select>
          </Field>
          {policy.remote && [['distance', 'Distance limit (km)'], ['arrival', 'Arrival allowance (min)'], ['remoteLimit', 'Remote queue limit']].map(([key, label]) => <Field key={key} label={label}>
            <input
              type="number"
              min="1"
              disabled={!canEdit}
              value={policy[key]}
              onChange={event => set(key, event.target.value)}
            />
          </Field>)}
        </div>
        <Notice>Example settings only. No changes to real queue capacity, no-show worker or admission policy.</Notice>
        {canEdit && <div className={styles.actions}>
          <Button size="sm" variant="outline" onClick={reset}>Reset draft</Button>
          <Button
            size="sm"
            disabled={Boolean(invalidDays.length || invalidPolicy)}
            onClick={() => setDialog('Review changes')}
          >Preview changes</Button>
        </div>}
      </Panel>
    </div>}
    <Panel title="Inherited settings · Preview only">
      <p className={styles.note}>Illustrative business defaults, not saved policy. Payment timing is business-wide and cannot be overridden.</p>
      {Object.entries(inherited).map(([key, value]) => (
        <div className={styles.row} key={key}>
          <span>{({ timezone: 'Timezone', visibility: 'Directory visibility', capacity: 'Queue capacity', timeout: 'No-show timeout', closing: 'Closing policy', remote: 'Remote joining', distance: 'Distance limit', arrival: 'Arrival allowance', remoteLimit: 'Remote queue limit' })[key]}</span>
          <span>{String(policy[key])} · {overrides[key] ? 'Branch override' : 'Inherited from business default'}</span>
          {canEdit && overrides[key] && <Button size="sm" variant="outline" onClick={() => resetField(key)}>Use business default</Button>}
        </div>
      ))}
      <div className={styles.row}>
        <span>Weekly hours</span>
        <span>{scheduleOverride ? 'Branch override' : 'Inherited from business default'}</span>
        {canEdit && <Button size="sm" variant="outline" onClick={resetSchedule}>Use business default</Button>}
      </div>
    </Panel>
    <Panel title="Branch lifecycle · Preview only">
      <p className={styles.note}>Independent of live activation. No state transition or ticket change is persisted.</p>
      <div className={styles.fields}>
        <Field label="Sample current state">
          <select disabled={!canEdit} value={lifecycle} onChange={(event) => { setLifecycle(event.target.value); setNextLifecycle(''); }}>
            {Object.keys(BRANCH_TRANSITIONS).map((state) => <option key={state}>{state}</option>)}
          </select>
        </Field>
        <Field label="Proposed next state">
          <select disabled={!canEdit} value={nextLifecycle} onChange={(event) => setNextLifecycle(event.target.value)}>
            <option value="">Choose transition</option>
            {BRANCH_TRANSITIONS[lifecycle].map((state) => <option key={state}>{state}</option>)}
          </select>
        </Field>
      </div>
      <p className={styles.note}>{({ DRAFT: 'Not ready for launch', READY: 'Configuration reviewed; launch validation required', OPEN: 'Admits eligible visits', CLOSED: 'Normal hours or deliberate closure', PAUSED: 'Stops new joining only; existing tickets remain', EMERGENCY: 'Urgent closure; review affected visits separately', ARCHIVED: 'Terminal; history retained' })[nextLifecycle || lifecycle]}</p>
      {canEdit && nextLifecycle && <>
        <Field label="Transition reason"><textarea value={lifecycleReason} onChange={(event) => setLifecycleReason(event.target.value)} maxLength={500} /></Field>
        <Button size="sm" disabled={!lifecycleReason.trim()} onClick={() => { setLifecycle(nextLifecycle); setNextLifecycle(''); setLifecycleReason(''); }}>Apply to sample state only</Button>
      </>}
    </Panel>
    {canEdit && <Modal open={Boolean(dialog)} title={`${dialog} — preview only`} onClose={() => setDialog('')}>
      {dialog === 'Apply hours' ? <div className="stack-form">
        <p>{days.selected.length} selected days. Only this local draft will change.</p>
        <label className={styles.check}><input
            type="checkbox"
            checked={batch.open}
            onChange={event => setBatch({
            ...batch,
            open: event.target.checked
          })}
          /> Open on selected days</label>
        <div className={styles.fields}>
          {[['from', 'Opening'], ['to', 'Closing'], ['last', 'Last admission']].map(([key, label]) => <Field key={key} label={label}>
            <input
              type="time"
              disabled={!batch.open}
              value={batch[key]}
              onChange={event => setBatch({
              ...batch,
              [key]: event.target.value
            })}
            />
          </Field>)}
        </div>
        <Button
          disabled={!days.selected.length || Boolean(validateHours([{
          ...batch,
          day: 'selected'
        }]).length)}
          onClick={() => {
          updateSchedule(applyHours(hours, days.selected, batch));
          setDialog('');
        }}
        >Apply to draft</Button>
      </div> : dialog === 'Holidays' ? <div className="stack-form">
        <div className={styles.fields}>
          <Field label="Date">
            <input
              type="date"
              value={holiday.date}
              onChange={event => setHoliday({
              ...holiday,
              date: event.target.value
            })}
            />
          </Field>
          <Field label="Holiday name">
            <input
              value={holiday.name}
              maxLength={100}
              onChange={event => setHoliday({
              ...holiday,
              name: event.target.value
            })}
            />
          </Field>
        </div>
        <Button
          size="sm"
          disabled={!holiday.date || !holiday.name.trim() || holidays.some(item => item.date === holiday.date)}
          onClick={() => {
          auditChange('holidays', holidays, [...holidays, holiday], 'Local exceptions', 'Local exceptions');
          setHolidays(old => [...old, holiday]);
          setHoliday({
            date: '',
            name: ''
          });
        }}
        >Add holiday to draft</Button>
        <div className={styles.toolbar}>
          <SelectAll selection={holidaySelection} label="Select all holiday dates" />
          <BulkActions selection={holidaySelection} actions={[
            { label: 'Remove selected from draft', onSelect: () => {
              auditChange('holidays', holidays, holidays.filter(item => !holidaySelection.has(item.date)), 'Local exceptions', 'Local exceptions');
              setHolidays((old) => old.filter((item) => !holidaySelection.has(item.date)));
              holidaySelection.clear();
            } },
          ]} />
        </div>
        {holidays.map(item => <label key={item.date} className={styles.check}><SelectionCheckbox
            label={`Select ${item.name} ${item.date}`}
            checked={holidaySelection.has(item.date)}
            onChange={value => holidaySelection.toggle(item.date, value)}
          />{item.date} · {item.name}</label>)}

      </div> : dialog === 'Review changes' ? <>
        <Row label="Branch" value={branch.name} />
        <Row label="Capacity" value={policy.capacity} />
        <Row label="Open days" value={hours.filter(row => row.open).length} />
        <Row label="Holiday exceptions" value={holidays.length} />
        <Row label="Remote joining" value={policy.remote ? 'Enabled in draft' : 'Disabled in draft'} />
        <p className={styles.note}>No save endpoint is available. Backend must validate timezone, existing visits and policy.</p>
      </> : <div className="stack-form">
        <Row label="Affected branch" value={branch.name} />
        <Field label="Reason" required>
          <textarea value={reason} maxLength={500} onChange={event => setReason(event.target.value)} />
        </Field>
        {dialog === 'Temporary closure' && <Field label="Proposed reopening">
          <input type="datetime-local" value={until} onChange={event => setUntil(event.target.value)} />
        </Field>}
        <Row label="Waiting tickets affected" value={impactCount('WAITING')} />
        <Row label="Called tickets affected" value={impactCount('CALLED')} />
        <Row label="Serving tickets affected" value={`${impactCount('SERVING')} · separate resolution required`} />
        {dialog === 'Emergency closure' && <>
          <p className={styles.note}>Closure scope: {branch.name} only. No verified alternative branch availability is supplied.</p>
          <Field label="Illustrative alternative (not verified)">
            <select value={alternativeChoice} onChange={event => { setAlternativeChoice(event.target.value); setTransferChoice(''); setClosureReview(false); }}>
              <option value="">No verified alternative</option>
              <option value="compatible">Example branch · compatible service and open</option>
              <option value="unavailable">Example branch · unavailable</option>
            </select>
          </Field>
          <Field label="Illustrative customer transfer decision">
            <select value={transferChoice} onChange={(event) => setTransferChoice(event.target.value)}>
              <option value="">Choose sample decision</option>
              <option value="accept" disabled={alternativeChoice !== 'compatible'}>Accept transfer</option>
              <option value="decline">Decline</option>
            </select>
          </Field>
          {transferChoice && <p className={styles.note}>{transferChoice === 'accept' ? 'Backend must verify same service and open destination before moving the ticket.' : 'Original ticket remains; staff must review resolution.'} No ticket changed.</p>}
        </>}
        <Button size="sm" variant="outline" disabled={!reason.trim() || (dialog === 'Temporary closure' && !until) || (dialog === 'Emergency closure' && !transferChoice)} onClick={() => setClosureReview(true)}>Review sample impact</Button>
        {closureReview && <Notice tone="info">Local review only. {dialog === 'Pause admissions' ? 'New joins would be paused; existing tickets would remain.' : transferChoice === 'accept' ? 'Illustrative accepted alternative requires a verified replacement before releasing the original.' : 'Original records remain; ongoing work needs separate resolution.'}</Notice>}
        <Notice>Existing tickets remain unchanged. Alternative branches require eligibility and customer consent. No automatic transfer or cancellation.</Notice>
        <p className={styles.note}>
          {reason.trim() && (dialog !== 'Temporary closure' || until) ? 'Draft reason recorded in this preview only.' : 'Enter a reason and reopening time if required to complete the preview.'}
        </p>
      </div>}
      <div className={styles.actions}>
        <Button className="preview-close"
          type="button"
          size="sm"
          variant="outline"
          onClick={() => setDialog('')}
        >Close preview</Button>
      </div>
    </Modal>}
  </>;
}
