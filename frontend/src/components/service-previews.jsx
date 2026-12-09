'use client';

import { rowActivationProps } from '@/lib/row-activation.mjs';

import { useState } from 'react';
import { Plus } from 'lucide-react';
import { Button, Field, Modal, Panel, StatusPill, TableWrap } from '@/components/ui';
import { BulkActions, SelectAll, SelectionCheckbox, useBulkSelection } from '@/components/bulk-selection';
import styles from './service-workspace.module.css';
import { ErrorAlert } from './error-toast';
import { advancedServiceErrors } from '@/lib/service-workspace.mjs';

import { usePreviewState } from '@/hooks/use-preview-state';
import { previewDiscount, sampleReviews, sampleStaff, sampleServices, SAMPLE_BRANCHES, DEFAULT_SAMPLE_PACKAGES, DEFAULT_SAMPLE_BONUS, catalogTotals, packageErrors, bonusErrors } from '@/lib/customer-preview.mjs';

const SAMPLE_SERVICES = sampleServices.map(row => ({ ...row, label: row.name, duration: row.minutes }));

function ChoiceGroup({ title, options, selection }) {
  return (
    <fieldset className={styles.picker}>
      <legend>{title}</legend>
      <div className={styles.pickerHeader}>
        <span className={styles.muted}>{selection.selected.length} selected</span>
        <SelectAll selection={selection} />
      </div>
      {options.map((option) => (
        <label className={styles.choice} key={option.id}>
          <SelectionCheckbox
            checked={selection.has(option.id)}
            onChange={(checked) => selection.toggle(option.id, checked)}
            label={`Select ${option.label}`}
          />
          <span>{option.label}</span>
        </label>
      ))}
    </fieldset>
  );
}

function PreviewLabel() {
  return <span className={styles.previewLabel}>Design preview · no live changes</span>;
}

function packageTotals(ids) {
  return SAMPLE_SERVICES.filter((row) => ids.includes(row.id)).reduce(
    (total, row) => ({ price: total.price + row.price, duration: total.duration + row.duration }),
    { price: 0, duration: 0 },
  );
}

function PackageEditor({ item, onClose, onApply, lockedBranch }) {
  const [name, setName] = useState(item?.name || '');
  const [discountType, setDiscountType] = useState(item?.discountType || 'fixed');
  const [discountValue, setDiscountValue] = useState(item?.discountValue ?? 0);
  const [validFrom, setValidFrom] = useState(item?.validFrom || '');
  const [validUntil, setValidUntil] = useState(item?.validUntil || '');
  const [highlight, setHighlight] = useState(item?.highlight || false);
  const [order, setOrder] = useState(item?.order ?? 1);
  const [active, setActive] = useState(item?.active !== false);
  const services = useBulkSelection(SAMPLE_SERVICES.map((row) => row.id), 'package-services', item?.services || []);
  const branches = useBulkSelection(SAMPLE_BRANCHES.map((row) => row.id), 'package-branches', item?.branches || (lockedBranch ? [lockedBranch] : []));
  const totals = packageTotals(services.selected);
  const pricing = previewDiscount(totals.price, discountType, discountValue);
  const datesValid = !validFrom || !validUntil || validFrom <= validUntil;
  const draft = { id: item?.id || 'new-sample', name: name.trim(), discountType, discountValue: Number(discountValue), validFrom, validUntil, order: Number(order), highlight, active, services: services.selected, branches: branches.selected };
  const errors = packageErrors(draft);

  return (
    <Modal open wide onClose={onClose} title={item ? 'Edit package · Preview' : 'Add package · Preview'}>
      <div className={styles.stack}>
        <PreviewLabel />
        <div className={styles.split}>
          <div className={styles.stack}>
            <Field label="Package name">
              <input value={name} onChange={(event) => setName(event.target.value)} />
            </Field>
            <Field label="Original individual total (BDT)"><input readOnly value={totals.price} /></Field>
            <Field label="Discount type"><select value={discountType} onChange={(event) => setDiscountType(event.target.value)}><option value="fixed">Fixed amount</option><option value="percentage">Percentage</option></select></Field>
            <Field label="Discount value"><input type="number" min="0" max={discountType === 'percentage' ? 100 : totals.price} value={discountValue} onChange={(event) => setDiscountValue(event.target.value)} /></Field>
            <Field label="Final price (BDT)"><input readOnly value={pricing?.total ?? 'Invalid discount'} /></Field>
            <Field label="Valid from"><input type="date" value={validFrom} onChange={(event) => setValidFrom(event.target.value)} /></Field>
            <Field label="Valid until"><input type="date" value={validUntil} min={validFrom || undefined} onChange={(event) => setValidUntil(event.target.value)} /></Field>
            <Field label="Display order" helper="Equal orders use package name, then ID."><input type="number" min="1" step="1" value={order} onChange={event => setOrder(event.target.value)} /></Field>
            <label className={styles.choice}><input type="checkbox" checked={highlight} onChange={(event) => setHighlight(event.target.checked)} /> Highlight package</label>
            <Field label="Availability">
              <select value={active ? 'available' : 'paused'} onChange={event => setActive(event.target.value === 'available')}>
                <option value="available">Available</option>
                <option value="paused">Paused</option>
              </select>
            </Field>
          </div>
          <div className={styles.stack}>
            <ChoiceGroup title="Included services" options={SAMPLE_SERVICES} selection={services} />
            <ChoiceGroup title="Applicable branches" options={SAMPLE_BRANCHES} selection={branches} />
          </div>
        </div>
        <div className={styles.summary}>
          Individual total: ৳{totals.price} · Duration: {totals.duration} min · Savings: {pricing ? `৳${pricing.discount.toFixed(2)} (${pricing.percent.toFixed(1)}%)` : '—'}
        </div>
        {!pricing && <ErrorAlert>Enter a valid non-negative discount; percentage must not exceed 100.</ErrorAlert>}
        {!datesValid && <ErrorAlert>Validity end must not precede start.</ErrorAlert>}
        {errors.map(error => <p className={styles.relationshipError} role="alert" key={error}>{error}</p>)}
        <p className={styles.muted}>Apply changes only to the shared synthetic catalog in this tab. Live package pricing and persistence require backend contracts.</p>
        <div className={styles.actions}>
          <Button className="preview-close" type="button" variant="outline" onClick={onClose}>Discard draft</Button>
          <Button size="sm" disabled={errors.length > 0 || String(discountValue).trim() === ''} onClick={() => onApply({ ...draft, id: item?.id || `sample-${Date.now()}` })}>Apply to preview</Button>
        </div>
      </div>
    </Modal>
  );
}

export function BonusPreview({ canEdit }) {
  const [applied, setApplied] = usePreviewState('synthetic-bonus', DEFAULT_SAMPLE_BONUS);
  const [draft, setDraft] = useState(applied);
  const [revision, setRevision] = useState(0);
  const services = useBulkSelection(SAMPLE_SERVICES.map((row) => row.id), 'bonus-services', applied.services);
  const branches = useBulkSelection(SAMPLE_BRANCHES.map((row) => row.id), 'bonus-branches', applied.branches);
  const set = (key, value) => setDraft(old => ({ ...old, [key]: value }));
  const config = { ...draft, services: services.selected, branches: branches.selected };
  const errors = bonusErrors(config);
  function reset() {
    setDraft(DEFAULT_SAMPLE_BONUS);
    services.selectAll(true);
    branches.selectAll(true);
  }
  return (
    <div className={styles.stack}>
      <PreviewLabel />
      {canEdit && (
        <>
          <div className={styles.split}>
            <div className={styles.stack}>
              <label className={styles.choice}><input type="checkbox" checked={draft.enabled} onChange={event => set('enabled', event.target.checked)} /> Enable first-time bonus (preview)</label>
              <Field label="First-time customer bonus type">
                <select value={draft.type} onChange={event => set('type', event.target.value)}><option value="percentage">Percentage</option><option value="fixed">Fixed amount</option></select>
              </Field>
              <Field label="Bonus value"><input type="number" min="0" max={draft.type === 'percentage' ? 100 : undefined} value={draft.value} onChange={event => set('value', event.target.value)} /></Field>
              <Field label="Minimum visit value (BDT)"><input type="number" min="0" value={draft.minimum} onChange={event => set('minimum', event.target.value)} /></Field>
              <Field label="Valid from"><input type="date" value={draft.from} onChange={event => set('from', event.target.value)} /></Field>
              <Field label="Valid until"><input type="date" value={draft.until} onChange={event => set('until', event.target.value)} /></Field>
              <Field label="Stacking policy"><select value={String(draft.stacking)} onChange={event => set('stacking', event.target.value === 'true')}><option value="false">Do not combine offers</option><option value="true">Combine eligible offers</option></select></Field>
            </div>
            <div className={styles.stack}>
              <ChoiceGroup title="Applicable services" options={SAMPLE_SERVICES} selection={services} />
              <ChoiceGroup title="Applicable branches" options={SAMPLE_BRANCHES} selection={branches} />
            </div>
          </div>
          {errors.map(error => <p key={error} role="alert" className={styles.relationshipError}>{error}</p>)}
          <div className={styles.actions}>
            <Button size="sm" variant="outline" onClick={reset}>Reset draft</Button>
            <Button size="sm" disabled={errors.length > 0} onClick={() => { setApplied(config); setRevision(value => value + 1); }}>Apply to preview</Button>
          </div>
          <p role="status" className={styles.muted}>Applied sample: {applied.enabled ? `${applied.value} ${applied.type} · minimum ৳${applied.minimum}` : 'Disabled'}{revision > 0 ? ' · local preview updated' : ''}. No real bonus issued. OTP recognition and offer validation require backend support.</p>
        </>
      )}
      <Panel title="Verified reviews · Example">
        <div className={styles.summary}>Sample average {(sampleReviews.reduce((sum, review) => sum + review.rating, 0) / sampleReviews.length).toFixed(1)} / 5 · {sampleReviews.length} completed-visit verified reviews</div>
        {[5, 4, 3, 2, 1].map((star) => <div key={star} className={styles.pickerHeader}><span>{star} stars</span><strong>{sampleReviews.filter(review => review.rating === star).length}</strong></div>)}
        <TableWrap>
          <thead><tr><th>Service</th><th className="numeric-cell">Rating</th><th>Verification</th></tr></thead>
          <tbody>
            {sampleServices.map(service => {
              const reviews = sampleReviews.filter(review => review.service === service.id);
              return <tr key={service.id}><td>{service.name}</td><td className="numeric-cell">{reviews.length ? `${(reviews.reduce((sum, review) => sum + review.rating, 0) / reviews.length).toFixed(1)} / 5 · ${reviews.length}` : '—'}</td><td>Example completed visits</td></tr>;
            })}
          </tbody>
        </TableWrap>
        <TableWrap>
          <thead><tr><th>Staff</th><th className="numeric-cell">Rating</th><th>Feedback / status</th></tr></thead>
          <tbody>
            {sampleStaff.map(staff => <tr key={staff.id}><td>{staff.name}</td><td className="numeric-cell">{staff.reviews ? `${staff.rating} / 5 · ${staff.reviews}` : '—'}</td><td>{staff.reviews ? 'Completed-visit verified samples' : 'New staff · no ratings'}</td></tr>)}
          </tbody>
        </TableWrap>
        <p className={styles.muted}>Moderation example: visible verified feedback / pending review. No review is stored or published.</p>
      </Panel>
    </div>
  );
}

export default function ServicePreviews({ canEdit, branchContext = null }) {
  const lockedBranch = branchContext ? SAMPLE_BRANCHES.find(row => row.label.toLowerCase() === branchContext.toLowerCase())?.id || 'unmatched' : null;
  const [branch, setBranch] = useState(lockedBranch || '');
  const [packages, setPackages] = usePreviewState('synthetic-catalog', DEFAULT_SAMPLE_PACKAGES);
  const [status, setStatus] = useState('');
  const [editor, setEditor] = useState(null);
  const [bulk, setBulk] = useState(false);
  const rows = packages.filter((row) =>
    (!branch || row.branches.includes(branch)) &&
    (!status || row.active === (status === 'active')),
  ).sort((a, b) => Number(b.highlight) - Number(a.highlight) || Number(a.order) - Number(b.order) || a.name.localeCompare(b.name) || a.id.localeCompare(b.id));
  const selection = useBulkSelection(canEdit ? rows.map((row) => row.id) : [], JSON.stringify([branch, status]));

  return (
    <div className={styles.stack}>
      <div className={styles.toolbar}>
        <div className={styles.actions}>
          <strong>Packages & offers</strong>
          <PreviewLabel />
        </div>
        <div className={styles.actions}>
          <select aria-label="Example branch" disabled={Boolean(lockedBranch)} value={branch} onChange={(event) => setBranch(event.target.value)}>
            <option value="">All sample branches</option>
            {lockedBranch === 'unmatched' && <option value="unmatched">No matching sample branch</option>}
            {SAMPLE_BRANCHES.map((row) => <option key={row.id} value={row.id}>{row.label}</option>)}
          </select>
          <select aria-label="Package status" value={status} onChange={(event) => setStatus(event.target.value)}>
            <option value="">All statuses</option><option value="active">Available</option><option value="paused">Paused</option>
          </select>
          {canEdit && lockedBranch !== 'unmatched' && <Button type="button" size="sm" icon={Plus} onClick={() => setEditor('new')}>Add package</Button>}
        </div>
      </div>
      <TableWrap>
        <thead><tr>
          {canEdit && <th className={styles.selectionCell}><SelectionCheckbox checked={selection.all} mixed={selection.mixed} disabled={!selection.total} onChange={selection.selectAll} label="Select all packages" /></th>}
          <th>Package</th><th>Included services</th><th>Branches</th><th className="numeric-cell">Price</th><th className="numeric-cell">Duration</th><th>Availability</th>{canEdit && (
            <th className="bulk-action-cell" data-column-label="Actions">
              {selection.selected.length ? (
                <BulkActions selection={selection} actions={[
                  { label: 'Bulk action · Preview', onSelect: () => setBulk(true) },
                ]} />
              ) : 'Actions'}
            </th>
          )}
        </tr></thead>
        <tbody>
          {rows.map((row) => (
            <tr
              key={row.id}
              className={selection.has(row.id) ? styles.selectedRow : undefined}
              {...rowActivationProps(canEdit ? () => setEditor(row) : null, `Edit ${row.name}`)}
            >
              {canEdit && <td><SelectionCheckbox checked={selection.has(row.id)} onChange={(checked) => selection.toggle(row.id, checked)} label={`Select ${row.name}`} /></td>}
              <td className="cell-main">{row.name}{row.highlight && <small className="cell-sub">Featured · sample</small>}</td>
              <td>{SAMPLE_SERVICES.filter((item) => row.services.includes(item.id)).map((item) => item.label).join(' · ')}</td>
              <td>{row.branches.length === SAMPLE_BRANCHES.length ? 'All sample branches' : SAMPLE_BRANCHES.filter((item) => row.branches.includes(item.id)).map((item) => item.label).join(', ')}</td>
              <td className="numeric-cell">৳{previewDiscount(catalogTotals(row.services).price, row.discountType, row.discountValue)?.total?.toLocaleString('en-BD') ?? '—'}</td>
              <td className="numeric-cell">{packageTotals(row.services).duration} min</td>
              <td><StatusPill status={row.active ? 'ACTIVE' : 'INACTIVE'}>{row.active ? 'Available' : 'Paused'}</StatusPill></td>
              {canEdit && <td><Button type="button" size="sm" variant="outline" onClick={() => setEditor(row)}>Edit</Button></td>}
            </tr>
          ))}
        </tbody>
      </TableWrap>
      <p className={styles.muted}>Showing {rows.length} example packages</p>
      <div className={styles.summary}>Pricing policy: existing visits retain their confirmed price. Packages remain separate from master services.</div>
      {canEdit && editor && <PackageEditor item={editor === 'new' ? null : editor} lockedBranch={lockedBranch} onClose={() => setEditor(null)} onApply={item => {
        setPackages(old => [...old.filter(row => row.id !== item.id), item]);
        setEditor(null);
      }} />}
      {canEdit && !lockedBranch && <Button size="sm" variant="outline" onClick={() => { setPackages(DEFAULT_SAMPLE_PACKAGES); selection.clear(); }}>Reset sample catalog</Button>}
      {canEdit && bulk && <Modal open onClose={() => setBulk(false)} title="Package bulk actions · Preview">
        <p>{selection.selected.length} illustrative packages selected. No live records are affected.</p>
        <Button className="preview-close" type="button" variant="outline" onClick={() => setBulk(false)}>Close preview</Button>
      </Modal>}
    </div>
  );
}

const SERVICE_PREVIEW_DEFAULTS = Object.freeze({
  category: '', subcategory: '', price: '', duration: '', capacity: '',
  mode: 'Walk-in only', opens: '09:00', closes: '20:00', noShow: '',
  instructions: '', documents: '', skills: '', resources: '', pause: false, preferredStaff: true,
});

export function ServiceAdvancedPreview({ branchName, businessId, serviceId, branchId, canEdit = false }) {
  const [global, setGlobal] = usePreviewState(`advanced-service:${businessId}:${serviceId}`, SERVICE_PREVIEW_DEFAULTS);
  const [local, setLocal] = usePreviewState(`advanced-service:${businessId}:${serviceId}:${branchId || 'global'}`, null);
  const [scope, setScope] = useState(branchId && local ? 'Branch override' : 'Global defaults');
  const effective = branchId && scope === 'Branch override' ? local || global : global;
  const [draft, setDraft] = useState(effective);
  const [message, setMessage] = useState('');
  const change = (key, value) => { setDraft(old => ({ ...old, [key]: value })); setMessage(''); };
  const errors = advancedServiceErrors(draft);
  const editable = canEdit && (!branchId || scope === 'Branch override');
  function apply(event) {
    event.preventDefault();
    if (!editable || errors.length) return;
    if (branchId) setLocal(draft); else setGlobal(draft);
    setMessage('Applied to local preview only. No live configuration changed.');
  }
  return (
    <div className={styles.stack}>
      <PreviewLabel />
      <p className={styles.muted}>Scope: {branchName || 'Business'} · synthetic draft only.</p>
      {branchId && <Field label="Configuration source"><select disabled={!canEdit} value={scope} onChange={event => { const next = event.target.value; setScope(next); setDraft(next === 'Branch override' ? local || global : global); setMessage(''); }}><option>Global defaults</option><option>Branch override</option></select></Field>}
      <form onSubmit={apply}>
        <fieldset disabled={!editable} className={styles.stack}>
          <div className={styles.split}>
            {[["category", "Category"], ["subcategory", "Subcategory"], ["price", "Price (BDT)"], ["duration", "Duration (minutes)"], ["capacity", "Queue capacity"], ["noShow", "No-show rule (minutes)"], ["documents", "Required documents"], ["skills", "Staff skills"], ["resources", "Required resources"]].map(([key, label]) => <Field key={key} label={label}><input name={key} type={['price','duration','capacity','noShow'].includes(key) ? 'number' : 'text'} value={draft[key]} onChange={event => change(key, event.target.value)} /></Field>)}
            <Field label="Booking mode"><select name="mode" value={draft.mode} onChange={event => change('mode', event.target.value)}>{['Walk-in only','Appointment only','Hybrid'].map(value => <option key={value}>{value}</option>)}</select></Field>
            <Field label="Service opens"><input type="time" value={draft.opens} onChange={event => change('opens', event.target.value)} /></Field>
            <Field label="Service closes"><input type="time" value={draft.closes} onChange={event => change('closes', event.target.value)} /></Field>
            <Field label="Customer instructions"><textarea value={draft.instructions} onChange={event => change('instructions', event.target.value)} /></Field>
          </div>
          <label className={styles.choice}><input type="checkbox" checked={draft.pause} onChange={event => change('pause', event.target.checked)} /> Pause new admission (sample)</label>
          <label className={styles.choice}><input type="checkbox" checked={draft.preferredStaff} onChange={event => change('preferredStaff', event.target.checked)} /> Allow preferred staff (sample)</label>
          {errors.map(error => <p key={error} role="alert" className={styles.relationshipError}>{error}</p>)}
          <div className={styles.actions}>
            <Button type="button" size="sm" variant="outline" onClick={() => setDraft(effective)}>Reset draft</Button>
            <Button type="submit" size="sm" disabled={errors.length > 0}>Apply to preview</Button>
          </div>
        </fieldset>
      </form>
      {branchId && canEdit && local && <Button size="sm" variant="outline" onClick={() => { setLocal(null); setScope('Global defaults'); setDraft(global); setMessage('Branch preview override removed.'); }}>Use global default</Button>}
      {message && <p role="status" className={styles.summary}>{message}</p>}
      <p className={styles.muted}>These illustrative fields are local preview only and are not included in the existing service save payload.</p>
    </div>
  );
}
