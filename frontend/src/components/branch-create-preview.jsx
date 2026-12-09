'use client';

import { ErrorAlert, toastError } from '@/components/error-toast';
import { useRef, useState } from 'react';
import { Button, Field, Modal, Pagination, TableWrap } from '@/components/ui';
import { BulkActions, SelectAll, SelectionCheckbox, useBulkSelection } from './bulk-selection';
import { IMPORT_ENTITIES, validateImportRows, validateStagedImport } from '@/lib/branch-policy.mjs';
import styles from './branch-policy.module.css';
const CLONE_OPTIONS = ['Branch operating hours and holidays', 'Service offerings and settings', 'Counter definitions and eligibility', 'Capacity and admission defaults', 'Branding and visibility settings'];
const PAGE_SIZE = 10;
export default function BranchCreatePreview({
  mode,
  branches,
  onClose
}) {
  const [entity, setEntity] = useState('Branches');
  const [text, setText] = useState('name,slug,address\nNew branch,new-branch,"Road 1, Dhaka"');
  const [records, setRecords] = useState([]);
  const [staged, setStaged] = useState({});
  const stagedReview = validateStagedImport(staged, { branches });
  const [error, setError] = useState('');
  const [revision, setRevision] = useState(0);
  const fileGeneration = useRef(0);
  const [readingFile, setReadingFile] = useState(false);
  const [page, setPage] = useState(1);
  const [source, setSource] = useState('');
  const [name, setName] = useState('');
  const [slug, setSlug] = useState('');
  const [review, setReview] = useState(false);
  const [template, setTemplate] = useState('salon');
  const [identity, setIdentity] = useState({ Timezone: 'Asia/Dhaka', 'Directory visibility': 'Public', Branding: 'Inherit business branding', 'Branch manager': 'Not assigned' });
  const setIdentityField = (key, value) => { setIdentity(old => ({ ...old, [key]: value })); setReview(false); };
  const coordinateValid = [['Latitude', 90], ['Longitude', 180]].every(([key, max]) => !identity[key] || (Number.isFinite(Number(identity[key])) && Math.abs(Number(identity[key])) <= max));
  const valid = records.filter(row => row.errors.length === 0);
  const imported = useBulkSelection(valid.map(row => row.id), String(revision));
  const clone = useBulkSelection(source && branches.some(row => String(row.id) === source) ? CLONE_OPTIONS : [], source);
  const visible = records.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE);
  const pageIds = visible.filter(row => !row.errors.length).map(row => row.id);
  const pageSelected = pageIds.filter(imported.has).length;
  const slugValid = /^[a-z0-9-]+$/.test(slug) && !branches.some(row => String(row.slug || '').toLowerCase() === slug.toLowerCase());
  function inspect() {
    setError('');
    setReview(false);
    setRecords([]);
    setPage(1);
    setRevision(old => old + 1);
    try {
      const parsed = validateImportRows(entity, text, { branches });
      setRecords(parsed);
      const invalidCount = parsed.filter((row) => row.errors.length > 0).length;
      if (invalidCount) toastError(`${invalidCount} CSV records have validation errors. Review the marked rows.`);
    } catch (problem) {
      setError(problem.message);
    }
  }
  return <Modal
    open
    wide
    title={`${mode === 'import' ? 'Import branches' : mode === 'clone' ? 'Clone branch' : 'Create from template'} — preview only`}
    onClose={onClose}
  >
    <p className={styles.note}><span className={styles.preview}>Design preview</span> Nothing is uploaded or created. Plan quotas, global uniqueness and authorization must be checked by the backend.</p>
    {mode === 'import' ? <div className="stack-form">
      <Field label="Entity type">
        <select value={entity} onChange={(event) => {
          const next = event.target.value;
          fileGeneration.current += 1;
          setReadingFile(false);
          setEntity(next);
          setText(IMPORT_ENTITIES[next].join(','));
          setRecords([]);
          setError('');
          setReview(false);
          setRevision((old) => old + 1);
          setPage(1);
        }}>
          {Object.keys(IMPORT_ENTITIES).map((item) => <option key={item}>{item}</option>)}
        </select>
      </Field>
      <div className={styles.actions}>
        <Button size="sm" variant="outline" onClick={() => {
          const url = URL.createObjectURL(new Blob([`${IMPORT_ENTITIES[entity].join(',')}\r\n`], { type: 'text/csv;charset=utf-8' }));
          const link = document.createElement('a');
          link.href = url;
          link.download = `queuebee-${entity.toLowerCase()}-preview-template.csv`;
          link.click();
          setTimeout(() => URL.revokeObjectURL(url), 1000);
        }}>Download CSV template</Button>
      </div>
      <Field label="CSV file" helper="One entity per CSV. Maximum 256 KB and 500 rows. Excel workbook preview is not enabled; the maintained parser could not be installed.">
        <input
          type="file"
          accept=".csv,text/csv"
          onChange={async event => {
          const file = event.target.files?.[0];
          if (!file) return;
          const generation = ++fileGeneration.current;
          setReadingFile(false);
          setError('');
          setRecords([]);
          setReview(false);
          setRevision(old => old + 1);
          if (file.size > 256_000 || !file.name.toLowerCase().endsWith('.csv')) {
            setError('Choose a CSV file up to 256 KB.');
            return;
          }
          setReadingFile(true);
          try {
            const contents = await file.text();
            if (generation === fileGeneration.current) setText(contents);
          } catch {
            if (generation === fileGeneration.current) setError('The file could not be read.');
          } finally {
            if (generation === fileGeneration.current) setReadingFile(false);
          }
        }}
        />
      </Field>
      <Field label="CSV contents" helper={`Required columns: ${IMPORT_ENTITIES[entity].join(', ')}.`}>
        <textarea
          rows={4}
          value={text}
          maxLength={256000}
          onChange={event => {
          fileGeneration.current += 1;
          setReadingFile(false);
          setText(event.target.value);
          setRecords([]);
          setReview(false);
          setRevision(old => old + 1);
        }}
        />
      </Field>
      <div className={styles.actions}>
        <Button size="sm" disabled={readingFile} onClick={inspect}>Validate CSV preview</Button>
        <Button size="sm" variant="outline" disabled={readingFile || !text.trim()} onClick={() => setStaged(old => ({ ...old, [entity]: text }))}>Stage CSV entity for linked review</Button>
      </div>
      {Object.keys(staged).length > 0 && <div className={styles.note}>
        <strong>Linked CSV review · local only</strong>
        <p>Staged entities are checked together. References absent from the local snapshot still require backend validation.</p>
        {Object.entries(stagedReview).map(([kind, result]) => <div key={kind} className={styles.actions}>
          <span>{kind}: {result.error || `${result.rows.filter(row => !row.errors.length).length} valid · ${result.rows.filter(row => row.errors.length).length} invalid`}</span>
          <Button size="sm" variant="outline" onClick={() => {
            setEntity(kind); setText(staged[kind]); setRecords(result.rows); setError(result.error || ''); setPage(1); setReview(false); setRevision(old => old + 1);
          }}>View linked results</Button>
          <Button size="sm" variant="outline" onClick={() => setStaged(old => Object.fromEntries(Object.entries(old).filter(([key]) => key !== kind)))}>Remove staged entity</Button>
        </div>)}
      </div>}
      {error && <ErrorAlert message={error} className={styles.note}>{error}</ErrorAlert>}
      {records.length > 0 && <>
        <div className={styles.toolbar}>
          <span aria-live="polite">{imported.selected.length} selected · {valid.length} valid · {records.length - valid.length} invalid</span>
        </div>
        <div className={styles.import}>
          <TableWrap>
            <thead>
              <tr>
                <th>
                  <SelectionCheckbox
                    label="Select eligible records on this page"
                    checked={pageIds.length > 0 && pageSelected === pageIds.length}
                    mixed={pageSelected > 0 && pageSelected < pageIds.length}
                    disabled={!pageIds.length}
                    onChange={value => imported.toggleGroup(pageIds, value)}
                  />
                </th>
                <th>Record</th>
                <th>Reference</th>
                <th className="bulk-action-cell" data-column-label="Validation">
                  {imported.selected.length ? <BulkActions
                    selection={imported}
                    allowLoaded
                    actions={[{ label: 'Review selected records', onSelect: () => setReview(true) }]}
                  /> : 'Validation'}
                </th>
              </tr>
            </thead>
            <tbody>
              {visible.map(row => <tr key={row.id}>
                <td>
                  <SelectionCheckbox
                    label={`Select CSV row ${row.id}`}
                    checked={imported.has(row.id)}
                    disabled={Boolean(row.errors.length)}
                    onChange={value => imported.toggle(row.id, value)}
                  />
                </td>
                <td>
                  {row.name || '—'}
                </td>
                <td>
                  {row.slug || '—'}
                </td>
                <td>
                  {row.errors.join('; ') || 'Valid locally'}
                  {row.warnings.length > 0 && <small className="cell-sub">{row.warnings.join('; ')}</small>}
                </td>
              </tr>)}
            </tbody>
          </TableWrap>
        </div>
        <Pagination
          page={page}
          setPage={setPage}
          total={records.length}
          pageSize={PAGE_SIZE}
        />
        {review && imported.selected.length > 0 && <p role="status" className={styles.note}>{imported.selected.length} selected valid rows. This is a local validation result, not an import result. Unloaded references, quotas and authorization require backend validation.</p>}
      </>}
    </div> : <div className="stack-form">
      {mode === 'clone' ? <Field label="Source branch" required>
        <select
          value={source}
          onChange={event => {
          setSource(event.target.value);
          setReview(false);
        }}
        >
          <option value="">Select an authorized branch</option>
          {branches.map(row => <option key={row.id} value={String(row.id)}>
            {row.name}
          </option>)}
        </select>
      </Field> : <Field label="Template">
        <select
          value={template}
          onChange={event => {
          setTemplate(event.target.value);
          setReview(false);
        }}
        >
          <option value="salon">Salon</option>
          <option value="clinic">Clinic</option>
          <option value="desk">Service desk</option>
        </select>
      </Field>}
      <div className={styles.fields}>
        <Field label="New branch name" required>
          <input
            value={name}
            maxLength={100}
            onChange={event => {
            setName(event.target.value);
            setReview(false);
          }}
          />
        </Field>
        <Field label="New branch slug" required>
          <input
            value={slug}
            maxLength={80}
            onChange={event => {
            setSlug(event.target.value);
            setReview(false);
          }}
          />
        </Field>
      </div>
      <details>
        <summary>Destination branch details · Preview only</summary>
        <div className={styles.fields}>
          {['Branch code', 'Description', 'Contact phone / email', 'Address', 'Latitude', 'Longitude', 'Region / department', 'Branch image / logo reference', 'Customer instructions'].map((label) => <Field key={label} label={label}><input value={identity[label] || ''} onChange={event => setIdentityField(label, event.target.value)} /></Field>)}
          <Field label="Timezone"><select value={identity['Timezone']} onChange={event => setIdentityField('Timezone', event.target.value)}><option>Asia/Dhaka</option><option>Asia/Kolkata</option><option>UTC</option></select></Field>
          <Field label="Directory visibility"><select value={identity['Directory visibility']} onChange={event => setIdentityField('Directory visibility', event.target.value)}><option>Public</option><option>Link only</option><option>Hidden</option></select></Field>
          <Field label="Branding"><select value={identity['Branding']} onChange={event => setIdentityField('Branding', event.target.value)}><option>Inherit business branding</option><option>Branch override · Preview</option></select></Field>
          <Field label="Branch manager"><select value={identity['Branch manager']} onChange={event => setIdentityField('Branch manager', event.target.value)}><option>Not assigned</option><option>Sample manager · Preview only</option></select></Field>
        </div>
        <p className={styles.note}>Timezone determines local hours and daily queue reset. Manager eligibility, branch code uniqueness, plan usage and QR identity need backend validation.</p>
      </details>
      {mode === 'clone' ? <>
        <strong>Configuration to copy</strong>
        <SelectAll selection={clone} label="Select all configuration options" />
        {CLONE_OPTIONS.map(item => <label className={styles.check} key={item}>
          <SelectionCheckbox
            label={item}
            checked={clone.has(item)}
            disabled={!clone.total}
            onChange={value => clone.toggle(item, value)}
          />
          {item}
        </label>)}
        <p className={styles.note}>Old tickets, customer history, staff assignments, QR codes, live queue state and historical analytics are never copied.</p>
      </> : <p className={styles.note}>Example template: {template === 'salon' ? 'Haircut, wash, styling' : template === 'clinic' ? 'Consultation, diagnostics, reception' : 'General enquiry, registration, support'}. No configuration is created.</p>}
      <Button
        size="sm"
        disabled={!name.trim() || !slugValid || !coordinateValid || mode === 'clone' && (!source || !clone.selected.length)}
        onClick={() => setReview(true)}
      >Review branch draft</Button>
      {!coordinateValid && <ErrorAlert>Latitude must be within ±90 and longitude within ±180.</ErrorAlert>}
      {review && <div className={styles.note}>{Object.entries(identity).filter(([, value]) => value).map(([key, value]) => <div key={key}>{key}: {value}</div>)}<div>New URL and QR are not created. Plan limits require backend validation.</div></div>}
      {review && (mode !== 'clone' || clone.selected.length > 0) && <p role="status" className={styles.note}>{name} · /{slug} · {mode === 'clone' ? `From ${branches.find((item) => String(item.id) === source)?.name || '—'}: ${clone.selected.join(', ')}` : 'Template selected'}. Backend confirmation required; no branch created.</p>}
    </div>}
    <div className={styles.actions}>
      <Button className="preview-close" size="sm" variant="outline" onClick={onClose}>Close preview</Button>
    </div>
  </Modal>;
}
