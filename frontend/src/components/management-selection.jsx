'use client';

import { useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { Button, Modal } from '@/components/ui';
import LiveActivation from './live-activation';
import LiveBulkMapping from './live-bulk-mapping';
import { selectionStatus } from '@/lib/selection.mjs';
import { BulkActions, SelectionCheckbox, useBulkSelection } from './bulk-selection';
import styles from './service-workspace.module.css';

export function useManagementSelection(records, { enabled, eligible = () => true, scope }) {
  const [page, setPage] = useState(1);
  const pageSize = 20;
  const currentPage = Math.min(page, Math.max(1, Math.ceil(records.length / pageSize)));
  const rows = records.slice((currentPage - 1) * pageSize, currentPage * pageSize);
  const eligibleIds = enabled ? records.filter(eligible).map((row) => row.id) : [];
  const pageIds = enabled ? rows.filter(eligible).map((row) => row.id) : [];
  const selection = useBulkSelection(eligibleIds, scope);
  const current = selectionStatus(selection.selected, pageIds);

  useEffect(() => setPage(1), [scope]);

  return {
    ...selection,
    enabled,
    scope,
    rows,
    page: currentPage,
    setPage,
    pageSize,
    header: <SelectionCheckbox label="Select all on this page" checked={current.all}
      mixed={current.mixed} disabled={!pageIds.length}
      onChange={(checked) => selection.toggleGroup(pageIds, checked)} />,
    checkbox: (id, label) => <SelectionCheckbox label={label}
      checked={selection.has(id)} disabled={!eligibleIds.some((value) => String(value) === String(id))}
      onChange={(checked) => selection.toggle(id, checked)} />,
  };
}

export function ManagementSelection({ selection, label, actions, scopeLabel, getActionPreview, liveActivation, liveMapping }) {
  return <SelectionToolbar key={selection.scope} selection={selection} label={label}
    actions={actions} scopeLabel={scopeLabel} getActionPreview={getActionPreview} liveActivation={liveActivation} liveMapping={liveMapping} />;
}

function SelectionToolbar({ selection, label, actions, scopeLabel, getActionPreview, liveActivation, liveMapping }) {
  const [action, setAction] = useState('');
  if (!selection.enabled) return 'Actions';

  const preview = action && getActionPreview
    ? getActionPreview(action, selection.selected)
    : null;
  const selectedCount = selection.selected.length;
  const liveActions=liveActivation?.kind==='counters'?['Activate selected','Deactivate selected','Open selected','Close selected','Archive selected','Restore selected']:['Activate selected','Deactivate selected'];
  const isLive=Boolean(liveActivation && liveActions.includes(action));
  const isMapping=Boolean(liveMapping&&action==="Assign services");

  return (
    <>
      {selectedCount ? (
        <BulkActions
          selection={selection}
          allowLoaded
          actions={actions.map((item) => ({
            label: (liveActivation && liveActions.includes(item)) || (liveMapping && item==="Assign services") ? item : `${item} · Preview`,
            onSelect: () => setAction(item),
          }))}
        />
      ) : 'Actions'}
      {isLive && selectedCount > 0 && <LiveActivation key={JSON.stringify([action,selection.selected])} kind={liveActivation.kind} ids={selection.selected} isActive={action==='Activate selected'} archiveState={action==='Archive selected'?true:action==='Restore selected'?false:undefined} openState={action==='Open selected'?true:action==='Close selected'?false:undefined} businessId={liveActivation.businessId} onClose={()=>setAction('')} onApplied={async()=>{setAction('');selection.clear();await liveActivation.onApplied();}}/>}
      {isMapping&&selectedCount>0&&<LiveBulkMapping key={JSON.stringify(selection.selected)} ids={selection.selected} {...liveMapping} onClose={()=>setAction("")} onApplied={async()=>{setAction("");selection.clear();await liveMapping.onApplied();}}/>}
      {action && !isLive && !isMapping && selectedCount > 0 && typeof document !== 'undefined' && createPortal(
        <Modal open onClose={() => setAction('')} title={`${action} · Preview`}>
          <div className={styles.bulkPreview}>
            <div><span>Action</span><strong>{action} {label || 'records'}</strong></div>
            <div><span>Scope</span><strong>{preview?.scope || scopeLabel || 'Current authorized business and filters'}</strong></div>
            <div><span>Selected</span><strong>{selectedCount} {label || 'records'}</strong></div>
            <div><span>Known eligible</span><strong>{preview?.knownEligible ?? 'Not established from current data'}</strong></div>
            <div><span>Blocked</span><strong>{preview?.blocked ?? 'Requires backend validation'}</strong></div>
            <div><span>Unknown</span><strong>{preview?.unknown ?? `${selectedCount} pending backend validation`}</strong></div>
            {preview?.note && <p className={styles.muted}>{preview.note}</p>}
            <span className={`${styles.stage} ${styles.stage_pending}`}>PREVIEW ONLY · No production data changed</span>
            <p className={styles.muted}>This preview does not call mutation endpoints. Eligibility, conflicts and combined impact must be validated by an approved backend bulk contract.</p>
          </div>
          <Button className="preview-close" size="sm" variant="outline" onClick={() => setAction('')}>Close preview</Button>
        </Modal>,
        document.body,
      )}
    </>
  );
}
