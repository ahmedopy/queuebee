'use client';

import { useState } from 'react';
import { api, DEMO_MODE } from '@/lib/api';
import { useLive } from '@/hooks/use-live';
import {CounterProfileLive,ResourcesLive,SkillsLive,ShiftsLive} from './operational-live';
import { usePreviewState } from '@/hooks/use-preview-state';
import { useWorkspace } from '@/components/auth-context';
import Link from 'next/link';
import { ArrowLeft } from 'lucide-react';
import { Button, ErrorNotice, Field, Modal, Panel, SearchField, StatusPill, TableWrap } from '@/components/ui';
import { BulkActions, SelectAll, SelectionCheckbox, useBulkSelection } from './bulk-selection';
import styles from './service-workspace.module.css';
import { canAssignOffering, mappingAvailability } from '@/lib/service-workspace.mjs';
import { COUNTER_DRAFT, counterDraftErrors, shiftDraftValid, operatorTransition, SAMPLE_OPERATOR_NAMES, SAMPLE_SKILLS, sampleOperatorProfile, sampleOperatorReadiness, sampleHandover, sampleShiftConflict, sampleCounterOccupied } from '@/lib/operation-preview.mjs';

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

export function CounterDetails({ counter, branchName, services, offerings, assignedMappings = [], canSeeServices, canEdit, canManageEligibility, canQueue, onBack, onEdit, onToggleEligibility, onRefresh }) {
  const [eligibilityOpen, setEligibilityOpen] = useState(false);
  const [draftIds, setDraftIds] = useState([]);
  const [saving, setSaving] = useState(false);
  const [eligibilityError, setEligibilityError] = useState(null);
  const [review, setReview] = useState(null);
  const {business} = useWorkspace();
  const {data:readiness,error:readinessError,refresh:refreshReadiness} = useLive(()=>api(`/branches/${counter.branch}/operations/counters/${counter.id}/readiness/`,{params:{business:business.id}}),[business.id,counter.branch,counter.id],15000);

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
  const allDraftSelected = eligibleOfferings.length > 0 &&
    eligibleOfferings.every((item) => draftIds.includes(String(item.id)));
  const selectedIds = eligibilityOpen ? draftIds : activeAssignedIds;
  const changes = eligibleOfferings.filter((offering) =>
    selectedIds.includes(String(offering.id)) !== activeAssignedIds.includes(String(offering.id)),
  );

  function openEligibility() {
    setDraftIds(activeAssignedIds.filter((id) => eligibleOfferings.some((offering) => String(offering.id) === id)));
    setEligibilityError(null);
    setReview(null);
    setEligibilityOpen(true);
  }

  async function saveChanges(apply) {
    if (!changes.length || changes.length > 100 || saving) return;
    setSaving(true);
    setEligibilityError(null);
    try {
      const records=changes.map(offering=>({counter_id:Number(counter.id),offering_id:Number(offering.id),is_active:selectedIds.includes(String(offering.id))}));
      const response=await api('/configuration/bulk-mappings/',{method:'POST',params:{business:business.id},data:{changes:records,apply,...(apply?{expected:review.expected}:{})}});
      if (apply) {
        if (!response.applied) throw new Error('The server did not confirm changes.');
        setEligibilityOpen(false);
        await onRefresh?.();
        await refreshReadiness();
      } else setReview(response);
    } catch (error) {
      setEligibilityError(error);
      setReview(null);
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
            {canEdit && (DEMO_MODE ? <CounterDraft counter={counter} /> : <CounterProfileLive key={counter.id} counter={counter}/>)}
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
            <div className={styles.picker}>
              <strong>Operational readiness</strong>
              <ErrorNotice error={readinessError} onRetry={refreshReadiness}/>
              {readiness&&<>
                <Row label="Status" value={readiness.ready?'Ready':'Not ready'}/>
                <Row label="Assigned operators" value={readiness.operators.length?readiness.operators.map(row=>`${row.display_name || "Staff "+row.membership_id} · ${row.state.replaceAll('_',' ')}`).join(', '):'No checked-in operator'}/>
                <Row label="Required equipment / rooms" value={readiness.resources.length?readiness.resources.map(row=>`${row.name}${row.is_active?'':' (inactive)'}`).join(', '):'None configured'}/>
                {readiness.reasons.length>0&&<ul>{readiness.reasons.map(reason=><li key={reason}>{reason.replaceAll('_',' ').toLowerCase()}</li>)}</ul>}
                {!readiness.routing_enforced&&<p className={styles.muted}>Readiness reflects staff and resource configuration. Queue dispatch follows active counter eligibility.</p>}
              </>}
            </div>
          </div>
        </Panel>
      </div>

      {eligibilityOpen && canManageEligibility && <Modal open wide onClose={() => setEligibilityOpen(false)} title="Counter service eligibility"
        description={`${counter.label || `Counter ${counter.number}`} · ${branchName || 'Selected branch'}. Only active offerings can be assigned. Existing unavailable mappings can be removed individually.`}>
        <div className={styles.stack}>
          <p className={styles.muted} role="status">{changes.length ? `${changes.length} changes to review and save together.` : 'No changes to save.'}</p>
          {eligibilityError && <ErrorNotice error={eligibilityError} compact />}
          <div className={styles.pickerHeader}>
            <strong>{draftIds.length} selected</strong>
            <div className={styles.actions}>
              <Button
                size="sm"
                variant="outline"
                disabled={saving || !eligibleOfferings.length}
                onClick={() => {setReview(null);setDraftIds(allDraftSelected ? [] : eligibleOfferings.map((item) => String(item.id)));}}
              >
                {allDraftSelected ? 'Deselect all eligible services' : 'Select all eligible services'}
              </Button>
            </div>
          </div>
          <fieldset className={styles.picker}>
            <legend>Services offered at this branch</legend>
            {eligibleOfferings.map((offering) => {
              const checked = draftIds.includes(String(offering.id));
              const mapping = assignedMappings.find((item) => String(item.branch_service) === String(offering.id));
              return <div className={styles.choice} key={offering.id}>
                <SelectionCheckbox label={offering.name} checked={checked} disabled={saving}
                  onChange={(value) => {setReview(null);setDraftIds((previous) => value ? [...new Set([...previous, String(offering.id)])] : previous.filter((id) => id !== String(offering.id)));}} />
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
          {changes.length > 0 && <div className={styles.summary}>
            <strong>Mapping changes</strong>
            <ul>{changes.map(offering=><li key={offering.id}>{selectedIds.includes(String(offering.id))?'Assign':'Pause'} {offering.name}</li>)}</ul>
            {changes.length>100&&<p>Review at most 100 changes at a time.</p>}
            {review&&<p role="status">{review.count} changes validated. Confirm to save.</p>}
          </div>}
          <div className={styles.actions}>
            {changes.length>0&&<Button size="sm" disabled={saving||changes.length>100} onClick={()=>saveChanges(false)}>Review changes</Button>}
            {review&&<Button size="sm" loading={saving} onClick={()=>saveChanges(true)}>Save changes</Button>}
            <Button size="sm" variant="outline" onClick={() => setEligibilityOpen(false)}>Close</Button>
          </div>
        </div>
      </Modal>}
    </>
  );
}

function CounterDraft({ counter }) {
  const { business } = useWorkspace();
  const [configurations, setConfigurations] = usePreviewState(`counter-drafts:${business?.id}`, {});
  const applied = configurations[String(counter.id)] || null;
  const setApplied = value => setConfigurations(old => ({ ...old, [String(counter.id)]: value }));
  const [draft, setDraft] = useState(applied || COUNTER_DRAFT);
  const [catalog] = usePreviewState(`resources:${business?.id}`, {});
  const [profiles] = usePreviewState(`operator-profiles:${business?.id}`, {});
  const operators = sampleOperators.map(item => item.name);
  const resources = (catalog[String(counter.branch)] || sampleResources).filter(item => item.status !== 'Reserved' && item.status !== 'Unavailable').map(item => item.name);
  const set = (key, value) => setDraft(old => ({ ...old, [key]: value }));
  const errors = counterDraftErrors(draft);
  const inUse = sampleCounterOccupied(profiles, counter.branch, counter.id);
  if (draft.resources.some(name => !resources.includes(name))) errors.push('Selected sample resource is no longer available. Review the assignment.');
  if (draft.operators.some(name => !sampleOperatorProfile(profiles, counter.branch, name).skills.length)) errors.push('Selected sample operator has no configured skills.');
  if (draft.operators.some(name => !operators.includes(name))) errors.push('Review unknown sample operator assignments.');
  const overlapping = Object.entries(configurations).filter(([id, other]) => id !== String(counter.id) && other && draft.from < other.to && other.from < draft.to);
  if (overlapping.some(([, other]) => other.operators?.some(name => draft.operators.includes(name)))) errors.push('A sample operator is already assigned during these hours.');
  if (overlapping.some(([, other]) => other.branch === String(counter.branch) && other.resources?.some(name => draft.resources.includes(name)))) errors.push('A required sample resource is assigned to another overlapping counter.');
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
      {inUse && <p className={styles.muted}>Complete or hand over ongoing sample work before changing this configuration.</p>}
      {errors.map(error => <p key={error} role="alert" className={styles.relationshipError}>{error}</p>)}
      <div className={styles.actions}>
        <Button size="sm" variant="outline" disabled={inUse} onClick={() => { setDraft(COUNTER_DRAFT); setApplied(null); }}>Reset preview</Button>
        <Button size="sm" disabled={inUse || errors.length > 0} onClick={() => setApplied({ ...draft, branch: String(counter.branch), label: counter.label || `Counter ${counter.number}` })}>Apply to preview</Button>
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
  const { business } = useWorkspace();
  const [resources, setResources] = usePreviewState(`resources:${business?.id}`, {});
  const [draft, setDraft] = useState({ name: '', type: 'Room', exclusive: false });
  const [search, setSearch] = useState('');
  const branchResources = resources[branch] || sampleResources;
  const rows = branchResources.filter(item => item.name.toLowerCase().includes(search.trim().toLowerCase()));
  const selection = useBulkSelection(branch ? rows.map(item => item.id) : [], `resources:${branch}:${search}`);
  const valid = Boolean(draft.name.trim()) && !branchResources.some(item => item.name.toLowerCase() === draft.name.trim().toLowerCase());
  return (
    <Panel title="Rooms & equipment">
      <div className="record-toolbar record-toolbar-standalone">
        {branch && <SearchField value={search} onChange={setSearch} placeholder="Search sample resources…" />}
        <select className="filter-select" aria-label="Branch" value={branch} onChange={(event) => { setBranch(event.target.value); setEditing(false); }}>
          <option value="">Choose authorized branch</option>
          {branches.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
        </select>
        <Button size="sm" onClick={() => setEditing(!editing)}>Add resource · Preview</Button>
      </div>
      <PreviewLabel />
      {branch && <>
        <TableWrap><thead><tr><th><SelectionCheckbox label="Select all resources" checked={selection.all} mixed={selection.mixed} disabled={!selection.total} onChange={selection.selectAll} /></th><th>Resource</th><th>Type</th><th>Example state</th><th>{selection.selected.length ? <BulkActions selection={selection} actions={[{ label: 'Mark unavailable in preview', onSelect: () => setResources(old => ({ ...old, [branch]: branchResources.map(item => selection.has(item.id) && item.status !== 'Reserved' ? { ...item, status: 'Unavailable' } : item) })) }, { label: 'Restore sample availability', onSelect: () => setResources(old => ({ ...old, [branch]: branchResources.map(item => selection.has(item.id) && item.status === 'Unavailable' ? { ...item, status: 'Available' } : item) })) }]} /> : 'Actions'}</th></tr></thead>
          <tbody>{rows.map((item) => <tr key={item.id}>
            <td><SelectionCheckbox label={`Select ${item.name}`} checked={selection.has(item.id)} onChange={(checked) => selection.toggle(item.id, checked)} /></td>
            <td>{item.name}</td><td>{item.type}</td><td>{item.status}</td><td>Sample only</td>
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


export function StaffDetails({ member, email, roleName, branchesLabel, branches = [], canEdit, onBack, onEdit }) {
  const [tab, setTab] = useState('Profile & access');
  const {business} = useWorkspace();
  const {data:performance,error:performanceError,refresh:refreshPerformance}=useLive(()=>api(`/memberships/${member.id}/performance/`,{params:{business:business.id}}),[business.id,member.id],15000);
  const [sampleBranch, setSampleBranch] = useState(String(branches[0]?.id || ''));
  const sampleBranchAllowed = branches.some(branch => String(branch.id) === sampleBranch);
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
              <ErrorNotice error={performanceError} onRetry={refreshPerformance}/>
              {performance&&<>
                <Row label="Active service qualifications" value={performance.qualified_offerings}/>
                <Row label="Checked-in counter assignments" value={performance.current_shifts.length?performance.current_shifts.map(row=>`${row.counter__label||'Counter '+row.counter_id} · ${row.state}`).join(', '):'No checked-in shifts'}/>
                <Row label="Completed tickets (30 days)" value={performance.completed_tickets}/>
                <Row label="Customer reviews (30 days)" value={performance.review_count}/>
              </>}
            </div>
          </Panel>
        </div>
      )}
      {tab === 'Skills & services' && !DEMO_MODE && <SkillsLive branches={branches} member={member} canEdit={canEdit}/>}
      {tab === 'Skills & services' && DEMO_MODE && <Panel title="Skills & assignments">
        <PreviewLabel />
        {canEdit && <Field label="Authorized branch for isolated operator scenario"><select value={sampleBranch} onChange={event => setSampleBranch(event.target.value)}><option value="">Choose branch</option>{branches.map(branch => <option key={branch.id} value={branch.id}>{branch.name}</option>)}</select></Field>}
        {canEdit && sampleBranchAllowed ? <OperatorShiftPreview key={sampleBranch} branch={sampleBranch} /> : <p className={styles.muted}>Assignment data is not integrated.</p>}
        <p className={styles.muted}>These examples do not represent the member’s current skills or assignments.</p>
      </Panel>}
      {tab === 'Shifts' && !DEMO_MODE && <ShiftsLive branches={branches} member={member}/>}
      {tab === 'Shifts' && DEMO_MODE && <Panel title="Shift & handover">
        <PreviewLabel />
        <p className={styles.muted}>No live shift data available. Confirmed staff changes require customer approval.</p>
        {canEdit && sampleBranchAllowed && <OperatorShiftPreview key={sampleBranch} branch={sampleBranch} />}
      </Panel>}
      {tab === 'Reviews & performance' && <Panel title="Verified feedback & performance">
        <ErrorNotice error={performanceError} onRetry={refreshPerformance}/>
        {performance&&<>
          <p className={styles.muted}>Recorded activity and customer feedback over the past {performance.period_days} days, within your authorized branches.</p>
          <Row label="Average customer rating" value={performance.average_rating==null?'No reviews yet':`${Number(performance.average_rating).toFixed(1)} / 5`}/>
          <Row label="Customer reviews" value={performance.review_count}/>
          <Row label="Tickets completed by this staff member" value={performance.completed_tickets}/>
          <Row label="Completed assigned service stages" value={performance.completed_assigned_stages}/>
        </>}
      </Panel>}
    </>
  );
}

function OperatorShiftPreview({ branch }) {
  const { business } = useWorkspace();
  const [profiles, setProfiles] = usePreviewState(`operator-profiles:${business?.id}`, {});
  const [schedule] = usePreviewState(`shifts:${business?.id}`, {});
  const [configurations] = usePreviewState(`counter-drafts:${business?.id}`, {});
  const [catalog] = usePreviewState(`resources:${business?.id}`, {});
  const [operator, setOperator] = useState(SAMPLE_OPERATOR_NAMES[0]);
  const [day, setDay] = useState('Wednesday');
  const [time, setTime] = useState('10:00');
  const [skill, setSkill] = useState('Haircut');
  const [replacement, setReplacement] = useState('');
  const [consent, setConsent] = useState(false);
  const [message, setMessage] = useState('');
  const profile = sampleOperatorProfile(profiles, branch, operator);
  const assignments = Object.entries(configurations).filter(([, item]) => item?.branch === String(branch) && item.operators?.includes(operator));
  const shiftFor = name => schedule[`${branch}:${name}:${day}`];
  const resources = catalog[String(branch)] || sampleResources;
  const context = (name, counter, service) => sampleOperatorReadiness({ profile: sampleOperatorProfile(profiles, branch, name), shift: shiftFor(name), time, counter, resources, skill: service });
  const activeAssignment = assignments.find(([id, item]) => context(operator, item, skill).eligible && !sampleCounterOccupied(profiles, branch, id));
  const replaceCounter = configurations[profile.counter];
  const eligibleReplacement = Boolean(replacement && replaceCounter?.operators?.includes(replacement) && context(replacement, replaceCounter, profile.service).eligible);
  const patch = change => setProfiles(old => ({ ...old, [`${branch}:${operator}`]: { ...sampleOperatorProfile(old, branch, operator), ...change } }));
  function action(name) {
    if (name === 'Handover') {
      const next = sampleHandover(profiles, branch, operator, replacement, { consent, eligible: eligibleReplacement });
      if (next === profiles) { setMessage('Blocked in sample: qualified available replacement and customer approval required.'); return; }
      setProfiles(next); setConsent(false); setMessage('Local handover applied; no real assignment changed.'); return;
    }
    if (name === 'Check in' && (!shiftFor(operator) || time < shiftFor(operator).start || time >= shiftFor(operator).end)) {
      setMessage('Configure a sample shift covering this time first.'); return;
    }
    const next = operatorTransition(profile.state, name, { busy: profile.busy });
    if (next === profile.state) { setMessage('Blocked in sample: check shift state and ongoing work.'); return; }
    patch({ state: next });
    setMessage(`${name}: ${next} · local preview only`);
  }
  return <div className={styles.stack}>
    <PreviewLabel />
    <p className={styles.muted}>These are synthetic operators shared with the counter and shift preview, not this member’s live assignment.</p>
    <div className={styles.split}>
      <Field label="Example operator"><select value={operator} onChange={event => { setOperator(event.target.value); setConsent(false); setReplacement(''); setMessage(''); }}>{SAMPLE_OPERATOR_NAMES.map(name => <option key={name}>{name}</option>)}</select></Field>
      <Field label="Sample day"><select value={day} onChange={event => setDay(event.target.value)}>{days.map(item => <option key={item.id}>{item.name}</option>)}</select></Field>
      <Field label="Sample time"><input type="time" value={time} onChange={event => setTime(event.target.value)} /></Field>
      <Field label="Service scenario"><select value={skill} onChange={event => setSkill(event.target.value)}>{SAMPLE_SKILLS.map(name => <option key={name}>{name}</option>)}</select></Field>
    </div>
    <fieldset className={styles.picker}><legend>Sample service skills</legend>
      <SelectAll selection={{ all: profile.skills.length === SAMPLE_SKILLS.length, mixed: profile.skills.length > 0 && profile.skills.length < SAMPLE_SKILLS.length, total: SAMPLE_SKILLS.length, selectAll: checked => { if (!profile.busy) patch({ skills: checked ? [...SAMPLE_SKILLS] : [] }); } }} />
      {SAMPLE_SKILLS.map(name => <label key={name} className={styles.choice}><input type="checkbox" disabled={profile.busy} checked={profile.skills.includes(name)} onChange={event => patch({ skills: event.target.checked ? [...new Set([...profile.skills, name])] : profile.skills.filter(item => item !== name) })} />{name}</label>)}
    </fieldset>
    <Row label="Sample shift" value={shiftFor(operator) ? `${shiftFor(operator).start}–${shiftFor(operator).end}` : 'Configure in Shift schedule'} />
    <Row label="Sample shift state" value={profile.state} />
    {assignments.map(([id, item]) => <Row key={id} label={item.label || `Sample counter ${id}`} value={context(operator, item, skill).reason} />)}
    {!assignments.length && <p className={styles.muted}>Assign this operator in Advanced counter configuration first.</p>}
    <Button size="sm" disabled={!activeAssignment || profile.busy} onClick={() => patch({ busy: true, service: skill, counter: activeAssignment[0] })}>Start sample work</Button>
    {profile.busy && <>
      <Row label="Ongoing sample service" value={profile.service} />
      <Field label="Qualified replacement"><select value={replacement} onChange={event => { setReplacement(event.target.value); setConsent(false); }}><option value="">Choose replacement</option>{SAMPLE_OPERATOR_NAMES.filter(name => name !== operator).map(name => <option key={name}>{name}</option>)}</select></Field>
      <p className={styles.muted}>{eligibleReplacement ? 'Replacement is eligible in sample' : 'Replacement must be assigned, available and qualified.'}</p>
      <label className={styles.choice}><input type="checkbox" checked={consent} onChange={event => setConsent(event.target.checked)} /> Customer approved replacement (sample)</label>
      <Button size="sm" variant="outline" onClick={() => patch({ busy: false, service: '', counter: '' })}>Complete sample work</Button>
    </>}
    <div className={styles.actions}>
      {['Check in', 'Scheduled break', 'Unscheduled break', 'Resume', 'Check out', 'Handover'].map(name => <Button size="sm" variant="outline" key={name} onClick={() => action(name)}>{name}</Button>)}
    </div>
    {message && <p role="status" className={styles.muted}>{message}</p>}
  </div>;
}

const days = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'].map((name) => ({ id: name, name }));
const sampleOperators = SAMPLE_OPERATOR_NAMES.map((name) => ({ id: name, name }));

export function ShiftsPreview({ branches }) {
  const [branch, setBranch] = useState(String(branches[0]?.id || ''));
  const [assigning, setAssigning] = useState(false);
  const [view, setView] = useState('week');
  const { business } = useWorkspace();
  const [schedule, setSchedule] = usePreviewState(`shifts:${business?.id}`, {});
  const [shiftDraft, setShiftDraft] = useState({ start: '09:00', end: '17:00', breakStart: '', breakEnd: '' });
  const draftOperators = useBulkSelection(assigning ? sampleOperators.map(item => item.id) : [], `draft-operators:${branch}:${assigning}`);
  const draftDays = useBulkSelection(assigning ? days.map(item => item.id) : [], `draft-days:${branch}`);
  const selection = useBulkSelection(branch ? sampleOperators.map((item) => item.id) : [], `shifts:${branch}:${view}`);
  const visibleDays = view === 'day' ? [days[3]] : days;
  const shiftConflict = draftOperators.selected.some(operator => draftDays.selected.some(day => sampleShiftConflict(schedule, branch, operator, day, shiftDraft)));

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
                return <td key={day.id}>{local ? <span className="tag">{local.start}–{local.end}</span> : 'Not configured'}</td>;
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
          {branch && branches.some(item => String(item.id) === branch) && <OperatorShiftPreview key={branch} branch={branch} />}
        </Panel>
        <Panel title="Handover policy">
          <p className="notice notice-warn">An ongoing service must finish or be safely handed over before checkout. Confirmed staff changes require customer consent.</p>
        </Panel>
      </div>
      {assigning && branch && <Modal open title="Assign shift — preview" onClose={() => setAssigning(false)} wide>
        <PreviewLabel />
        <div className={styles.split}>
          {[["Example operators", sampleOperators, draftOperators], ["Working days", days, draftDays]].map(([title, options, selected]) => <fieldset className={styles.picker} key={title}>
            <legend>{title}</legend><SelectAll selection={selected} />{title === "Example operators" && selection.selected.length > 0 && <Button size="sm" variant="outline" onClick={() => { selected.selectAll(false); selected.toggleGroup(selection.selected, true); }}>Use selected operators</Button>}
            {options.map(item => <label className={styles.choice} key={item.id}><SelectionCheckbox label={item.name} checked={selected.has(item.id)} onChange={checked => selected.toggle(item.id, checked)} />{item.name}</label>)}
          </fieldset>)}
          {[['start', 'Starts'], ['end', 'Ends'], ['breakStart', 'Break starts'], ['breakEnd', 'Break ends']].map(([key, label]) => <Field key={key} label={label}><input type="time" value={shiftDraft[key]} onChange={event => setShiftDraft(old => ({ ...old, [key]: event.target.value }))} /></Field>)}
        </div>
        <p className={styles.muted}>{draftOperators.selected.length} operators × {draftDays.selected.length} days. Only the sample grid changes. Real capacity and overlaps require backend validation.</p>
        {shiftConflict && <p role="alert" className={styles.relationshipError}>An example operator has an overlapping shift in another branch.</p>}
        {!shiftDraftValid(shiftDraft) && <p role="alert" className={styles.relationshipError}>Enter valid shift and break times.</p>}
        <div className={styles.actions}>
          <Button size="sm" variant="outline" onClick={() => setAssigning(false)}>Discard draft</Button>
          <Button size="sm" disabled={shiftConflict || !shiftDraftValid(shiftDraft) || !draftOperators.selected.length || !draftDays.selected.length} onClick={() => {
            setSchedule(old => ({ ...old, ...Object.fromEntries(draftOperators.selected.flatMap(operator => draftDays.selected.map(day => [`${branch}:${operator}:${day}`, { ...shiftDraft }])) ) }));
            setAssigning(false);
          }}>Apply to sample schedule</Button>
        </div>
      </Modal>}
    </>
  );
}
