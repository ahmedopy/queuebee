'use client';

import { rowActivationProps } from '@/lib/row-activation.mjs';

import { useState } from 'react';
import Link from 'next/link';
import { Plus, Trash2 } from 'lucide-react';
import { useWorkspace } from '@/components/auth-context';
import NextStep from '@/components/next-step';
import {
  Button,
  ErrorNotice,
  Field,
  FormActions,
  Modal,
  Notice,
  PageHeading,
  Pagination,
  SearchField,
  Panel,
  StatusPill,
  TableWrap,
  Toggle
} from '@/components/ui';
import { api, apiAll, DEMO_MODE } from '@/lib/api';
import {ResourcesLive} from './operational-live';
import { getAuthorizedBranches } from '@/lib/branch-access';
import { canAssignOffering, mappingAvailability } from '@/lib/service-workspace.mjs';
import { getCounterGuidance } from '@/lib/setup-guidance.mjs';
import { useLive } from '@/hooks/use-live';
import { ManagementSelection, useManagementSelection } from './management-selection';
import { CounterDetails, ResourcesPreview } from './resource-previews';
import { counterBulkImpact } from '@/lib/queue-simulation.mjs';
import styles from './service-workspace.module.css';

export default function CountersWorkspace({ branchId = null }) {
  const { business, branchAccessKey } = useWorkspace();
  return <Counters key={JSON.stringify([business?.id, branchAccessKey, branchId])} branchId={branchId} />;
}

function Counters({ branchId }) {
  const {
    business,
    role,
    branchScope,
    membership,
    access,
    branchAccessKey,
    can,
    canAccessBranch
  } = useWorkspace();
  const businessId = business?.id;
  const canView = can('counters', 'view') &&
    (!branchId || (can('branches', 'view') && canAccessBranch(branchId)));
  const canOperate = can('counters', 'edit');
  const canConfigure = role!=='STAFF' && canOperate;
  const canDelete = can('counters', 'delete');
  const canSeeServiceConfig = can('services', 'view');
  const [selectedBranch, setSelectedBranch] = useState(branchId ? String(branchId) : '');
  const [search, setSearch] = useState('');
  const [status, setStatus] = useState('');
  const [detailId, setDetailId] = useState(null);
  const [resourcesPreview, setResourcesPreview] = useState(false);
  const [editing, setEditing] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [form, setForm] = useState({
    branch: '',
    number: '',
    label: ''
  });

  // Existing authenticated API contracts are unchanged. Independent reads run in parallel.
  const {
    data,
    loading,
    error: loadError,
    refresh
  } = useLive(async () => {
    if (!businessId || !canView) return {
      branches: [],
      counters: [],
      services: [],
      offerings: [],
      mappings: []
    };
    const [branches, counters, offerings, mappings, services] = await Promise.all([getAuthorizedBranches({
      businessId,
      role,
      membership,
      branchScope,
      access
    }), apiAll('/counters/', {
      business: businessId
    }), canSeeServiceConfig ? apiAll('/branch-services/', {
      business: businessId
    }) : [], canSeeServiceConfig ? apiAll('/counter-services/', {
      business: businessId
    }) : [], canSeeServiceConfig ? apiAll('/services/', {
      business: businessId
    }) : []]);
    return {
      branches,
      counters,
      offerings,
      mappings,
      services
    };
  }, [businessId, role, branchScope, branchAccessKey, canView, canSeeServiceConfig]);
  const branches = (data?.branches || []).filter(branch =>
    canAccessBranch(branch.id) && (!branchId || String(branch.id) === String(branchId)),
  );
  const visibleBranches = selectedBranch ? branches.filter(branch => String(branch.id) === selectedBranch) : branches;
  const counters = (data?.counters || []).filter(counter => visibleBranches.some(branch => String(branch.id) === String(counter.branch)));
  const branchById = id => branches.find(branch => String(branch.id) === String(id));
  const offerings = (data?.offerings || []).filter(offering => visibleBranches.some(branch => String(branch.id) === String(offering.branch)));
  const mappings = (data?.mappings || []).filter(mapping => counters.some(counter => String(counter.id) === String(mapping.counter)));
  // Missing service permissions do not mean missing services.
  // Never infer configuration state from inaccessible resources.
  const guidance = canSeeServiceConfig ? getCounterGuidance({
    role: canConfigure ? role === 'OWNER' ? 'OWNER' : 'MANAGER' : 'STAFF',
    branches: visibleBranches,
    services: data?.services || [],
    offerings,
    counters,
    mappings
  }) : (() => {
    if (!visibleBranches.length) {
      return {
        key: 'staff-wait',
        title: 'No authorized branches',
        description: 'Contact your business owner to confirm your branch access.',
        actionLabel: 'Refresh counters',
        steps: []
      };
    }
    if (!counters.length) {
      return canConfigure ? {
        key: 'counter',
        title: 'Create your first counter',
        description: 'Add a counter in an authorized branch. Ask your team lead to configure its service eligibility.',
        actionLabel: 'Create counter',
        steps: []
      } : {
        key: 'staff-wait',
        title: 'No counters available',
        description: 'Ask your owner or manager to configure a counter.',
        actionLabel: 'Refresh counters',
        steps: []
      };
    }
    const activeCounters = counters.filter(counter => counter.is_active !== false);
    if (!activeCounters.length) {
      return canConfigure ? {
        key: 'activate',
        title: 'Activate a counter',
        description: 'Activate an assigned counter before opening it.',
        actionLabel: 'Activate counter',
        steps: []
      } : {
        key: 'staff-wait',
        title: 'Your counters are inactive',
        description: 'Ask your owner or manager to activate a counter.',
        actionLabel: 'Refresh counters',
        steps: []
      };
    }
    if (!activeCounters.some(counter => counter.is_open)) {
      return canConfigure ? {
        key: 'open',
        title: 'Your counters are closed',
        description: 'Open an active counter to prepare for serving customers.',
        actionLabel: 'Open counter',
        steps: []
      } : {
        key: 'staff-wait',
        title: 'Your counters are closed',
        description: 'Ask an authorized team member to open a counter.',
        actionLabel: 'Refresh counters',
        steps: []
      };
    }

    // Counters are open, but service eligibility is unknown.
    // Let the queue dashboard and backend validate eligibility.
    return {
      key: 'ready',
      title: 'Counters are open',
      description: 'Use the live queue to serve eligible tickets.',
      actionLabel: 'Open live queue',
      steps: []
    };
  })();
  const eligible = counter => {
    const unique = new Map();
    for (const mapping of mappings.filter(row => String(row.counter) === String(counter.id))) {
      const offering = offerings.find(row => String(row.id) === String(mapping.branch_service));
      const master = (data?.services || []).find(row => String(row.id) === String(offering?.service));
      if (mappingAvailability(offering, counter, mapping, master) === 'Assigned') unique.set(String(offering.id), master.name || 'Service');
    }
    return [...unique.values()];
  };
  const filtered = counters.filter((counter) => {
    const state = counter.archived_at ? 'archived' : !counter.is_active ? 'inactive' : counter.is_open ? 'open' : 'closed';
    return (status ? status === state : state !== 'archived') &&
      `${counter.label || ''} ${counter.number} ${branchById(counter.branch)?.name || ''}`
        .toLowerCase().includes(search.trim().toLowerCase());
  });
  const selection = useManagementSelection(filtered, {
    enabled: canView && (canConfigure || canDelete) && !loading && !loadError,
    scope: JSON.stringify([businessId, branchAccessKey, selectedBranch, search, status, detailId, resourcesPreview]),
  });
  const detail = counters.find((counter) => String(counter.id) === detailId);
  async function changeEligibility(counter, offering, shouldAssign) {
    const authorizedOffering = offerings.find((row) => String(row.id) === String(offering.id));
    const authorizedCounter = counters.find((row) => String(row.id) === String(counter.id));
    const master = (data?.services || []).find((row) => String(row.id) === String(authorizedOffering?.service));
    if (!can('services', 'edit') || !canSeeServiceConfig || !authorizedOffering || !authorizedCounter ||
      String(authorizedCounter.branch) !== String(authorizedOffering.branch)) {
      throw new Error('A counter can only be mapped to an offering in the same branch.');
    }
    if (shouldAssign && !canAssignOffering(master, authorizedOffering, authorizedCounter)) {
      throw new Error('Service, offering and counter must all be active.');
    }
    const existing = mappings.find((mapping) =>
      String(mapping.counter) === String(counter.id) &&
      String(mapping.branch_service) === String(offering.id),
    );
    try {
      if (shouldAssign) {
        if (existing) {
          await api(`/counter-services/${existing.id}/`, {
            method: 'PATCH', params: { business: businessId }, data: { is_active: true },
          });
        } else {
          await api('/counter-services/', {
            method: 'POST', params: { business: businessId },
            data: { counter: Number(counter.id), branch_service: Number(offering.id) },
          });
        }
      } else if (existing) {
        await api(`/counter-services/${existing.id}/`, {
          method: 'DELETE', params: { business: businessId },
        });
      }
      await refresh();
    } catch (err) {
      setError(err);
      await refresh().catch(() => {});
      throw err;
    }
  }
  function open(item) {
    setError(null);
    setForm(item ? {
      branch: String(item.branch),
      number: item.number,
      label: item.label
    } : {
      branch: selectedBranch || String(branches[0]?.id || ''),
      number: '',
      label: ''
    });
    setEditing(item || 'new');
  }
  async function save(event) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const body = {
        branch: Number(form.branch),
        number: Number(form.number),
        label: form.label
      };
      await api(editing === 'new' ? '/counters/' : `/counters/${editing.id}/`, {
        method: editing === 'new' ? 'POST' : 'PATCH',
        params: {
          business: businessId
        },
        data: body
      });
      setEditing(null);
      await refresh();
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }
  async function change(counter, patch) {
    setError(null);
    try {
      await api(`/counters/${counter.id}/`, {
        method: 'PATCH',
        params: {
          business: businessId
        },
        data: patch
      });
      await refresh();
    } catch (err) {
      setError(err);
    }
  }
  async function remove(counter) {
    if (!window.confirm('Delete this unused counter? Django protects counters with ticket history.')) return;
    try {
      await api(`/counters/${counter.id}/`, {
        method: 'DELETE',
        params: {
          business: businessId
        }
      });
      await refresh();
    } catch (err) {
      setError(err);
    }
  }
  function nextAction() {
    if (guidance.key === 'counter' && canConfigure) return open(null);
    if (guidance.key === 'activate' && canConfigure) {
      const counter = counters.find(item => item.is_active === false);
      if (counter) return change(counter, {
        is_active: true
      });
    }
    if (guidance.key === 'open') {
      const counter = counters.find(item => item.is_active === true && item.is_open === false);
      if (counter) return change(counter, {
        is_open: true
      });
    }
    if (guidance.key === 'mapping' && can('services', 'edit')) {
      const counter = counters.find((item) => item.is_active === true);
      if (counter) return setDetailId(String(counter.id));
    }
    return refresh();
  }
  const nextHref = guidance.key === 'ready' && can('queue', 'view') && selectedBranch
    ? `/app/queue?branch=${encodeURIComponent(selectedBranch)}`
    : guidance.key === 'offering' && (branchId || selectedBranch)
      ? `/app/branches/${branchId || selectedBranch}?section=services`
      : guidance.href;
  const guidanceActionLabel = canConfigure
    ? guidance.actionLabel
    : guidance.key === 'ready' && can('queue', 'view') ? 'Open live queue' : 'Refresh counters';
  if (!canView) return <Notice>You do not have permission to view counters.</Notice>;
  return <>
    {!branchId && <PageHeading title="Counters" />}
    <div className="compact-toolbar">
      <div className="pill-tabs">
        <button type="button" className={!resourcesPreview ? 'active' : ''} aria-pressed={!resourcesPreview}
          onClick={() => { setResourcesPreview(false); setDetailId(null); }}>Counters</button>
        {canConfigure && <button type="button" className={resourcesPreview ? 'active' : ''} aria-pressed={resourcesPreview}
          onClick={() => { setResourcesPreview(true); setDetailId(null); }}>{DEMO_MODE ? "Rooms & equipment · Preview" : "Rooms & equipment"}</button>}
      </div>
    </div>
    <ErrorNotice error={error || loadError} onRetry={refresh} />
    {resourcesPreview && canConfigure ? (DEMO_MODE ? <ResourcesPreview branches={visibleBranches} /> : <ResourcesLive branches={visibleBranches}/>) : detail ? (
      <CounterDetails
        key={detail.id}
        counter={detail}
        branchName={branchById(detail.branch)?.name}
        services={eligible(detail)}
        offerings={canSeeServiceConfig ? offerings.filter((offering) => String(offering.branch) === String(detail.branch)).map((offering) => ({
          id: offering.id,
          service: offering.service,
          branch: offering.branch,
          is_active: offering.is_active,
          token_prefix: offering.token_prefix,
          masterActive: (data?.services || []).find((service) => String(service.id) === String(offering.service))?.is_active,
          name: (data?.services || []).find((service) => String(service.id) === String(offering.service))?.name || 'Service',
        })) : []}
        assignedMappings={mappings.filter((mapping) => String(mapping.counter) === String(detail.id))}
        canSeeServices={canSeeServiceConfig}
        canEdit={canConfigure}
        canManageEligibility={can('services', 'edit') && canSeeServiceConfig}
        canQueue={can('queue', 'view')}
        onBack={() => setDetailId(null)}
        onEdit={() => open(detail)}
        onToggleEligibility={(offering, shouldAssign) => changeEligibility(detail, offering, shouldAssign)}
      />
    ) : <Panel
      title="Service counters"
      action={<div className="record-toolbar">
        <SearchField value={search} onChange={setSearch} placeholder="Search counters…" />
        <select className="filter-select" aria-label="Counter status" value={status} onChange={(event) => setStatus(event.target.value)}>
          <option value="">All status</option>
          <option value="open">Open</option>
          <option value="closed">Closed</option>
          <option value="inactive">Inactive</option>
          <option value="archived">Archived</option>
        </select>
        {
          !branchId && branches.length > 1
            ? <select
              className="filter-select"
              aria-label="Filter branch"
              value={selectedBranch}
              onChange={event => setSelectedBranch(event.target.value)}
            >
              <option value="">All authorized branches</option>
              {branches.map(branch => <option key={branch.id} value={branch.id}>{branch.name}</option>)}
            </select>
            : null
        }
        {
          canConfigure && counters.length > 0
            ? <Button
              size="sm"
              icon={Plus}
              onClick={() => open(null)}
            >
              Add counter
            </Button>
            : null
        }
      </div>}
    >
      {
        loading
          ? <div className="loading-state">Loading counters…</div>
          : !data && loadError
            ? null
            : <>
              {(guidance.key !== 'ready' || !counters.length) && <NextStep
                title={guidance.title}
                description={guidance.description}
                insidePanel
                steps={guidance.steps}
                actionLabel={guidanceActionLabel}
                href={nextHref}
                onAction={nextHref ? undefined : canConfigure || guidance.key === 'staff-wait' ? nextAction : refresh}
                compact={counters.length > 0}
              />}
              {counters.length > 0 && <>
              
              {!filtered.length && <p className="hint">No counters match the filters.</p>}
              <TableWrap>
                <thead>
                  <tr>
                    {selection.enabled && <th className={styles.selectionCell}>{selection.header}</th>}
                    <th>Counter</th>
                    <th>Branch</th>
                    <th>Eligible services</th>
                    <th>State</th>
                    {canOperate && <th>Open / close</th>}
                    <th className="bulk-action-cell" data-column-label="Actions">
                      <ManagementSelection selection={selection} liveMapping={!DEMO_MODE&&role==="OWNER"&&canConfigure&&can("services","edit")?{counters,offerings,services:data?.services||[],businessId,onApplied:refresh}:null} liveActivation={!DEMO_MODE&&role!=='STAFF'&&canConfigure?{kind:'counters',businessId,onApplied:refresh}:null} scopeLabel={`${selectedBranch ? branchById(selectedBranch)?.name || 'Selected branch' : 'All authorized branches'} · ${search ? `Search: ${search}` : 'All counters'}${status ? ` · ${status}` : ''}`} actions={[
                ...(canConfigure && status!=='archived' ? ['Open selected', 'Close selected', 'Activate selected', 'Deactivate selected'] : []),
                ...(canConfigure && status!=='archived' && can('services', 'edit') ? ['Assign services'] : []),
                ...(canDelete && canConfigure && status!=='archived' ? ['Archive selected'] : []),
                ...(canConfigure && status==='archived' ? ['Restore selected'] : []),
              ]} label="counters" getActionPreview={(action, ids) => {
                const impact = counterBulkImpact(counters, mappings, offerings, data?.services, ids, action);
                return { knownEligible: 0, blocked: impact.rows.filter(row => row.result.startsWith('Blocked')).length,
                  unknown: impact.rows.filter(row => row.result.startsWith('Unknown')).length + impact.missing,
                  note: `${impact.rows.filter(row => row.result === 'No change').length} no-op. ${impact.risks.length ? `Combined last-eligible-counter risk: ${impact.risks.join(', ')}.` : 'No confirmed combined mapping risk in available data.'} Occupancy and authorization require backend validation.` };
              }} />
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {selection.rows.map((counter) => {
                    const names = eligible(counter);
                    return <tr
                      key={counter.id}
                      className={selection.has(counter.id) ? styles.selectedRow : undefined}
                      {...rowActivationProps(canConfigure && !counter.archived_at ? () => open(counter) : null, `Edit ${counter.label || `Counter ${counter.number}`}`)}
                    >
                    {selection.enabled && <td>{selection.checkbox(counter.id, `Select ${counter.label || counter.number}`)}</td>}
                    <td className="cell-main">
                      <button type="button" className={styles.detailLink} onClick={() => setDetailId(String(counter.id))}>
                        {counter.label || `Counter ${counter.number}`}
                      </button>
                      <span className="cell-sub">Counter #{counter.number}</span>
                    </td>
                    <td>
                      {branchById(counter.branch)?.name || '—'}
                    </td>
                    <td>
                      {
                        !canSeeServiceConfig
                          ? <span className="hint">Configured by manager</span>
                          : names.length
                            ? <div className={styles.badges}>
                              {names.slice(0, 2).map((name, index) => (
                                <span className="tag" key={`${name}-${index}`}>{name}</span>
                              ))}
                              {names.length > 2 && (
                                <button type="button" className={styles.detailLink}
                                  aria-label={`View all ${names.length} eligible services for ${counter.label || counter.number}`}
                                  onClick={() => setDetailId(String(counter.id))}>
                                  +{names.length - 2}
                                </button>
                              )}
                            </div>
                            : can('services', 'edit')
                              ? <button type="button" className={styles.detailLink} onClick={() => setDetailId(String(counter.id))}>Configure eligibility</button>
                              : <span className="hint">Not configured</span>
                      }
                    </td>
                    <td>
                      <StatusPill status={counter.archived_at ? 'ARCHIVED' : !counter.is_active ? 'INACTIVE' : counter.is_open ? 'OPEN' : 'CLOSED'} />
                    </td>
                    {canOperate && <td>
                      <Toggle
                        checked={counter.is_open}
                        disabled={!counter.is_active}
                        label={`Open or close ${counter.label || `Counter ${counter.number}`}`}
                        onChange={value => change(counter, {
                          is_open: value
                        })}
                      />
                    </td>}
                    <td>
                      <div className="table-actions">
                        {can('queue', 'view') && <Link href={`/app/queue?branch=${counter.branch}`} className="btn btn-outline btn-sm">Live queue</Link>}
                        {canConfigure && !counter.archived_at && <>
                          <Button
                            size="sm"
                            variant="outline"
                            onClick={() => open(counter)}
                          >Edit</Button>
                          <Toggle
                            checked={counter.is_active}
                            onChange={value => change(counter, {
                              is_active: value
                            })}
                            label={`Activate ${counter.label || `Counter ${counter.number}`}`}
                          />
                        </>}
                        {canDelete && !counter.archived_at && <Button
                          size="sm"
                          variant="danger-outline"
                          icon={Trash2}
                          aria-label={`Delete ${counter.label || `Counter ${counter.number}`}`}
                          onClick={() => remove(counter)}
                        />}
                      </div>
                    </td>
                  </tr>;
                  })}
                </tbody>
              </TableWrap>
              <Pagination page={selection.page} setPage={selection.setPage} total={filtered.length} pageSize={selection.pageSize} />
              </>}
            </>
      }
    </Panel>}
    {canConfigure && <Modal
      open={!!editing}
      onClose={() => setEditing(null)}
      title={editing === 'new' ? 'Create counter' : 'Edit counter'}
    >
      <form className="stack-form" onSubmit={save}>
        <ErrorNotice error={error} />
        <Field label="Branch" required>
          <select
            required
            disabled={Boolean(branchId)}
            value={form.branch}
            onChange={event => setForm({
              ...form,
              branch: event.target.value
            })}
          >
            {branches.map(branch => <option value={branch.id} key={branch.id}>{branch.name}</option>)}
          </select>
        </Field>
        <Field label="Counter number" required>
          <input
            required
            type="number"
            min="1"
            value={form.number}
            onChange={event => setForm({
              ...form,
              number: event.target.value
            })}
          />
        </Field>
        <Field label="Counter label" required>
          <input
            required
            maxLength={80}
            value={form.label}
            onChange={event => setForm({
              ...form,
              label: event.target.value
            })}
            placeholder="e.g. Consultation Desk 02"
          />
        </Field>
        <FormActions
          cancel={() => setEditing(null)}
          saving={busy}
          submit={editing === 'new' ? 'Create counter' : 'Save counter'}
        />
      </form>
    </Modal>}
  </>;
}
