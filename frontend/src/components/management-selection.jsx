'use client';

import { useEffect, useState } from 'react';
import LiveActivation from './live-activation';
import LiveBulkMapping from './live-bulk-mapping';
import { selectionStatus } from '@/lib/selection.mjs';
import { BulkActions, SelectionCheckbox, useBulkSelection } from './bulk-selection';
import LiveTeamBulk from './live-team-bulk';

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

export function ManagementSelection({ selection, actions, liveActivation, liveMapping, liveTeam, liveRole }) {
  return <SelectionToolbar key={selection.scope} {...{selection, actions, liveActivation, liveMapping, liveTeam, liveRole}} />;
}

function SelectionToolbar({ selection, actions, liveActivation, liveMapping, liveTeam, liveRole }) {
  const [action, setAction] = useState('');
  if (!selection.enabled) return 'Actions';
  const liveActions=liveActivation?.kind==='counters'?['Activate selected','Deactivate selected','Open selected','Close selected','Archive selected','Restore selected']:['Activate selected','Deactivate selected'];
  const supported=item=>Boolean((liveActivation&&liveActions.includes(item))||(liveMapping&&item==='Assign services')||liveTeam||(liveRole&&item==='Delete selected'));
  const options=actions.filter(supported);
  const selectedCount=selection.selected.length;
  const close=()=>setAction('');
  const applied=async(callback)=>{close();selection.clear();await callback?.();};
  return <>
    {selectedCount&&options.length ? <BulkActions selection={selection} allowLoaded actions={options.map(item=>({label:item,onSelect:()=>setAction(item)}))}/> : 'Actions'}
    {selectedCount>0&&action&&supported(action)&&<>
      {liveActivation&&liveActions.includes(action)&&<LiveActivation key={JSON.stringify([action,selection.selected])} kind={liveActivation.kind} ids={selection.selected} isActive={action==='Activate selected'} archiveState={action==='Archive selected'?true:action==='Restore selected'?false:undefined} openState={action==='Open selected'?true:action==='Close selected'?false:undefined} businessId={liveActivation.businessId} onClose={close} onApplied={()=>applied(liveActivation.onApplied)}/>}
      {liveMapping&&action==='Assign services'&&<LiveBulkMapping key={JSON.stringify(selection.selected)} ids={selection.selected} {...liveMapping} onClose={close} onApplied={()=>applied(liveMapping.onApplied)}/>}
      {(liveTeam||liveRole)&&<LiveTeamBulk key={JSON.stringify([action,selection.selected])} ids={selection.selected} action={action} {...(liveTeam||liveRole)} kind={liveRole?'roles':'team'} onClose={close} onApplied={()=>applied((liveTeam||liveRole).onApplied)}/>}
    </>}
  </>;
}
