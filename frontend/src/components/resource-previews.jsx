'use client';

import { useState } from 'react';
import Link from 'next/link';
import { ArrowLeft } from 'lucide-react';
import { Button, ErrorNotice, Field, Modal, Panel, StatusPill, TableWrap } from '@/components/ui';
import { BulkActions, SelectAll, SelectionCheckbox, useBulkSelection } from './bulk-selection';
import styles from './service-workspace.module.css';
import { canAssignOffering, mappingAvailability } from '@/lib/service-workspace.mjs';
import { COUNTER_DRAFT, counterDraftErrors, shiftDraftValid, operatorTransition } from '@/lib/operation-preview.mjs';

function PreviewLabel() {
  return <p className={styles.muted}><span className={styles.previewLabel}>Design preview</span> Local draft only · no live changes</p>;
}

function DetailHeader({ title, onBack, children }) {
  return (
    <div className={styles.detailHeader}>
      <div className={styles.actions}>
        <Button size="sm" variant="outline" icon={ArrowLeft} onClick={onBack}>Back</Button>
        <h2>{title}</h2>
      </div>
      <div className={styles.actions}>{children}</div>
    </div>
  );
}

function Row({ label, value }) {
  return <div className={styles.pickerHeader}><span>{label}</span><strong>{value ?? 'Not available'}</strong></div>;
}

function ChoiceGroup({ title, options, initialIds = [], scope, disabled = false }) {
  const selection = useBulkSelection(disabled ? [] : options.map((item) => item.id), scope, initialIds);
  return (
    <fieldset className={styles.picker}>
      <legend>{title}</legend>
      <SelectAll selection={selection} />
      {options.map((item) => (
        <label className={styles.choice} key={item.id}>
          <SelectionCheckbox label={item.name} checked={selection.has(item.id)} disabled={disabled}
            onChange={(checked) => selection.toggle(item.id, checked)} />
          <span>{item.name}</span>
        </label>
      ))}
      {!options.length && <p className={styles.muted}>No eligible choices available.</p>}
      <p className={styles.muted}>{selection.selected.length} selected · draft only</p>
    </fieldset>
  );
}

export function CounterDetails({ counter, branchName, services, offerings, assignedMappings = [], canSeeServices, canEdit, canManageEligibility, canQueue, onBack, onEdit, onToggleEligibility }) {
  const [eligibilityOpen, setEligibilityOpen] = useState(false);
  const [draftIds, setDraftIds] = useState([]);
  const [saving, setSaving] = useState(false);
  const [eligibilityError, setEligibilityError] = useState(null);

  const activeAssignedIds = assignedMappings
    .filter((mapping) => mapping.is_active === true)
    .map((mapping) => String(mapping.branch_service));
  const scopedOfferings = offerings.filter((offering) => String(offering.branch) === String(counter.branch));
  const eligibleOfferings = scopedOfferings.filter((offering) =>
    canAssignOffering({ id: offering.service, is_active: offering.masterActive }, offering, counter),
  );
  const unavailableOfferings = scopedOfferings.filter((offering) =>
    !eligibleOfferings.includes(offering) && assignedMappings.some((mapping) => String(mapping.branch_service) === String(offering.id)),
  );
  const unavailableRows = (editable = false) => unavailableOfferings.length > 0 && (
    <fieldset className={styles.picker}>
      <legend>Paused / unavailable mappings</legend>
      {unavailableOfferings.map((offering) => {
        const mapping = assignedMappings.find((row) => String(row.branch_service) === String(offering.id));
        return (
          <div className={styles.choice} key={offering.id}>
            <span>{offering.name} · {mappingAvailability(offering, counter, mapping)}</span>
            {editable && <Button size="sm" variant="danger-outline" disabled={saving || changes.length > 0}
              onClick={() => removePausedMapping(offering)}>Remove mapping · Live</Button>}
          </div>
        );
      })}
    </fieldset>
  );
  const selectedIds = eligibilityOpen ? draftIds : activeAssignedIds;
  const changes = eligibleOfferings.filter((offering) =>
    selectedIds.includes(String(offering.id)) !== activeAssignedIds.includes(String(offering.id)),
  );

  function openEligibility() {
    setDraftIds(activeAssignedIds.filter((id) => eligibleOfferings.some((offering) => String(offering.id) === id)));
    setEligibilityError(null);
    setEligibilityOpen(true);
  }

  async function applySingleChange() {
    if (changes.length !== 1 || !onToggleEligibility) return;
    const offering = changes[0];
    const shouldAssign = selectedIds.includes(String(offering.id));
    setSaving(true);
    setEligibilityError(null);
    try {
      await onToggleEligibility(offering, shouldAssign);
      setEligibilityOpen(false);
    } catch (error) {
      setEligibilityError(error);
    } finally {
      setSaving(false);
    }
  }

  async function removePausedMapping(offering) {
    if (!onToggleEligibility) return;
    setSaving(true);
    setEligibilityError(null);
    try {
      await onToggleEligibility(offering, false);
      setEligibilityOpen(false);
    } catch (error) {
      setEligibilityError(error);
    } finally {
      setSaving(false);
    }
  }

  return (
    <>
      <DetailHeader title={counter.label || `Counter ${counter.number}`} onBack={onBack}>
        <StatusPill status={counter.is_active === false ? 'INACTIVE' : counter.is_active === true && counter.is_open === true ? 'OPEN' : counter.is_active === true && counter.is_open === false ? 'CLOSED' : 'UNKNOWN'} />
        {canQueue && <Link className="btn btn-outline btn-sm" href={`/app/queue?branch=${counter.branch}`}>Live queue</Link>}
        {canEdit && <Button size="sm" onClick={onEdit}>Edit counter</Button>}
      </DetailHeader>
      <div className={styles.split}>
        <Panel title="Counter configuration">
          <div className={styles.stack}>
            <Row label="Counter label" value={counter.label} />
            <Row label="Counter number" value={counter.number} />
            <Row label="Branch" value={branchName} />
            <Row label="Configuration lifecycle" value={counter.is_active === true ? 'Active' : counter.is_active === false ? 'Inactive' : 'Unknown'} />
            <Row label="Operating switch" value={counter.is_open === true ? 'Open' : counter.is_open === false ? 'Closed' : 'Unknown'} />
            {canEdit && <CounterDraft />}
          </div>
        </Panel>
        <Panel title="Eligibility & assignments" action={canSeeServices && canManageEligibility
          ? <Button size="sm" variant="outline" onClick={openEligibility}>Manage eligibility</Button>
          : null}>
          <div className={styles.stack}>
            {!canSeeServices ? <Row label="Service eligibility" value="Not authorized" /> : (
              <div className={styles.stack}>
                <strong className={styles.muted}>Active branch offerings</strong>
                {eligibleOfferings.length ? eligibleOfferings.map((offering) => {
                  const mapping = assignedMappings.find((item) => String(item.branch_service) === String(offering.id));
                  const availability = mappingAvailability(offering, counter, mapping);
                  const assigned = availability === 'Assigned';
                  return <div className={styles.choice} key={offering.id}>
                    <span>{offering.name}</span>
                    <StatusPill status={assigned ? 'ACTIVE' : mapping?.is_active === false ? 'INACTIVE' : mapping ? 'UNKNOWN' : 'UNASSIGNED'}>{availability}</StatusPill>
                  </div>;
                }) : <p className={styles.muted}>No active service offerings are configured for this branch.</p>}
                {unavailableRows()}
              </div>
            )}
            <Row label="Assigned operator" value="Not available from current API" />
            <Row label="Staff availability" value="Unknown — membership is not an operator assignment" />
            <Row label="Required equipment" value="Not available from current API" />
            <div className={styles.picker}>
              <strong>Operational state</strong>
              <div className={styles.stack}>
                <Row label="Verified configuration" value={counter.is_active === true ? 'Active' : counter.is_active === false ? 'Inactive' : 'Unknown'} />
                <Row label="Verified operating switch" value={counter.is_open === true ? 'Open' : counter.is_open === false ? 'Closed' : 'Unknown'} />
                <p className={styles.muted}>Open does not mean available. Busy, on break, unassigned and offline cannot be inferred from the current counter response.</p>
              </div>
              <PreviewLabel />
              <div className={styles.badges}>
                {['AVAILABLE', 'BUSY', 'ON BREAK', 'UNASSIGNED', 'OFFLINE', 'CLOSED', 'INACTIVE', 'ARCHIVED'].map((state) => <span className={styles.badge} key={state}>{state}</span>)}
              </div>
            </div>
          </div>
        </Panel>
      </div>

      {eligibilityOpen && canManageEligibility && <Modal open wide onClose={() => setEligibilityOpen(false)} title="Counter service eligibility"
        description={`${counter.label || `Counter ${counter.number}`} · ${branchName || 'Selected branch'}. Only active offerings can be assigned. Existing unavailable mappings can be removed individually.`}>
        <div className={styles.stack}>
          <p className={styles.muted} role="status">{changes.length > 1 ? 'PREVIEW ONLY · No production data changed' : changes.length === 1 ? 'Single change · Live update. Save single change calls the existing API.' : 'No changes to save. Remove mapping actions are live updates.'}</p>
          {eligibilityError && <ErrorNotice error={eligibilityError} compact />}
          <div className={styles.pickerHeader}>
            <strong>{draftIds.length} selected</strong>
            <div className={styles.actions}>
              <Button size="sm" variant="outline" disabled={!eligibleOfferings.length} onClick={() => setDraftIds(eligibleOfferings.map((item) => String(item.id)))}>Select all eligible services</Button>
              <Button size="sm" variant="outline" onClick={() => setDraftIds([])}>Clear</Button>
            </div>
          </div>
          <fieldset className={styles.picker}>
            <legend>Services offered at this branch</legend>
            {eligibleOfferings.map((offering) => {
              const checked = draftIds.includes(String(offering.id));
              const mapping = assignedMappings.find((item) => String(item.branch_service) === String(offering.id));
              return <div className={styles.choice} key={offering.id}>
                <SelectionCheckbox label={offering.name} checked={checked} disabled={saving}
                  onChange={(value) => setDraftIds((previous) => value
                    ? [...new Set([...previous, String(offering.id)])]
                    : previous.filter((id) => id !== String(offering.id)))} />
                <span>{offering.name} <small className={styles.muted}>· {offering.token_prefix || 'No prefix'}</small></span>
                <StatusPill status={mapping?.is_active === true ? 'ACTIVE' : mapping?.is_active === false ? 'INACTIVE' : mapping ? 'UNKNOWN' : 'UNASSIGNED'}>
                  {mappingAvailability(offering, counter, mapping)}
                </StatusPill>
                {mapping?.is_active === false && <Button size="sm" variant="danger-outline" disabled={saving || changes.length > 0}
                  onClick={() => removePausedMapping(offering)}>Remove paused</Button>}
              </div>;
            })}
            {!eligibleOfferings.length && <p className={styles.muted}>No active offerings are available in this branch.</p>}
          </fieldset>
          {unavailableRows(true)}
          {changes.length > 1 ? <div className={styles.summary}>
            <strong>Batch change · PREVIEW ONLY</strong>
            <p>{changes.length} mapping changes proposed for {counter.label || `Counter ${counter.number}`}.</p>
            <ul>{changes.map((offering) => <li key={offering.id}>{selectedIds.includes(String(offering.id)) ? 'Assign' : 'Remove'} {offering.name}</li>)}</ul>
            <p>No production data changed. A backend atomic bulk endpoint is required to apply these changes together.</p>
          </div> : changes.length === 1 ? <div className={styles.summary}>
            One verified single-record operation is available: {selectedIds.includes(String(changes[0].id)) ? 'assign' : 'remove'} {changes[0].name}.
          </div> : <p className={styles.muted}>No changes to save.</p>}
          <div className={styles.actions}>
            {changes.length === 1 && <Button size="sm" loading={saving} onClick={applySingleChange}>Save single change</Button>}
            {changes.length > 1 && <Button size="sm" variant="outline" disabled>Batch save unavailable · Preview only</Button>}
            <Button size="sm" variant="outline" onClick={() => setEligibilityOpen(false)}>Close</Button>
          </div>
        </div>
      </Modal>}
    </>
  );
}

function CounterDraft() {
  const [draft, setDraft] = useState(COUNTER_DRAFT);
  const [applied, setApplied] = useState(null);
  const operators = ['Operator example 1', 'Operator example 2'];
  const resources = ['Service chair', 'Treatment room', 'Diagnostic equipment'];
  const set = (key, value) => setDraft(old => ({ ...old, [key]: value }));
  const errors = counterDraftErrors(draft);
  function toggle(key, value, checked) {
    setDraft(old => ({ ...old, [key]: checked ? [...new Set([...old[key], value])] : old[key].filter(item => item !== value) }));
  }
  return (
    <details>
      <summary>Advanced counter configuration · Preview</summary>
      <PreviewLabel />
      <div className={styles.split}>
        <Field label="Counter type"><select value={draft.type} onChange={event => set('type', event.target.value)}><option>Physical</option><option>Virtual</option></select></Field>
        <Field label="Queue mode"><select value={draft.queue} onChange={event => set('queue', event.target.value)}><option>Shared</option><option>Independent</option></select></Field>
        <Field label="Classification"><select value={draft.classification} onChange={event => set('classification', event.target.value)}><option>Regular</option><option>Special</option></select></Field>
        <Field label="Capacity"><input type="number" min="1" value={draft.capacity} onChange={event => set('capacity', event.target.value)} /></Field>
        <Field label="Opens"><input type="time" value={draft.from} onChange={event => set('from', event.target.value)} /></Field>
        <Field label="Closes"><input type="time" value={draft.to} onChange={event => set('to', event.target.value)} /></Field>
        <Field label="Admission rule"><input readOnly value="FIFO" /></Field>
      </div>
      <div className={styles.split}>
        {[['operators', 'Staff assignment · Preview only', operators], ['resources', 'Room & equipment requirements · Preview only', resources]].map(([key, label, options]) => (
          <fieldset className={styles.picker} key={key}>
            <legend>{label}</legend>
            <SelectAll selection={{ all: draft[key].length === options.length, mixed: draft[key].length > 0 && draft[key].length < options.length, total: options.length, selectAll: checked => set(key, checked ? options : []) }} />
            {options.map(name => <label className={styles.choice} key={name}><input type="checkbox" checked={draft[key].includes(name)} onChange={event => toggle(key, name, event.target.checked)} /> <span>{name}</span></label>)}
          </fieldset>
        ))}
      </div>
      {errors.map(error => <p key={error} role="alert" className={styles.relationshipError}>{error}</p>)}
      <div className={styles.actions}>
        <Button size="sm" variant="outline" onClick={() => { setDraft(COUNTER_DRAFT); setApplied(null); }}>Reset preview</Button>
        <Button size="sm" disabled={errors.length > 0} onClick={() => setApplied({ ...draft })}>Apply to preview</Button>
      </div>
      {applied && <div role="status" className={styles.summary}>Local configuration: {applied.type} · {applied.queue} · {applied.classification} · capacity {applied.capacity} · {applied.from}–{applied.to} · {applied.operators.length} sample operators · {applied.resources.length} resources. No live changes.</div>}
      <p className={styles.muted}>Staff eligibility, live resource compatibility and counter readiness require backend validation. No real assignment or reservation.</p>
    </details>
  );
}

const sampleResources = [
  { id: 'chair', name: 'Service chair', type: 'Equipment', status: 'Available' },
  { id: 'room', name: 'Treatment room', type: 'Room', status: 'Reserved' },
];

export function ResourcesPreview({ branches }) {
  const [branch, setBranch] = useState(String(branches[0]?.id || ''));
  const [editing, setEditing] = useState(false);
  const [resources, setResources] = useState({});
  const [draft, setDraft] = useState({ name: '', type: 'Room', exclusive: false });
  const [search, setSearch] = useState('');
  const branchResources = resources[branch] || sampleResources;
  const rows = branchResources.filter(item => item.name.toLowerCase().includes(search.trim().toLowerCase()));
  const selection = useBulkSelection(branch ? rows.map(item => item.id) : [], `resources:${branch}:${search}`);
  const valid = Boolean(draft.name.trim()) && !branchResources.some(item => item.name.toLowerCase() === draft.name.trim().toLowerCase());
  return (
    <Panel title="Rooms & equipment" action={<Button size="sm" onClick={() => setEditing(!editing)}>Add resource · Preview</Button>}>
      <PreviewLabel />
      <Field label="Branch"><select value={branch} onChange={(event) => { setBranch(event.target.value); setEditing(false); }}>
        <option value="">Choose authorized branch</option>
        {branches.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
      </select></Field>
      {branch && <>
        <Field label="Search sample resources"><input value={search} onChange={event => setSearch(event.target.value)} /></Field>
        <TableWrap><thead><tr><th><SelectionCheckbox label="Select all resources" checked={selection.all} mixed={selection.mixed} disabled={!selection.total} onChange={selection.selectAll} /></th><th>Resource</th><th>Type</th><th>Example state</th></tr></thead>
          <tbody>{rows.map((item) => <tr key={item.id}>
            <td><SelectionCheckbox label={`Select ${item.name}`} checked={selection.has(item.id)} onChange={(checked) => selection.toggle(item.id, checked)} /></td>
            <td>{item.name}</td><td>{item.type}</td><td>{item.status}</td>
          </tr>)}</tbody>
        </TableWrap>
        {editing && <div className={styles.stack}>
          <Field label="Resource name"><input value={draft.name} onChange={event => setDraft(old => ({ ...old, name: event.target.value }))} /></Field>
          <Field label="Type"><select value={draft.type} onChange={event => setDraft(old => ({ ...old, type: event.target.value }))}><option>Room</option><option>Equipment</option></select></Field>
          <label className={styles.choice}><input type="checkbox" checked={draft.exclusive} onChange={event => setDraft(old => ({ ...old, exclusive: event.target.checked }))} /> Exclusive use</label>
          {!valid && <p className={styles.muted}>Enter a unique sample resource name.</p>}
          <div className={styles.actions}>
            <Button size="sm" variant="outline" onClick={() => { setDraft({ name: '', type: 'Room', exclusive: false }); setEditing(false); }}>Discard draft</Button>
            <Button size="sm" disabled={!valid} onClick={() => {
              setResources(old => ({ ...old, [branch]: [...branchResources, { ...draft, name: draft.name.trim(), id: `sample-${Date.now()}`, status: 'Available (sample)' }] }));
              setDraft({ name: '', type: 'Room', exclusive: false }); setEditing(false);
            }}>Apply to preview</Button>
          </div>
        </div>}
      </>}
    </Panel>
  );
}

const sampleSkills = ['Haircut', 'Hair wash', 'Facial'].map((name) => ({ id: name, name }));
const sampleCounters = ['Counter 1', 'Counter 2'].map((name) => ({ id: name, name }));

export function StaffDetails({ member, email, roleName, branchesLabel, canEdit, onBack, onEdit }) {
  const [tab, setTab] = useState('Profile & access');
  const tabs = ['Profile & access', 'Skills & services', 'Shifts', 'Reviews & performance'];

  return (
    <>
      <DetailHeader title={member.name || member.user?.name || email} onBack={onBack}>
        <StatusPill status={member.is_active ? 'ACTIVE' : 'INACTIVE'} />
        {canEdit && <Button size="sm" onClick={onEdit}>Edit team member</Button>}
      </DetailHeader>
      <div className="compact-toolbar">
        <div className="pill-tabs">
          {tabs.map((item) => <button type="button" key={item} aria-pressed={tab === item}
            className={tab === item ? 'active' : ''} onClick={() => setTab(item)}>{item}</button>)}
        </div>
      </div>
      {tab === 'Profile & access' && (
        <div className={styles.split}>
          <Panel title="Profile & access">
            <div className={styles.stack}>
              <Row label="Email" value={email} />
              <Row label="Role" value={roleName} />
              <Row label="Branch access" value={branchesLabel} />
            </div>
          </Panel>
          <Panel title="Work context">
            <div className={styles.stack}>
              <Row label="Eligible services" value="Not integrated" />
              <Row label="Counter assignment" value="Not integrated" />
              <Row label="Shift / availability" value="Unknown" />
              <Row label="Workload & reviews" value="Not integrated" />
              <p className={styles.muted}>Membership activation is not staff availability.</p>
            </div>
          </Panel>
        </div>
      )}
      {tab === 'Skills & services' && <Panel title="Skills & assignments">
        <PreviewLabel />
        {canEdit ? <div className={styles.split}>
          <ChoiceGroup title="Example service skills" options={sampleSkills} scope={`skills:${member.id}`} />
          <ChoiceGroup title="Example counter assignments" options={sampleCounters} scope={`assignments:${member.id}`} />
        </div> : <p className={styles.muted}>Assignment data is not integrated.</p>}
        <p className={styles.muted}>These examples do not represent the member’s current skills or assignments.</p>
      </Panel>}
      {tab === 'Shifts' && <Panel title="Shift & handover">
        <PreviewLabel />
        <p className={styles.muted}>No live shift data available. Confirmed staff changes require customer approval.</p>
        {canEdit && <OperatorShiftPreview />}
      </Panel>}
      {tab === 'Reviews & performance' && <Panel title="Verified feedback & performance">
        <PreviewLabel />
        <Row label="Verified rating" value="Not integrated" />
        <Row label="Completed visits" value="Not integrated" />
      </Panel>}
    </>
  );
}

function OperatorShiftPreview() {
  const [state, setState] = useState('Off shift');
  const [busy, setBusy] = useState(false);
  const [qualified, setQualified] = useState(false);
  const [consent, setConsent] = useState(false);
  const [message, setMessage] = useState('');
  function action(name) {
    const next = operatorTransition(state, name, { busy, qualified, consent });
    if (next === state) {
      setMessage('Blocked in sample: check shift state, ongoing work, qualified replacement and customer approval.');
      return;
    }
    setState(next);
    if (next === 'Off shift') setBusy(false);
    setMessage(`${name}: ${next} · local preview only`);
  }
  return <div className={styles.stack}>
    <PreviewLabel />
    <Row label="Sample shift state" value={state} />
    <label className={styles.choice}><input type="checkbox" checked={busy} disabled={state !== 'Available'} onChange={event => { setBusy(event.target.checked); setConsent(false); }} /> Ongoing sample service</label>
    {busy && <>
      <label className={styles.choice}><input type="checkbox" checked={qualified} onChange={event => setQualified(event.target.checked)} /> Qualified replacement available (sample)</label>
      <label className={styles.choice}><input type="checkbox" checked={consent} onChange={event => setConsent(event.target.checked)} /> Customer approved replacement (sample)</label>
      <Button size="sm" variant="outline" onClick={() => setBusy(false)}>Complete sample work</Button>
    </>}
    <div className={styles.actions}>
      {['Check in', 'Scheduled break', 'Unscheduled break', 'Resume', 'Check out', 'Handover'].map(name => <Button size="sm" variant="outline" key={name} onClick={() => action(name)}>{name}</Button>)}
    </div>
    {message && <p role="status" className={styles.muted}>{message}</p>}
  </div>;
}

const days = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'].map((name) => ({ id: name, name }));
const sampleOperators = ['Example operator A', 'Example operator B', 'Example operator C'].map((name) => ({ id: name, name }));

export function ShiftsPreview({ branches }) {
  const [branch, setBranch] = useState(String(branches[0]?.id || ''));
  const [assigning, setAssigning] = useState(false);
  const [view, setView] = useState('week');
  const [schedule, setSchedule] = useState({});
  const [shiftDraft, setShiftDraft] = useState({ start: '09:00', end: '17:00', breakStart: '', breakEnd: '' });
  const draftOperators = useBulkSelection(assigning ? sampleOperators.map(item => item.id) : [], `draft-operators:${branch}`);
  const draftDays = useBulkSelection(assigning ? days.map(item => item.id) : [], `draft-days:${branch}`);
  const selection = useBulkSelection(branch ? sampleOperators.map((item) => item.id) : [], `shifts:${branch}:${view}`);
  const visibleDays = view === 'day' ? [days[3]] : days;

  return (
    <>
      <Panel title="Shift schedule" action={<div className={styles.actions}>
        <select aria-label="Branch" value={branch} onChange={(event) => { setBranch(event.target.value); setAssigning(false); }}>
          <option value="">Choose authorized branch</option>
          {branches.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
        </select>
        <select aria-label="Schedule view" value={view} onChange={(event) => setView(event.target.value)}>
          <option value="week">Example week</option>
          <option value="day">Example day</option>
        </select>
        <Button size="sm" disabled={!branch} onClick={() => { setAssigning(true); }}>Assign shift · Preview</Button>
      </div>}>
        <PreviewLabel />
        {branch && <>
          <TableWrap>
            <thead>
              <tr>
                <th><SelectionCheckbox label="Select all example operators" checked={selection.all} mixed={selection.mixed} disabled={!selection.total} onChange={selection.selectAll} /></th>
                <th>Staff</th>
                {visibleDays.map((day) => <th key={day.id}>{day.name.slice(0, 3)}</th>)}
                <th className="bulk-action-cell" data-column-label="Actions">
                  {selection.selected.length ? <BulkActions selection={selection} actions={[
                    { label: 'Assign selected shifts · Preview', onSelect: () => setAssigning(true) },
                  ]} /> : 'Actions'}
                </th>
              </tr>
            </thead>
            <tbody>{sampleOperators.map((operator, index) => <tr key={operator.id}>
              <td><SelectionCheckbox label={`Select ${operator.name}`} checked={selection.has(operator.id)} onChange={(checked) => selection.toggle(operator.id, checked)} /></td>
              <td>{operator.name}</td>
              {visibleDays.map((day) => {
                const local = schedule[`${branch}:${operator.id}:${day.id}`];
                return <td key={day.id}>{local ? <span className="tag">{local.start}–{local.end}</span> : day.id === 'Friday' ? 'Off' : <span className="tag">{index === 1 ? '12–20' : '09–17'}</span>}</td>;
              })}
              <td>—</td>
            </tr>)}</tbody>
          </TableWrap>
        </>}
      </Panel>
      <div className={styles.split}>
        <Panel title="Current shift">
          <Row label="Actual check-in / availability" value="Not integrated" />
          <p className={styles.muted}>Example shifts are not live operator states.</p>
        </Panel>
        <Panel title="Handover policy">
          <p className="notice notice-warn">An ongoing service must finish or be safely handed over before checkout. Confirmed staff changes require customer consent.</p>
        </Panel>
      </div>
      {assigning && branch && <Modal open title="Assign shift — preview" onClose={() => setAssigning(false)} wide>
        <PreviewLabel />
        <div className={styles.split}>
          {[["Example operators", sampleOperators, draftOperators], ["Working days", days, draftDays]].map(([title, options, selected]) => <fieldset className={styles.picker} key={title}>
            <legend>{title}</legend><SelectAll selection={selected} />
            {options.map(item => <label className={styles.choice} key={item.id}><SelectionCheckbox label={item.name} checked={selected.has(item.id)} onChange={checked => selected.toggle(item.id, checked)} />{item.name}</label>)}
          </fieldset>)}
          {[['start', 'Starts'], ['end', 'Ends'], ['breakStart', 'Break starts'], ['breakEnd', 'Break ends']].map(([key, label]) => <Field key={key} label={label}><input type="time" value={shiftDraft[key]} onChange={event => setShiftDraft(old => ({ ...old, [key]: event.target.value }))} /></Field>)}
        </div>
        <p className={styles.muted}>{draftOperators.selected.length} operators × {draftDays.selected.length} days. Only the sample grid changes. Real capacity and overlaps require backend validation.</p>
        {!shiftDraftValid(shiftDraft) && <p role="alert" className={styles.relationshipError}>Enter valid shift and break times.</p>}
        <div className={styles.actions}>
          <Button size="sm" variant="outline" onClick={() => setAssigning(false)}>Discard draft</Button>
          <Button size="sm" disabled={!shiftDraftValid(shiftDraft) || !draftOperators.selected.length || !draftDays.selected.length} onClick={() => {
            setSchedule(old => ({ ...old, ...Object.fromEntries(draftOperators.selected.flatMap(operator => draftDays.selected.map(day => [`${branch}:${operator}:${day}`, { ...shiftDraft }])) ) }));
            setAssigning(false);
          }}>Apply to sample schedule</Button>
        </div>
      </Modal>}
    </>
  );
}
