'use client';

import { ErrorAlert } from '@/components/error-toast';
import { useState } from 'react';
import { usePreviewState } from '@/hooks/use-preview-state';
import { SAMPLE_BUSINESS_DEFAULTS } from '@/lib/branch-policy.mjs';
import { Button, Field, Notice, Panel } from '@/components/ui';
import { useWorkspace } from '@/components/auth-context';
import { SelectAll, SelectionCheckbox, useBulkSelection } from './bulk-selection';
import styles from './analytics-workspace.module.css';
const TABS = ['General & branding', 'Operating defaults', 'Customer payment', 'Feature availability', 'Audit history'];
const FEATURES = ['Appointments', 'Packages & offers', 'Preferred staff', 'Remote joining', 'Customer feedback'];
const DEFAULTS = {
  brand: '',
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
  const [draft, setDraft] = useState(DEFAULTS);
  const [sharedDefaults, setSharedDefaults] = usePreviewState(`business-defaults:${business?.id}`, SAMPLE_BUSINESS_DEFAULTS);
  const [savedLocal, setSaved] = useState(DEFAULTS);
  const saved = { ...savedLocal, ...sharedDefaults };
  const [message, setMessage] = useState('');
  const [history, setHistory] = useState([]);
  const [syncGroups, setSyncGroups] = useState(['hours', 'timeout']);
  const [syncReview, setSyncReview] = useState(false);
  const authorized = branches.filter(branch => canAccessBranch(branch.id));
  const selection = useBulkSelection(authorized.map(branch => branch.id), `${business?.id}:${branchAccessKey}`);
  const allowed = role === 'OWNER' && can('overview', 'view') && access?.source === 'backend' && String(access.businessId) === String(business?.id);
  const set = (key, value) => setDraft(old => ({
    ...old,
    [key]: value
  }));
  const invalidHours = !draft.hours || !draft.closes || draft.hours >= draft.closes || !Number.isInteger(Number(draft.timeout)) || Number(draft.timeout) <= 0;
  function save() {
    if (!allowed || tab === 'Operating defaults' && invalidHours) return;
    const keys = tab === 'Customer payment' ? ['payment'] : tab === 'General & branding' ? ['brand'] : tab === 'Operating defaults' ? ['hours', 'closes', 'timeout'] : ['features'];
    if (tab === 'Operating defaults') setSharedDefaults({ hours: draft.hours, closes: draft.closes, timeout: draft.timeout });
    setSaved(old => ({
      ...old,
      ...Object.fromEntries(keys.map(key => [key, draft[key]]))
    }));
    setHistory(old => [{
      id: old.length + 1,
      section: tab,
      scope: tab === 'Operating defaults' ? `${selection.selected.length} selected branches (preview)` : 'Business-wide (preview)'
    }, ...old]);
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
        {tab === 'General & branding' && <Field label="Sample display name">
          <input
            value={draft.brand}
            maxLength={100}
            placeholder="Example display name"
            onChange={event => set('brand', event.target.value)}
          />
        </Field>}
        {tab === 'Operating defaults' && <>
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
          {invalidHours && <ErrorAlert>Enter valid same-day hours and a positive whole-minute timeout.</ErrorAlert>}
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
            <p className={styles.muted}>{selection.selected.length} selected. Review targets are illustrative; saving changes the shared sample default for this business only. Branch override flags remain unchanged.</p>
          </fieldset>
          <fieldset className={styles.filterGroup}>
            <legend>Central configuration sync · Preview only</legend>
            {[['hours', 'Operating hours'], ['timeout', 'No-show timeout']].map(([key, label]) => (
              <label key={key}>
                <input type="checkbox" checked={syncGroups.includes(key)} onChange={(event) => {
                  setSyncGroups((old) => event.target.checked ? [...new Set([...old, key])] : old.filter((item) => item !== key));
                  setSyncReview(false);
                }} />{label}
              </label>
            ))}
            <Button size="sm" variant="outline" disabled={invalidHours || !selection.selected.length || !syncGroups.length} onClick={() => setSyncReview(true)}>Review sync impact</Button>
            {syncReview && <div className={styles.tableRegion}>
              {authorized.map((branch) => <div className={styles.row} key={branch.id}>
                <span>{branch.name}</span>
                <span>{!selection.has(branch.id) ? 'Skipped · not selected' : `Current: unknown · Proposed: ${syncGroups.map((key) => key === 'hours' ? `${draft.hours}–${draft.closes}` : `${draft.timeout} min`).join(' / ')} · Override/conflict check required`}</span>
              </div>)}
              <p className={styles.muted}>All selected targets require backend validation. Nothing is synced or persisted.</p>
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
          <p className={styles.muted}>Session-only preview actions, not a real audit log.</p>
          {history.length ? history.map(entry => <div key={entry.id} className={styles.row}>
            <strong>
              {entry.section}
            </strong>
            <span>
              {entry.scope}
            </span>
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
          >Save preview</Button>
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
