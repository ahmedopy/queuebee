'use client';

import { rowActivationProps } from '@/lib/row-activation.mjs';

import { useEffect, useState } from 'react';
import { ArrowLeft, Plus, Trash2 } from 'lucide-react';
import { BulkActions, SelectionCheckbox, useBulkSelection } from '@/components/bulk-selection';
import ServicePreviews, { ServiceAdvancedPreview } from '@/components/service-previews';
import styles from './service-workspace.module.css';
import NextStep from '@/components/next-step';
import { useWorkspace } from '@/components/auth-context';
import {
  Button,
  ErrorNotice,
  Field,
  FormActions,
  Modal,
  PageHeading,
  Pagination,
  Panel,
  SearchField,
  StatusPill,
  TableWrap,
  Toggle,
} from '@/components/ui';
import { api, apiAll, DEMO_MODE } from '@/lib/api';
import { CatalogProfilesLive, PackagesLive } from '@/components/catalog-live';
import LiveActivation from '@/components/live-activation';
import { useLive } from '@/hooks/use-live';
import { slugify } from '@/lib/format.mjs';
import { selectionStatus } from '@/lib/selection.mjs';
import { activeCounterMappingCount, mappingAvailability, offeringAvailability, relationshipCounts, canAssignOffering, scopeServiceResources, servicesOfferedAtBranch } from '@/lib/service-workspace.mjs';

const SERVICE_FORM = { name: '', slug: '', description: '' };
const OFFERING_FORM = { branch: '', service: '', token_prefix: 'A' };

function Stage({ state, children }) {
  return <span className={`${styles.stage} ${styles[`stage_${state}`] || ''}`}>{children}</span>;
}

function serviceStatus(value) {
  if (value === true) return 'ACTIVE';
  if (value === false) return 'INACTIVE';
  return 'UNKNOWN';
}

export default function ServicesWorkspace({ branchId = null }) {
  const { business, branchAccessKey, role, can } = useWorkspace();
  const scope = JSON.stringify([
    business?.id,
    branchId,
    branchAccessKey,
    role,
    can('branches', 'view'),
    can('services', 'view'),
    can('services', 'edit'),
    can('services', 'delete'),
  ]);

  return <Services key={scope} branchId={branchId} />;
}

function Services({ branchId }) {
  const {
    business,
    role,
    branchScope,
    can,
    canAccessBranch,
    branchAccessKey,
    access,
  } = useWorkspace();

  const businessId = business?.id;
  const globalAccess = role === 'OWNER' || access?.allBranches === true;
  const canView = can('services', 'view') &&
    (!branchId || (can('branches', 'view') && canAccessBranch(branchId)));
  const canEditService = can('services', 'edit') && globalAccess;
  const canDeleteService = can('services', 'delete') && globalAccess;
  const canManageRelationships = can('services', 'edit');
  const canDeleteRelationships = can('services', 'delete');

  const [selectedService, setSelectedService] = useState(null);
  const [branchFilter, setBranchFilter] = useState(branchId ? String(branchId) : '');
  const [statusFilter, setStatusFilter] = useState('');
  const [search, setSearch] = useState('');
  const [packagesOpen, setPackagesOpen] = useState(false);
  const [page, setPage] = useState(1);
  const [editing, setEditing] = useState(null);
  const [form, setForm] = useState(SERVICE_FORM);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [bulkAction, setBulkAction] = useState('');
  const [advancedOpen, setAdvancedOpen] = useState(false);
  const [expandedEligibility, setExpandedEligibility] = useState({});
  const [relationshipErrors, setRelationshipErrors] = useState({});
  const [relationshipBusy, setRelationshipBusy] = useState({});

  const { data, loading, error: loadError, refresh } = useLive(
    async () => {
      if (!businessId || !canView) {
        return { services: [], branches: [], offerings: [], counters: [], mappings: [] };
      }
      const [services, branches, offerings, counters, mappings] = await Promise.all([
        apiAll('/services/', { business: businessId }),
        apiAll('/branches/', { business: businessId }),
        apiAll('/branch-services/', { business: businessId }),
        apiAll('/counters/', { business: businessId }),
        apiAll('/counter-services/', { business: businessId }),
      ]);
      return { services, branches, offerings, counters, mappings };
    },
    [businessId, role, branchScope, branchAccessKey, canView, branchId],
  );

  const services = data?.services || [];
  const scopedResources = scopeServiceResources({
    branches: (data?.branches || []).filter((item) => canAccessBranch(item.id)),
    offerings: data?.offerings || [],
    counters: data?.counters || [],
    mappings: data?.mappings || [],
    branchId,
  });
  const { branches, offerings, counters, mappings } = scopedResources;

  const branchById = (id) => branches.find((item) => String(item.id) === String(id));
  const serviceById = (id) => services.find((item) => String(item.id) === String(id));
  const counterById = (id) => counters.find((item) => String(item.id) === String(id));
  const offeringFor = (serviceId, targetBranchId) => offerings.find((item) =>
    String(item.service) === String(serviceId) && String(item.branch) === String(targetBranchId),
  );
  const countersForBranch = (targetBranchId) => counters.filter((item) =>
    String(item.branch) === String(targetBranchId),
  );
  const mappingsForOffering = (offeringId) => mappings.filter((item) =>
    String(item.branch_service) === String(offeringId),
  );

  const visibleServices = branchId ? servicesOfferedAtBranch(services, offerings, branchId) : services;
  const filteredServices = visibleServices.filter((item) => {
    const name = `${item.name || ''} ${item.slug || ''} ${item.description || ''}`.toLowerCase();
    const matchesBranch = !(branchId || branchFilter) || offerings.some((offering) =>
      String(offering.service) === String(item.id) &&
      String(offering.branch) === String(branchId || branchFilter),
    );
    const matchesStatus = !statusFilter || (statusFilter === 'active'
      ? item.is_active === true
      : item.is_active === false);
    return name.includes(search.trim().toLowerCase()) && matchesBranch && matchesStatus;
  });

  const canSelectServices = !branchId && globalAccess && (canEditService || canDeleteService);
  const selection = useBulkSelection(
    canView && !loading && !loadError && canSelectServices
      ? filteredServices.map((item) => item.id)
      : [],
    JSON.stringify([businessId, branchAccessKey, branchId, search, branchFilter, statusFilter]),
  );
  const pageSize = 20;
  const currentPage = Math.min(page, Math.max(1, Math.ceil(filteredServices.length / pageSize)));
  const visibleRows = filteredServices.slice((currentPage - 1) * pageSize, currentPage * pageSize);
  const pageIds = selection.total ? visibleRows.map((item) => item.id) : [];
  const pageSelection = selectionStatus(selection.selected, pageIds);

  const detail = services.find((item) => String(item.id) === selectedService);
  const detailBranches = branchId
    ? branches
    : branchFilter
      ? branches.filter((item) => String(item.id) === String(branchFilter))
      : branches;
  const detailOfferings = detail
    ? offerings.filter((item) => String(item.service) === String(detail.id) &&
      detailBranches.some((branch) => String(branch.id) === String(item.branch)))
    : [];
  const detailMappings = detailOfferings.flatMap((item) => mappingsForOffering(item.id));
  const configuredBranchCount = detailOfferings.length;
  const eligibilityComplete = Boolean(data && !loading && !loadError && [data.services, data.offerings, data.counters, data.mappings].every(rows => Array.isArray(rows) && rows.length < 2000));
  const activeMappingCount = eligibilityComplete ? activeCounterMappingCount(detail, detailOfferings, data.mappings, counters) : null;

  useEffect(() => {
    setPage(1);
    setBulkAction('');
  }, [search, branchFilter, statusFilter, branchId]);

  function showService(id) {
    setSelectedService(String(id));
    setPackagesOpen(false);
    setError(null);
  }

  function openServiceForm(item = null) {
    setError(null);
    setForm(item ? {
      name: item.name || '',
      slug: item.slug || '',
      description: item.description || '',
    } : SERVICE_FORM);
    setEditing({ kind: 'service', mode: item ? 'edit' : 'create', item });
    setAdvancedOpen(false);
  }

  function openOfferingForm(targetBranchId, serviceId, item = null) {
    setError(null);
    setForm(item ? {
      branch: String(item.branch),
      service: String(item.service),
      token_prefix: item.token_prefix || 'A',
    } : {
      ...OFFERING_FORM,
      branch: String(targetBranchId || branchFilter || branches[0]?.id || ''),
      service: String(serviceId || (branchId ? '' : services[0]?.id || '')),
      token_prefix: 'A',
    });
    setEditing({ kind: 'offering', mode: item ? 'edit' : 'create', item });
  }

  function openMappingForm(mapping, branchOffering, targetBranch) {
    setError(null);
    setForm({
      branch: String(targetBranch.id),
      service: String(detail?.id || branchOffering.service),
      counter: String(mapping.counter),
      branch_service: String(branchOffering.id),
    });
    setEditing({ kind: 'mapping', mode: 'edit', item: mapping });
  }

  function openAddExistingService() {
    const offeredIds = new Set(offerings
      .filter((item) => String(item.branch) === String(branchId))
      .map((item) => String(item.service)));
    const available = services.find((item) => item.is_active === true && !offeredIds.has(String(item.id)));
    if (!available) {
      setError({ message: 'All active services are already offered at this branch.' });
      return;
    }
    openOfferingForm(branchId, available.id);
  }

  async function submit(event) {
    event.preventDefault();
    if (!editing) return;
    setBusy(true);
    setError(null);
    try {
      if (editing.kind === 'service') {
        const body = {
          name: form.name.trim(),
          slug: form.slug || slugify(form.name),
          description: form.description,
        };
        const result = await api(editing.mode === 'create' ? '/services/' : `/services/${editing.item.id}/`, {
          method: editing.mode === 'create' ? 'POST' : 'PATCH',
          params: { business: businessId },
          data: body,
        });
        setEditing(null);
        if (result?.id) setSelectedService(String(result.id));
        else if (editing.mode === 'edit') setSelectedService(String(editing.item.id));
        await refresh();
      } else if (editing.kind === 'offering') {
        if (!canManageRelationships || !branchById(form.branch)) throw new Error('Branch access is required.');
        if (editing.mode === 'create' && serviceById(form.service)?.is_active !== true) throw new Error('Activate the master service first.');
        const body = editing.mode === 'create'
          ? {
            branch: Number(form.branch),
            service: Number(form.service),
            token_prefix: form.token_prefix.toUpperCase(),
          }
          : { token_prefix: form.token_prefix.toUpperCase() };
        await api(editing.mode === 'create' ? '/branch-services/' : `/branch-services/${editing.item.id}/`, {
          method: editing.mode === 'create' ? 'POST' : 'PATCH',
          params: { business: businessId },
          data: body,
        });
        const targetService = form.service;
        setEditing(null);
        if (targetService) setSelectedService(String(targetService));
        setRelationshipErrors((previous) => {
          const next = { ...previous };
          delete next[`offering:${form.branch}`];
          return next;
        });
        await refresh();
      } else {
        const target = offerings.find((row) => String(row.id) === String(form.branch_service));
        const counter = counterById(form.counter);
        if (!canManageRelationships || !target || !counter || String(target.branch) !== String(counter.branch)) throw new Error('Choose records in the same authorized branch.');
        if ((String(form.counter) !== String(editing.item.counter) || String(form.branch_service) !== String(editing.item.branch_service)) &&
          !canAssignOffering(serviceById(target.service), target, counter)) throw new Error('Service, offering and counter must all be active.');
        await api(`/counter-services/${editing.item.id}/`, {
          method: 'PATCH',
          params: { business: businessId },
          data: { counter: Number(form.counter), branch_service: Number(form.branch_service) },
        });
        setRelationshipErrors((previous) => {
          const next = { ...previous };
          delete next[`mapping:${form.branch_service}:${form.counter}`];
          return next;
        });
        setEditing(null);
        await refresh();
      }
    } catch (err) {
      const key = editing.kind === 'offering' ? `offering:${form.branch}` : editing.kind === 'mapping' ? `mapping:${form.branch_service}:${form.counter}` : null;
      if (key) setRelationshipErrors((previous) => ({ ...previous, [key]: err }));
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  async function changeService(item, patch) {
    setError(null);
    try {
      await api(`/services/${item.id}/`, {
        method: 'PATCH', params: { business: businessId }, data: patch,
      });
      await refresh();
    } catch (err) { setError(err); }
  }

  async function changeOffering(item, patch) {
    if (!canManageRelationships || !branchById(item.branch)) return;
    if (patch.is_active === true && serviceById(item.service)?.is_active !== true) {
      setError(new Error('Activate the master service before activating this offering.'));
      return;
    }
    const key = `offering:${item.branch}`;
    setRelationshipBusy((previous) => ({ ...previous, [key]: true }));
    setRelationshipErrors((previous) => { const next = { ...previous }; delete next[key]; return next; });
    setError(null);
    try {
      await api(`/branch-services/${item.id}/`, {
        method: 'PATCH', params: { business: businessId }, data: patch,
      });
      await refresh();
    } catch (err) {
      setRelationshipErrors((previous) => ({ ...previous, [key]: err }));
      setError(err);
    } finally {
      setRelationshipBusy((previous) => ({ ...previous, [key]: false }));
    }
  }

  async function removeService(item) {
    if (!window.confirm('Delete this service? The backend will reject deletion if branch offerings or history still reference it.')) return;
    setError(null);
    try {
      await api(`/services/${item.id}/`, { method: 'DELETE', params: { business: businessId } });
      setSelectedService(null);
      await refresh();
    } catch (err) { setError(err); }
  }

  async function changeMapping(item, patch) {
    const offering = offerings.find((row) => String(row.id) === String(item.branch_service));
    const counter = counterById(item.counter);
    if (!canManageRelationships || !offering || !counter || String(offering.branch) !== String(counter.branch)) return;
    if (patch.is_active === true && !canAssignOffering(serviceById(offering.service), offering, counter)) {
      setError(new Error('Service, offering and counter must all be active.'));
      return;
    }
    const key = `mapping:${item.branch_service}:${item.counter}`;
    setRelationshipBusy((previous) => ({ ...previous, [key]: true }));
    setRelationshipErrors((previous) => { const next = { ...previous }; delete next[key]; return next; });
    setError(null);
    try {
      await api(`/counter-services/${item.id}/`, {
        method: 'PATCH', params: { business: businessId }, data: patch,
      });
      await refresh();
    } catch (err) {
      setRelationshipErrors((previous) => ({ ...previous, [key]: err }));
      setError(err);
    } finally {
      setRelationshipBusy((previous) => ({ ...previous, [key]: false }));
    }
  }

  async function removeOffering(item) {
    if (!window.confirm('Remove this service from the branch? Existing queue history may prevent removal.')) return;
    const key = `offering:${item.branch}`;
    setRelationshipBusy((previous) => ({ ...previous, [key]: true }));
    setRelationshipErrors((previous) => { const next = { ...previous }; delete next[key]; return next; });
    setError(null);
    try {
      await api(`/branch-services/${item.id}/`, { method: 'DELETE', params: { business: businessId } });
      await refresh();
    } catch (err) {
      setRelationshipErrors((previous) => ({ ...previous, [key]: err }));
      setError(err);
    } finally {
      setRelationshipBusy((previous) => ({ ...previous, [key]: false }));
    }
  }

  async function setCounterEligibility(targetBranch, offering, counter, shouldAssign) {
    if (!canManageRelationships || !branchById(targetBranch.id) || !counterById(counter.id) ||
      !offerings.some((row) => String(row.id) === String(offering.id)) ||
      String(counter.branch) !== String(targetBranch.id) || String(offering.branch) !== String(targetBranch.id)) return;
    if (shouldAssign && !canAssignOffering(serviceById(offering.service), offering, counter)) {
      setError(new Error('Service, offering and counter must all be active.'));
      return;
    }
    const existing = mappings.find((item) =>
      String(item.counter) === String(counter.id) && String(item.branch_service) === String(offering.id),
    );
    const key = `mapping:${offering.id}:${counter.id}`;
    setRelationshipBusy((previous) => ({ ...previous, [key]: true }));
    setRelationshipErrors((previous) => { const next = { ...previous }; delete next[key]; return next; });
    setError(null);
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
        await api(`/counter-services/${existing.id}/`, { method: 'DELETE', params: { business: businessId } });
      }
      await refresh();
    } catch (err) {
      setRelationshipErrors((previous) => ({ ...previous, [key]: err }));
      setError(err);
    } finally {
      setRelationshipBusy((previous) => ({ ...previous, [key]: false }));
    }
  }

  function clearFilters() {
    if (!branchId) setBranchFilter('');
    setSearch('');
    setStatusFilter('');
  }

  const offeredIds = new Set(offerings
    .filter((item) => String(item.branch) === String(branchId))
    .map((item) => String(item.service)));
  const addableServices = services.filter((item) => item.is_active === true && !offeredIds.has(String(item.id)));

  if (!canView) {
    return <NextStep title="Access restricted" description="You do not have permission to view services in this workspace." />;
  }

  return (
    <>
      {!branchId && <PageHeading title="Services" />}
      <ErrorNotice error={error || loadError} onRetry={refresh} />

      <Panel>
        <div className={styles.workspaceToolbar}>
          <div className="pill-tabs" aria-label="Services workspace sections">
            <button type="button" className={!packagesOpen ? 'active' : ''} aria-pressed={!packagesOpen}
              onClick={() => setPackagesOpen(false)}>Services</button>
            <button type="button" className={packagesOpen ? 'active' : ''} aria-pressed={packagesOpen}
              onClick={() => { setPackagesOpen(true); setSelectedService(null); }}>{DEMO_MODE ? "Packages & offers · Preview" : "Packages & offers"}</button>
          </div>
          {!packagesOpen && !selectedService && (
            <div className="record-toolbar">
              <SearchField value={search} onChange={setSearch} placeholder="Search services…" />
              {!branchId && <select className="filter-select" aria-label="Filter by branch" value={branchFilter}
                onChange={(event) => setBranchFilter(event.target.value)}>
                <option value="">All authorized branches</option>
                {branches.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
              </select>}
              <select className="filter-select" aria-label="Filter by status" value={statusFilter}
                onChange={(event) => setStatusFilter(event.target.value)}>
                <option value="">All statuses</option><option value="active">Active</option><option value="inactive">Inactive</option>
              </select>
              {canEditService && !branchId && <Button size="sm" icon={Plus} onClick={() => openServiceForm()}>Add service</Button>}
              {branchId && canManageRelationships && <Button size="sm" icon={Plus} disabled={!addableServices.length} onClick={openAddExistingService}>Add existing service</Button>}
            </div>
          )}
        </div>

        {packagesOpen ? (
          DEMO_MODE ? <ServicePreviews canEdit={canEditService} branchContext={branchId ? branchById(branchId)?.name || 'Unmatched branch' : null} /> : <PackagesLive branches={branches} services={services} branchId={branchId} canEdit={canEditService && globalAccess && !branchId} />
        ) : selectedService && detail ? (
          <div className={styles.serviceDetail}>
            <div className={styles.detailHeader}>
              <div className={styles.actions}>
                <Button type="button" variant="outline" size="sm" icon={ArrowLeft} onClick={() => { setSelectedService(null); setError(null); }}>All services</Button>
                <h2>{detail.name}</h2>
                <StatusPill status={serviceStatus(detail.is_active)} />
              </div>
              <div className={styles.actions}>
                {canEditService && <Button size="sm" variant="outline" onClick={() => openServiceForm(detail)}>Edit service</Button>}
                {canDeleteService && <Button size="sm" variant="danger-outline" icon={Trash2} onClick={() => removeService(detail)}>Delete</Button>}
              </div>
            </div>

            <div className={styles.serviceOverview}>
              <div><span>Slug</span><strong>/{detail.slug || '—'}</strong></div>
              <div><span>Description</span><strong>{detail.description || 'No description'}</strong></div>
              <div><span>Authorized branches</span><strong>{detailBranches.length || '—'}</strong></div>
              <div><span>Branch offerings saved</span><strong>{configuredBranchCount} / {detailBranches.length || 0}</strong></div>
              <div><span>Eligible counters</span><strong>{activeMappingCount ?? '—'}</strong></div>
              <div><span>Category / subcategory</span><strong>{DEMO_MODE ? "Not configured · Preview only" : "See advanced settings"}</strong></div>
            </div>

            <div className={styles.stageSummary}>
              <div><span>1. Master service</span><Stage state="saved">Saved</Stage></div>
              <div><span>2. Branch availability</span><Stage state={detailBranches.length && configuredBranchCount === detailBranches.length ? 'saved' : 'pending'}>{configuredBranchCount} saved · {Math.max(0, detailBranches.length - configuredBranchCount)} pending</Stage></div>
              <div><span>3. Counter eligibility</span><Stage state={activeMappingCount ? 'saved' : 'pending'}>{activeMappingCount == null ? 'Unknown eligibility' : `${activeMappingCount} usable · ${detailMappings.length} configured`}</Stage></div>
            </div>

            <section className={styles.detailSection}>
              <div className={styles.sectionHeading}>
                <div><h3>Branch availability & counter eligibility</h3><p>Configure each relationship in its branch. Service, branch offering and counter mapping remain separate records.</p></div>
              </div>
              {!detailBranches.length ? <p className={styles.muted}>No authorized branches are available in this context.</p> : (
                <div className={styles.branchRows}>
                  {detailBranches.map((targetBranch) => {
                    const branchOffering = offeringFor(detail.id, targetBranch.id);
                    const branchCounters = countersForBranch(targetBranch.id);
                    const branchMappings = branchOffering ? mappingsForOffering(branchOffering.id) : [];
                    const activeCount = !eligibilityComplete ? null : branchOffering ? relationshipCounts(detail, [branchOffering], data.mappings, branchCounters).usable : 0;
                    const offeringKey = `offering:${targetBranch.id}`;
                    const offeringError = relationshipErrors[offeringKey];
                    const expanded = !!expandedEligibility[targetBranch.id];
                    const offerState = offeringError ? 'failed' : relationshipBusy[offeringKey] ? 'pending' : !branchOffering ? 'pending' : 'saved';
                    const mappingError = branchOffering && Object.entries(relationshipErrors).find(([key]) => key.startsWith(`mapping:${branchOffering.id}:`))?.[1];
                    const mappingBusy = branchOffering && Object.entries(relationshipBusy).some(([key, value]) => key.startsWith(`mapping:${branchOffering.id}:`) && value);
                    return <div className={styles.branchRelationship} key={targetBranch.id}>
                      <div className={styles.branchRelationshipHeader}>
                        <div className={styles.branchIdentity}>
                          <strong>{targetBranch.name}</strong>
                          {!branchOffering ? <Stage state={offerState}>Not configured</Stage> : <Stage state={offeringAvailability(detail, branchOffering) === 'Offered' ? offerState : 'paused'}>{relationshipBusy[offeringKey] ? 'Saving…' : offeringAvailability(detail, branchOffering)}</Stage>}
                        </div>
                        <div className={styles.relationshipActions}>
                          {branchOffering ? <>
                            <span className={styles.prefix}>Prefix <strong>{branchOffering.token_prefix || '—'}</strong></span>
                            {canManageRelationships && <>
                              <Toggle checked={branchOffering.is_active === true} label={`Offer ${detail.name} at ${targetBranch.name}`}
                                disabled={!!relationshipBusy[offeringKey] || typeof branchOffering.is_active !== 'boolean' || (branchOffering.is_active === false && detail.is_active !== true)}
                                onChange={(value) => changeOffering(branchOffering, { is_active: value })} />
                              <Button size="sm" variant="outline" disabled={!!relationshipBusy[offeringKey] || typeof branchOffering.is_active !== 'boolean'}
                                onClick={() => openOfferingForm(targetBranch.id, detail.id, branchOffering)}>Edit prefix</Button>
                            </>}
                            {canDeleteRelationships && <Button size="sm" variant="danger-outline" icon={Trash2}
                              disabled={!!relationshipBusy[offeringKey] || typeof branchOffering.is_active !== 'boolean'} aria-label={`Remove ${detail.name} from ${targetBranch.name}`}
                              onClick={() => removeOffering(branchOffering)} />}
                          </> : canManageRelationships && detail.is_active === true ? (
                            <Button size="sm" icon={Plus} onClick={() => openOfferingForm(targetBranch.id, detail.id)}>Add to branch</Button>
                          ) : <span className={styles.muted}>{detail.is_active === false ? 'Activate the service before offering it' : 'Pending branch offering'}</span>}
                        </div>
                      </div>
                      {offeringError && <p className={styles.relationshipError}>Branch availability failed: {String(offeringError.message || 'The relationship was not saved. Retry this step.')}</p>}
                      {branchOffering && <div className={styles.counterEligibility}>
                        <div className={styles.eligibilitySummary}>
                          <div><strong>Counter eligibility</strong><span>{activeCount ?? '—'} usable · {branchMappings.length} mappings · {branchCounters.length} counters in this branch</span></div>
                          <div className={styles.relationshipActions}>
                            <Stage state={mappingError ? 'failed' : branchMappings.length ? 'saved' : 'pending'}>
                              {mappingError ? 'Failed' : mappingBusy ? 'Saving…' : branchMappings.length ? 'Saved' : 'Pending'}
                            </Stage>
                            {branchCounters.length > 0 && (branchOffering.is_active === true || branchMappings.length > 0) && <Button size="sm" variant="outline"
                              onClick={() => setExpandedEligibility((previous) => ({ ...previous, [targetBranch.id]: !expanded }))}>
                              {expanded ? 'Hide counters' : activeCount ? 'Manage counters' : 'Configure eligibility'}
                            </Button>}
                          </div>
                        </div>
                        {!branchCounters.length && <p className={styles.muted}>No counters are configured in this branch yet.</p>}
                        {mappingError && <p className={styles.relationshipError}>Counter eligibility failed: {String(mappingError.message || 'The mapping was not saved. Retry this step.')}</p>}
                        {expanded && <div className={styles.counterEligibilityList}>
                          {!branchCounters.length ? <p className={styles.muted}>No counters are configured in this branch.</p> : branchCounters.map((targetCounter) => {
                            const mapping = branchMappings.find((item) => String(item.counter) === String(targetCounter.id));
                            const relationshipStatus = mappingAvailability(branchOffering, targetCounter, mapping, detail);
                            const assigned = relationshipStatus === 'Assigned';
                            const mappingKey = `mapping:${branchOffering.id}:${targetCounter.id}`;
                            const mappingError = relationshipErrors[mappingKey];
                            const isBusy = !!relationshipBusy[mappingKey];
                            const canAssign = canManageRelationships && detail.is_active === true && branchOffering.is_active === true && targetCounter.is_active === true;
                            const canManageMapping = canManageRelationships && !!mapping;
                            const canToggleMapping = canManageMapping && (mapping?.is_active === true || (detail.is_active === true && branchOffering.is_active === true && targetCounter.is_active === true));
                            return <div className={styles.counterEligibilityRow} key={targetCounter.id}>
                              <div><strong>{targetCounter.label || `Counter ${targetCounter.number}`}</strong><span>{relationshipStatus}</span></div>
                              {mappingError && <span className={styles.relationshipError}>Failed</span>}
                              {canManageMapping ? <>
                                <Toggle checked={mapping.is_active === true} label={`Enable ${detail.name} for ${targetCounter.label || `Counter ${targetCounter.number}`}`}
                                  disabled={isBusy || !canToggleMapping} onChange={(value) => changeMapping(mapping, { is_active: value })} />
                                <Button size="sm" variant="outline" disabled={isBusy} onClick={() => openMappingForm(mapping, branchOffering, targetBranch)}>Edit</Button>
                                <Button size="sm" variant="danger-outline" disabled={isBusy} onClick={() => setCounterEligibility(targetBranch, branchOffering, targetCounter, false)}>Remove</Button>
                              </> : canAssign ? <Button size="sm" disabled={isBusy}
                                onClick={() => setCounterEligibility(targetBranch, branchOffering, targetCounter, true)}>
                                {isBusy ? 'Saving…' : 'Assign'}
                              </Button> : <Stage state={assigned ? 'saved' : 'pending'}>{relationshipStatus}</Stage>}
                            </div>;
                          })}
                          {!canManageRelationships && <p className={styles.muted}>Read-only: services.edit permission is required to change eligibility.</p>}
                        </div>}
                      </div>}
                    </div>;
                  })}
                </div>
              )}
            </section>

            <details className={styles.advancedSection} open={advancedOpen} onToggle={(event) => setAdvancedOpen(event.currentTarget.open)}>
              <summary>Advanced service settings {DEMO_MODE && <span className={styles.previewLabel}>PREVIEW ONLY</span>}</summary>
              {DEMO_MODE ? <ServiceAdvancedPreview key={`${business?.id}:${detail.id}:${branchId || "global"}`} businessId={business?.id} serviceId={detail.id} branchId={branchId} canEdit={branchId ? canManageRelationships : canEditService} branchName={branchId ? branchById(branchId)?.name : null} /> : <CatalogProfilesLive key={`${business?.id}:${detail.id}:${branchId || "global"}`} serviceId={detail.id} offerings={detailOfferings} branches={branches} canEdit={branchId ? canManageRelationships : canEditService} globalAccess={globalAccess&&!branchId} />}
            </details>
          </div>
        ) : (
          <>
            <div className={styles.listToolbar}>
              <div className={styles.toolbarHint}>{branchId
                ? `Services currently offered at ${branchById(branchId)?.name || 'this branch'}. Existing master services only.`
                : 'Services are shared master records. Branch availability and counter eligibility are configured from each service.'}</div>
              {canSelectServices && selection.selected.length > 0 && <BulkActions selection={selection} allowLoaded actions={[
                ...(canEditService ? [
                  { label: DEMO_MODE ? 'Activate selected · Preview' : 'Activate selected', onSelect: () => setBulkAction('Activate') },
                  { label: DEMO_MODE ? 'Deactivate selected · Preview' : 'Deactivate selected', onSelect: () => setBulkAction('Deactivate') },
                ] : []),
                ...(canDeleteService ? [{ label: DEMO_MODE || role==='STAFF' ? 'Delete selected · Preview' : 'Delete selected', onSelect: () => setBulkAction('Delete') }] : []),
              ]} />}
            </div>
            {loading ? <div className="loading-state">Loading services…</div> : !data && loadError ? null : !filteredServices.length ? (
              branchId ? <NextStep title="No services offered at this branch" description="Add an existing active service to this branch. This creates a branch offering and does not duplicate the master service." actionLabel={canManageRelationships && addableServices.length ? 'Add existing service' : null} onAction={openAddExistingService} />
                : <NextStep title="No services found" description={search || branchFilter || statusFilter ? 'Change or clear the current filters.' : 'Create a master service, then configure its branch availability and counter eligibility.'}
                  actionLabel={search || branchFilter || statusFilter ? 'Clear filters' : canEditService ? 'Add service' : null}
                  onAction={search || branchFilter || statusFilter ? clearFilters : canEditService ? () => openServiceForm() : undefined} />
            ) : (
              <TableWrap>
                <thead><tr>
                  {canSelectServices && <th className={styles.selectionCell}><SelectionCheckbox checked={pageSelection.all} mixed={pageSelection.mixed} disabled={!pageIds.length}
                    onChange={(checked) => selection.toggleGroup(pageIds, checked)} label="Select all services on this page" /></th>}
                  <th>Service</th>
                  {branchId ? <><th>Token prefix</th><th>Eligible counters</th></> : <><th>Availability</th><th className="numeric-cell">Eligible counters</th></>}
                  <th>Status</th>
                  {(canEditService || canDeleteService || branchId) && <th className="bulk-action-cell" data-column-label="Actions">Actions</th>}
                </tr></thead>
                <tbody>{visibleRows.map((item) => {
                  const serviceOfferings = offerings.filter((offering) => String(offering.service) === String(item.id));
                  const contextOffering = branchId ? offeringFor(item.id, branchId) : null;
                  const relevantOfferings = branchId ? [contextOffering].filter(Boolean) : serviceOfferings;
                  const eligibleCount = eligibilityComplete ? activeCounterMappingCount(item, relevantOfferings, data.mappings, counters) : null;
                  return <tr
                    key={item.id}
                    className={selection.has(item.id) ? styles.selectedRow : undefined}
                    {...rowActivationProps(
                      canEditService
                        ? () => openServiceForm(item)
                        : branchId && canManageRelationships && contextOffering &&
                          typeof contextOffering.is_active === 'boolean' && !relationshipBusy[`offering:${branchId}`]
                          ? () => openOfferingForm(branchId, item.id, contextOffering)
                          : null,
                      `Edit ${item.name}`,
                    )}
                  >
                    {canSelectServices && <td className={styles.selectionCell}><SelectionCheckbox checked={selection.has(item.id)} onChange={(checked) => selection.toggle(item.id, checked)} label={`Select ${item.name}`} /></td>}
                    <td><button type="button" className={styles.detailLink} onClick={() => showService(item.id)}>{item.name}</button><small className="cell-sub">/{item.slug || '—'} · {item.description || 'No description'}</small></td>
                    {branchId ? <><td><strong className="token-mono">{contextOffering?.token_prefix || '—'}</strong></td><td><div className={styles.badges}><span className={styles.badge}>{eligibleCount ?? '—'} usable</span>{mappings.filter((mapping) => contextOffering && String(mapping.branch_service) === String(contextOffering.id) && mappingAvailability(contextOffering, counterById(mapping.counter), mapping, item) === 'Assigned').map((mapping) => <span className={styles.badge} key={mapping.id}>{counterById(mapping.counter)?.label || `Counter ${counterById(mapping.counter)?.number || '—'}`}</span>)}</div></td></> : <><td><div className={styles.badges}>{serviceOfferings.length ? serviceOfferings.map((offering) => <span key={offering.id} className={styles.badge}>{branchById(offering.branch)?.name || 'Authorized branch'}{offeringAvailability(item, offering) === 'Offered' ? '' : ` · ${offeringAvailability(item, offering)}`}</span>) : <span className={styles.muted}>Not offered</span>}</div></td><td className="numeric-cell">{eligibleCount ?? '—'}</td></>}
                    <td>{branchId ? <StatusPill status={offeringAvailability(item, contextOffering) === 'Offered' ? 'ACTIVE' : offeringAvailability(item, contextOffering) === 'Unknown eligibility' ? 'UNKNOWN' : 'INACTIVE'}>{offeringAvailability(item, contextOffering)}</StatusPill> : <StatusPill status={serviceStatus(item.is_active)} />}</td>
                    {(canEditService || canDeleteService || branchId) && <td><div className="table-actions">
                      <Button size="sm" variant="outline" onClick={() => { showService(item.id); if (branchId) setExpandedEligibility((previous) => ({ ...previous, [branchId]: true })); }}>{branchId ? 'Manage counters' : 'Manage'}</Button>
                      {canEditService && <><Toggle checked={item.is_active === true} disabled={typeof item.is_active !== 'boolean'} label={`Activate ${item.name}`} onChange={(value) => changeService(item, { is_active: value })} /><Button size="sm" variant="outline" onClick={() => openServiceForm(item)}>Edit</Button></>}
                      {canDeleteService && <Button size="sm" variant="danger-outline" icon={Trash2} aria-label={`Delete ${item.name}`} onClick={() => removeService(item)} />}
                    </div></td>}
                  </tr>;
                })}</tbody>
              </TableWrap>
            )}
            {!loading && !!data && filteredServices.length > 0 && <>
              <p className={styles.muted}>Showing {filteredServices.length ? (currentPage - 1) * pageSize + 1 : 0}–{Math.min(currentPage * pageSize, filteredServices.length)} of {filteredServices.length} loaded matches</p>
              <Pagination page={currentPage} setPage={setPage} total={filteredServices.length} pageSize={pageSize} />
            </>}
          </>
        )}
      </Panel>

      {canSelectServices && !!selection.selected.length && !DEMO_MODE && role !== 'STAFF' && ['Activate','Deactivate','Delete'].includes(bulkAction) && <LiveActivation
        key={JSON.stringify([bulkAction,selection.selected])} kind="services" ids={selection.selected} deleteServices={bulkAction==='Delete'} isActive={bulkAction==='Activate'} businessId={businessId}
        onClose={()=>setBulkAction('')} onApplied={async()=>{setBulkAction('');selection.clear();await refresh();}}/>}
      {canSelectServices && !!selection.selected.length && (DEMO_MODE || role === 'STAFF' || !['Activate','Deactivate','Delete'].includes(bulkAction)) && <Modal open={!!bulkAction} onClose={() => setBulkAction('')} title={`${bulkAction} selected · Preview`}>
        <div className={styles.bulkPreview}>
          <div><span>Action</span><strong>{bulkAction} services</strong></div>
          <div><span>Scope</span><strong>{branchFilter ? branchById(branchFilter)?.name || 'Selected authorized branch' : 'All authorized branches'} · Current filters</strong></div>
          <div><span>Selected</span><strong>{selection.selected.length} loaded service records</strong></div>
          <div><span>Known eligible</span><strong>Not established for a bulk mutation</strong></div>
          <div><span>Blocked</span><strong>Requires backend validation</strong></div>
          <div><span>Unknown</span><strong>{selection.selected.length} pending backend validation</strong></div>
          <Stage state="pending">PREVIEW ONLY · No production data changed</Stage>
          <p className={styles.muted}>This preview does not issue individual requests or simulate an atomic bulk operation.</p>
        </div>
        <Button className="preview-close" type="button" variant="outline" onClick={() => setBulkAction('')}>Close preview</Button>
      </Modal>}

      {editing && <Modal open wide={editing.kind === 'service' || editing.kind === 'mapping'} onClose={() => setEditing(null)}
        title={`${editing.mode === 'create' ? 'Add' : 'Edit'} ${editing.kind === 'service' ? 'service' : editing.kind === 'mapping' ? 'counter eligibility' : 'branch offering'}`}
        description={editing.kind === 'service' ? 'Create or update the shared master service. Branch availability and counter eligibility are configured separately after saving.' : editing.kind === 'mapping' ? 'Update this individual counter mapping. Only counters in the selected branch are available.' : 'Save this branch relationship separately from the master service and counter mappings.'}>
        <form className="stack-form" onSubmit={submit}>
          <ErrorNotice error={error} />
          {editing.kind === 'service' ? <>
            <Field label="Service name" required><input required maxLength={100} value={form.name} onChange={(event) => setForm({ ...form, name: event.target.value, slug: editing.mode === 'create' ? slugify(event.target.value) : form.slug })} placeholder="e.g. Blood Test" /></Field>
            <Field label="Service slug" helper="Lowercase letters, numbers and hyphens." required><input required pattern="[a-z0-9-]+" value={form.slug} onChange={(event) => setForm({ ...form, slug: slugify(event.target.value) })} /></Field>
            <Field label="Description"><textarea value={form.description} onChange={(event) => setForm({ ...form, description: event.target.value })} /></Field>
          </> : editing.kind === 'offering' ? <>
            {editing.mode === 'create' && !branchId && <Field label="Branch" required><select required value={form.branch} onChange={(event) => setForm({ ...form, branch: event.target.value })}><option value="">Choose authorized branch</option>{branches.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</select></Field>}
            {editing.mode === 'create' && branchId && <Field label="Branch"><input value={branchById(branchId)?.name || 'Selected branch'} readOnly /></Field>}
            {editing.mode === 'create' && <Field label="Existing service" required><select required value={form.service} onChange={(event) => setForm({ ...form, service: event.target.value })}><option value="">Choose an existing service</option>{services.filter((item) => item.is_active === true && !offerings.some((offering) => String(offering.service) === String(item.id) && String(offering.branch) === String(form.branch))).map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</select></Field>}
            {editing.mode === 'edit' && <Field label="Service"><input value={serviceById(form.service)?.name || 'Selected service'} readOnly /></Field>}
            <Field label="Token prefix" helper="Uppercase A–Z, 1–3 letters. Prefixes must be unique within this branch. Existing tickets issued today may prevent a change." required>
              <input required value={form.token_prefix} maxLength={3} pattern="[A-Z]{1,3}" onChange={(event) => setForm({ ...form, token_prefix: event.target.value.toUpperCase().replace(/[^A-Z]/g, '') })} />
            </Field>
          </> : <>
            <Field label="Branch"><input value={branchById(form.branch)?.name || 'Selected branch'} readOnly /></Field>
            <Field label="Service offering"><input value={serviceById(form.service)?.name || 'Selected service'} readOnly /></Field>
            <Field label="Eligible counter" required><select required value={form.counter} onChange={(event) => setForm({ ...form, counter: event.target.value })}>
              {countersForBranch(form.branch).map((item) => <option key={item.id} value={item.id}>{item.label || `Counter ${item.number}`}</option>)}
            </select></Field>
          </>}
          <FormActions saving={busy} submit={editing.mode === 'create' ? (editing.kind === 'service' ? 'Create service' : 'Add offering') : 'Save changes'} cancel={() => setEditing(null)} />
        </form>
      </Modal>}
    </>
  );
}
