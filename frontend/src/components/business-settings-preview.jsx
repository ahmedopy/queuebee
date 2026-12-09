'use client';

import { ErrorAlert } from '@/components/error-toast';
import { useState } from 'react';
import { usePreviewState } from '@/hooks/use-preview-state';
import { SAMPLE_BUSINESS_DEFAULTS, BRANCH_POLICY_KEYS, branchSyncReview, applyBranchSync, settingsChanges } from '@/lib/branch-policy.mjs';
import { Button, Field, Notice, Panel } from '@/components/ui';
import { useWorkspace } from '@/components/auth-context';
import { SelectAll, SelectionCheckbox, useBulkSelection } from './bulk-selection';
import styles from './analytics-workspace.module.css';
const TABS = ['General & branding', 'Operating defaults', 'Customer payment', 'Feature availability', 'Audit history'];
const FEATURES = ['Appointments', 'Packages & offers', 'Preferred staff', 'Remote joining', 'Customer feedback'];
const DEFAULTS = {
  ...SAMPLE_BUSINESS_DEFAULTS,
  brand: '',
  description: '',
  instructions: '',
  hours: '09:00',
  closes: '20:00',
  timeout: '5',
  payment: 'before',
  features: []
};
const PAYMENT = {
  before: 'Before service',
  after: 'After service'
};
export default function BusinessSettingsPreview({
  branches,
  onBack
}) {
  const {
    business,
    role,
    can,
    canAccessBranch,
    access,
    branchAccessKey
  } = useWorkspace();
  const [tab, setTab] = useState('Customer payment');
  
  const [sharedDefaults, setSharedDefaults] = usePreviewState(`business-defaults:${business?.id}`, SAMPLE_BUSINESS_DEFAULTS);
  const [branchDrafts, setBranchDrafts] = usePreviewState(`branch-defaults:${business?.id}`, {});
  const [savedLocal, setSaved] = usePreviewState(`business-settings:${business?.id}`, DEFAULTS);
  const saved = { ...DEFAULTS, ...savedLocal, ...sharedDefaults };
  const [draft, setDraft] = useState(saved);

  const [message, setMessage] = useState('');
  const [history, setHistory] = usePreviewState(`settings-audit:${business?.id}`, []);
  const [syncGroups, setSyncGroups] = useState(['hours', 'timeout']);
  const [syncReview, setSyncReview] = useState(null);
  const authorized = branches.filter(branch => canAccessBranch(branch.id));
  const selection = useBulkSelection(authorized.map(branch => branch.id), `${business?.id}:${branchAccessKey}`);
  const allowed = role === 'OWNER' && can('overview', 'view') && access?.source === 'backend' && String(access.businessId) === String(business?.id);
  const set = (key, value) => setDraft(old => ({
    ...old,
    [key]: value
  }));
  const syncRows = branchSyncReview(authorized, selection.selected, syncGroups, sharedDefaults, draft, branchDrafts);
  const businessImpact = branchSyncReview(authorized, authorized.map(branch => branch.id), ['hours', ...BRANCH_POLICY_KEYS], sharedDefaults, draft, branchDrafts);
  const inheritedChanges = businessImpact.filter(row => row.state.startsWith('Eligible') && JSON.stringify(row.before) !== JSON.stringify(row.after));
  const reviewKey = JSON.stringify([syncRows, selection.selected, syncGroups]);
  const reviewed = syncReview === reviewKey;
  const audit = (section, scope, changes) => {
    if (changes.length) setHistory(old => [{ id: (old[0]?.id || 0) + 1, section, scope, changes }, ...old]);
  };
  function applySync() {
    if (!allowed || invalidHours || !reviewed) return;
    const result = applyBranchSync(authorized, selection.selected, syncGroups, sharedDefaults, draft, branchDrafts);
    setBranchDrafts(result.drafts);
    audit('Selected branch synchronization', 'Selected authorized branches only', result.changes);
    setSyncReview(null);
    setMessage(`${result.changes.length} local branch setting changes. Business defaults unchanged.`);
  }
  const invalidHours = [draft.capacity, draft.distance, draft.arrival, draft.remoteLimit].some(value => !Number.isFinite(Number(value)) || Number(value) <= 0) || !draft.hours || !draft.closes || draft.hours >= draft.closes || !Number.isInteger(Number(draft.timeout)) || Number(draft.timeout) <= 0;
  function save() {
    if (!allowed || tab === 'Operating defaults' && invalidHours) return;
    const keys = tab === 'Customer payment' ? ['payment'] : tab === 'General & branding' ? ['brand', 'description', 'instructions'] : tab === 'Operating defaults' ? ['hours', 'closes', ...BRANCH_POLICY_KEYS] : ['features'];
    if (tab === 'Operating defaults') setSharedDefaults(Object.fromEntries(['hours', 'closes', ...BRANCH_POLICY_KEYS].map(key => [key, draft[key]])));
    setSaved(old => ({
      ...old,
      ...Object.fromEntries(keys.map(key => [key, draft[key]]))
    }));
    audit(tab, 'Business-wide (preview)', [...settingsChanges(saved, draft, keys), ...(tab === 'Operating defaults' ? inheritedChanges : [])]);
    setSyncReview(null);
    setMessage('Preview updated for this session only. No live setting changed.');
  }
  if (!allowed) return <Notice tone="error">Business settings are available only to the authorized business owner.</Notice>;
  return <section aria-label="Business settings preview">
    <div className={styles.toolbar}>
      <div className={styles.actions}>
        <h2>Business settings</h2>
        <span className={styles.preview}>Design preview · Owner only</span>
      </div>
      <Button size="sm" variant="outline" onClick={onBack}>Back to overview</Button>
    </div>
    <div className={styles.tabs} aria-label="Business settings sections">
      {TABS.map(item => <button
        type="button"
        key={item}
        className={`${styles.tab} ${tab === item ? styles.activeTab : ''}`}
        aria-pressed={tab === item}
        onClick={() => {
        setTab(item);
        setDraft(saved);
        setMessage('');
      }}
      >
        {item}
      </button>)}
    </div>
    <p className={styles.muted}>Illustrative defaults for {business?.name}. Live settings are not supplied by the backend. Changes are local preview configuration only; no live setting is persisted.</p>
    <div className={styles.grid}>
      <Panel title={tab === 'Customer payment' ? 'Customer payment timing' : tab}>
        {tab === 'Customer payment' && <fieldset className={styles.filterGroup}>
          <legend>When should customers pay?</legend>
          {Object.entries(PAYMENT).map(([key, label]) => <label
            key={key}
            className={`${styles.option} ${draft.payment === key ? styles.optionSelected : ''}`}
          >
            <input
              type="radio"
              name="preview-payment"
              value={key}
              checked={draft.payment === key}
              onChange={() => set('payment', key)}
            />
            <span>
              <strong>Payment {label.toLowerCase()}</strong>
              <span className={styles.muted}>Show payment stage {key === 'before' ? 'before service begins.' : 'after service is completed.'}</span>
            </span>
          </label>)}
        </fieldset>}
        {tab === 'General & branding' && <><Field label="Sample display name">
          <input
            value={draft.brand}
            maxLength={100}
            placeholder="Example display name"
            onChange={event => set('brand', event.target.value)}
          />
        </Field>
          <Field label="Sample business description"><textarea value={draft.description || ''} maxLength={300} onChange={event => set('description', event.target.value)} /></Field>
          <Field label="Sample customer instructions"><textarea value={draft.instructions || ''} maxLength={300} onChange={event => set('instructions', event.target.value)} /></Field>
        </>}
        {tab === 'Operating defaults'  && <>
          <div className={styles.filterLine}>
            <Field label="Opens">
              <input type="time" value={draft.hours} onChange={event => set('hours', event.target.value)} />
            </Field>
            <Field label="Closes">
              <input type="time" value={draft.closes} onChange={event => set('closes', event.target.value)} />
            </Field>
            <Field label="No-show (min)">
              <input
                type="number"
                min="1"
                step="1"
                value={draft.timeout}
                onChange={event => set('timeout', event.target.value)}
              />
            </Field>
          </div>
          <div className={styles.filterLine}>
            {[["capacity", "Queue capacity"], ["distance", "Remote distance (km)"], ["arrival", "Arrival allowance (min)"], ["remoteLimit", "Remote queue limit"]].map(([key, label]) => <Field key={key} label={label}><input type="number" min="1" value={draft[key]} onChange={event => set(key, event.target.value)} /></Field>)}
            <Field label="Timezone"><select value={draft.timezone} onChange={event => set('timezone', event.target.value)}>{['Asia/Dhaka', 'UTC', 'Asia/Kuala_Lumpur'].map(value => <option key={value}>{value}</option>)}</select></Field>
            <Field label="Directory visibility"><select value={draft.visibility} onChange={event => set('visibility', event.target.value)}><option value="public">Public</option><option value="link">Link only</option><option value="hidden">Hidden</option></select></Field>
            <Field label="Closing policy"><select value={draft.closing} onChange={event => set('closing', event.target.value)}><option value="finish">Finish existing visits</option><option value="review">Review remaining visits</option></select></Field>
            <label><input type="checkbox" checked={draft.remote} onChange={event => set('remote', event.target.checked)} /> Remote joining (sample)</label>
          </div>
          {invalidHours && <ErrorAlert>Enter valid same-day hours and a positive whole-minute timeout.</ErrorAlert>}
          <details><summary>Business-wide default impact · {inheritedChanges.length} inherited setting changes</summary>
            <p className={styles.muted}>Saving defaults affects every inheriting branch, independently of the selection below. Explicit overrides remain untouched.</p>
            {inheritedChanges.map(row => <div key={`${row.branchId}:${row.group}`} className={styles.row}><span>{authorized.find(branch => String(branch.id) === row.branchId)?.name} · {row.group}</span><span>{JSON.stringify(row.before)} → {JSON.stringify(row.after)}</span></div>)}
          </details>
          <fieldset className={styles.filterGroup}>
            <legend>Preview target branches</legend>
            <SelectAll selection={selection} label="Select all authorized branches" />
            {authorized.map(branch => <label key={branch.id}>
              <SelectionCheckbox
                label={`Select ${branch.name}`}
                checked={selection.has(branch.id)}
                onChange={checked => selection.toggle(branch.id, checked)}
              />
              {branch.name}
            </label>)}
            <p className={styles.muted}>{selection.selected.length} selected. Selected-branch sync is separate from saving business-wide defaults. Existing explicit overrides are skipped; changed selected settings become local overrides.</p>
          </fieldset>
          <fieldset className={styles.filterGroup}>
            <legend>Central configuration sync · Preview only</legend>
            {[['hours', 'Operating hours'], ...BRANCH_POLICY_KEYS.map(key => [key, key])].map(([key, label]) => (
              <label key={key}>
                <input type="checkbox" checked={syncGroups.includes(key)} onChange={(event) => {
                  setSyncGroups((old) => event.target.checked ? [...new Set([...old, key])] : old.filter((item) => item !== key));
                  setSyncReview(false);
                }} />{label}
              </label>
            ))}
            <Button size="sm" variant="outline" disabled={invalidHours || !selection.selected.length || !syncGroups.length} onClick={() => setSyncReview(reviewKey)}>Review sync impact</Button>
            {reviewed && <div className={styles.tableRegion}>
              {syncRows.map(row => <div className={styles.row} key={`${row.branchId}:${row.group}`}>
                <span>{authorized.find(branch => String(branch.id) === row.branchId)?.name} · {row.group}</span>
                <span>{row.state} · Current: {row.group === 'hours' ? row.before?.map(day => `${day.day.slice(0,3)} ${day.open ? `${day.from}–${day.to}` : 'closed'}`).join(', ') || 'Unknown' : String(row.before ?? 'Unknown')} · Proposed: {row.state.startsWith('Skipped') ? 'Unchanged' : row.group === 'hours' ? `${draft.hours}–${draft.closes}` : String(row.after)}</span>
              </div>)}
              <p className={styles.muted}>Apply only eligible selected targets to the local preview. Existing overrides and unselected branches remain unchanged.</p>
              <Button size="sm" onClick={applySync}>Apply selected sync to preview</Button>
            </div>}
          </fieldset>
        </>}
        {tab === 'Feature availability' && <fieldset className={styles.filterGroup}>
          <legend>Illustrative feature controls</legend>
          <SelectAll
            selection={{
            all: draft.features.length === FEATURES.length,
            mixed: draft.features.length > 0 && draft.features.length < FEATURES.length,
            total: FEATURES.length,
            selectAll: checked => set('features', checked ? [...FEATURES] : [])
          }}
            label="Select all sample features"
          />
          {FEATURES.map(feature => <label key={feature}>
            <SelectionCheckbox
              label={feature}
              checked={draft.features.includes(feature)}
              onChange={checked => set('features', checked ? [...draft.features, feature] : draft.features.filter(item => item !== feature))}
            />
            {feature}
          </label>)}
          <p className={styles.muted}>These are not subscription entitlements or live feature switches.</p>
        </fieldset>}
        {tab === 'Audit history' && <>
          <p className={styles.muted}>Local session preview actions with before/after values, not a real audit log.</p>
          {history.length ? history.map(entry => <div key={entry.id} className={styles.row}>
            <strong>
              {entry.section}
            </strong>
            <span>
              {entry.scope}
            </span>
            <div>{entry.changes?.map((change, index) => <p key={index}>{change.branchId ? `Branch ${change.branchId} · ` : ''}{change.group}: {JSON.stringify(change.before)} → {JSON.stringify(change.after)}</p>)}</div>
          </div>) : <p>No preview changes yet.</p>}
        </>}
        {tab !== 'Audit history' && <div className="form-actions">
          <Button
            size="sm"
            variant="outline"
            onClick={() => {
            setDraft(saved);
            setMessage('Unsaved preview changes reset.');
          }}
          >Cancel</Button>
          <Button
            size="sm"
            disabled={tab === 'Operating defaults' && (invalidHours)}
            onClick={save}
          >{tab === 'Operating defaults' ? 'Save business-wide defaults (preview)' : 'Save preview'}</Button>
        </div>}
        {message && <p role="status" className={styles.muted}>
          {message}
        </p>}
      </Panel>
      <Panel title={tab === 'Customer payment' ? 'Policy scope' : 'Preview scope'}>
        {tab === 'Customer payment' && <>
          <div className={styles.row}>
            <span>Sample saved policy</span>
            <strong>
              {PAYMENT[saved.payment]}
            </strong>
          </div>
          <div className={styles.row}>
            <span>Applies to</span>
            <strong>Entire business · all branches</strong>
          </div>
          <Notice>Branches cannot override payment timing. Payment methods, collection, refunds and confirmed visit policy require backend/product decisions. No payment gateway is connected.</Notice>
        </>}
        {tab !== 'Customer payment' && <Notice>Settings and audit data are examples only. Existing account, subscription, branch records and permissions remain unchanged.</Notice>}
      </Panel>
    </div>
  </section>;
}
