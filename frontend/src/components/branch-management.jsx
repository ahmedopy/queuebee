
'use client';

import { rowActivationProps } from '@/lib/row-activation.mjs';

import { ErrorAlert } from '@/components/error-toast';
import { useState } from 'react';
import Link from 'next/link';
import dynamic from 'next/dynamic';
import {
  ArrowRight,
  Building2,
  ExternalLink,
  MapPin,
  Plus,
  QrCode,
  Trash2,
} from 'lucide-react';

import { useWorkspace } from '@/components/auth-context';
import QRCard from '@/components/qr-card';
import NextStep from '@/components/next-step';
import {
  Button,
  EmptyState,
  ErrorNotice,
  Field,
  FormActions,
  Modal,
  PageHeading,
  Panel,
  SearchField,
  StatusPill,
  TableWrap,
  Toggle,
} from '@/components/ui';
import { api, apiAll, DEMO_MODE } from '@/lib/api';
import { slugify } from '@/lib/format.mjs';
import BranchWorkspace from './branch-workspace';
import LiveActivation from './live-activation';
import { BulkActions, SelectionCheckbox, useBulkSelection } from './bulk-selection';
import { assignedToBranch, belongsToBranch, useBranchResources } from './branch-resources';
import styles from './branch-workspace.module.css';
import { useLive } from '@/hooks/use-live';

const BranchCreatePreview = dynamic(() => import('./branch-create-preview'));
const BranchCreateLive = dynamic(() => import('./branch-create-live'));

export default function BranchManagement({ branchId, section }) {
  const { business, branchAccessKey, can } = useWorkspace();
  const scope = JSON.stringify([
    business?.id,
    branchAccessKey,
    branchId || 'list',
    can('branches', 'view'),
    can('branches', 'edit'),
    can('branches', 'delete'),
  ]);

  return <Branches key={scope} branchId={branchId} section={section} />;
}

function Branches({ branchId, section }) {
  const {
    business,
    role,
    branchScope,
    can,
    canAccessBranch,
    branchAccessKey,
    access,
  } = useWorkspace();

  const id = business?.id;
  const [search, setSearch] = useState('');
  const [filter, setFilter] = useState('all');
  const [batchPreview, setBatchPreview] = useState(null);
  const [createPreview, setCreatePreview] = useState(null);
  const [editing, setEditing] = useState(null);
  const [qr, setQr] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [form, setForm] = useState({
    name: '',
    slug: '',
    address: '',
  });

  const canView = can('branches', 'view');
  const canEdit = can('branches', 'edit');
  const canDelete = can('branches', 'delete');
  const detailAllowed = !branchId || canAccessBranch(branchId);

  const canCreateBranch =
    canEdit &&
    (role === 'OWNER' || access?.allBranches === true);

  const {
    data,
    loading,
    error: loadError,
    refresh,
  } = useLive(
    () =>
      !id || !canView || !detailAllowed
        ? Promise.resolve([])
        : apiAll('/branches/', { business: id }),
    [id, role, branchAccessKey, canView, detailAllowed],
  );

  const rows = (data || []).filter(
    (branch) =>
      canAccessBranch(branch.id) &&
      (!search || branch.name.toLowerCase().includes(search.toLowerCase())) &&
      (filter === 'all' || String(branch.is_active) === filter),
  );

  const resources = useBranchResources(null, branchId ? 'none' : 'listing');
  const selection = useBulkSelection(
    !branchId && canView && canEdit && !loading && !loadError
      ? rows.map((row) => row.id)
      : [],
    JSON.stringify([id, branchAccessKey, search, filter, canEdit]),
  );
  const selectedRows = rows.filter((row) => selection.has(row.id));
  const selectedBranch = branchId && rows.find((row) => String(row.id) === String(branchId));
  const canSeeServices = can('services', 'view');
  const canSeeCounters = can('counters', 'view');
  const canSeeTeam = can('team', 'view');
  const countFor = (records, predicate) => Array.isArray(records)
    ? records.filter(predicate).length
    : '—';

  const open = (row) => {
    setEditing(row || 'new');
    setError(null);
    setForm(
      row
        ? {
          name: row.name,
          slug: row.slug,
          address: row.address || '',
        }
        : { name: '', slug: '', address: '' },
    );
  };

  async function save(event) {
    event.preventDefault();
    setBusy(true);
    setError(null);

    try {
      const body = {
        name: form.name,
        slug: form.slug,
        address: form.address,
      };

      if (editing === 'new') {
        await api(!DEMO_MODE && role === 'OWNER' ? '/branches/create-draft/' : '/branches/', {
          method: 'POST',
          params: { business: id },
          data: body,
        });
      } else {
        await api(`/branches/${editing.id}/`, {
          method: 'PATCH',
          params: { business: id },
          data: body,
        });
      }

      setEditing(null);
      await refresh();
    } catch (error) {
      setError(error);
    } finally {
      setBusy(false);
    }
  }

  async function change(row, patch) {
    setError(null);

    try {
      await api(`/branches/${row.id}/`, {
        method: 'PATCH',
        params: { business: id },
        data: patch,
      });
      refresh();
    } catch (error) {
      setError(error);
    }
  }

  async function remove(row) {
    if (
      !confirm(
        `Delete ${row.name}? If there is any history, the backend will reject deletion. Deactivating is usually safer.`,
      )
    ) {
      return;
    }

    try {
      await api(`/branches/${row.id}/`, {
        method: 'DELETE',
        params: { business: id },
      });
      refresh();
    } catch (error) {
      setError(error);
    }
  }

  if (!canView || !detailAllowed) {
    return (
      <>
        <PageHeading title="Branches" />
        <Panel title="Branch unavailable">
          <p>You do not have access to this branch.</p>
          <Link href="/app/branches" className="btn btn-outline btn-sm">Back to branches</Link>
        </Panel>
      </>
    );
  }

  return (
    <>
      <PageHeading title={selectedBranch?.name || 'Branches'} />

      <ErrorNotice error={error || loadError} onRetry={refresh} />

      {branchId ? (
        loading ? (
          <Panel title="Branch workspace"><div className="loading-state">Loading branch…</div></Panel>
        ) : selectedBranch && !loadError ? (
          <BranchWorkspace
            branch={selectedBranch}
            requestedSection={section}
            onEdit={() => open(selectedBranch)}
            onQr={() => setQr(selectedBranch)}
          />
        ) : (
          <Panel title="Branch unavailable">
            <p>This branch could not be loaded or is no longer accessible.</p>
            <Link href="/app/branches" className="btn btn-outline btn-sm">Back to branches</Link>
          </Panel>
        )
      ) : (
        <Panel
          title="Branches"
          action={
            <div className="record-toolbar">
              <SearchField
                value={search}
                onChange={(value) => {
                  setBatchPreview(null);
                  setSearch(value);
                }}
                placeholder="Search branches"
              />
              <select
                className="filter-select"
                aria-label="Active status"
                value={filter}
                onChange={(event) => {
                  setBatchPreview(null);
                  setFilter(event.target.value);
                }}
              >
                <option value="all">All statuses</option>
                <option value="true">Active</option>
                <option value="false">Inactive</option>
              </select>
              {
                canCreateBranch
                  ? (
                    <>
                      <Button size="sm" icon={Plus} onClick={() => open(null)}>
                        Add branch
                      </Button>
                      <select
                        className="filter-select"
                        aria-label="More branch creation options (preview)"
                        value=""
                        disabled={loading || Boolean(loadError)}
                        onChange={(event) => setCreatePreview(event.target.value || null)}
                      >
                        <option value="">More creation options</option>
                        <option value="template">From template</option>
                        <option value="import">Import CSV / Excel</option>
                        <option value="clone">Clone branch</option>
                      </select>
                    </>
                  )
                  : null
              }
            </div>
          }
        >
          {resources.failures && (canSeeServices || canSeeCounters || canSeeTeam) && (
            <ErrorAlert message="Some resource counts are unavailable." className={styles.previewText}>Some resource counts are unavailable. <Button size="sm" variant="ghost" onClick={resources.refresh}>Retry counts</Button></ErrorAlert>
          )}
          {
            loading
              ? (
                <div className="loading-state">Loading branches…</div>
              )
              : !rows.length
                ? (
                  <EmptyState
                    icon={Building2}
                    title={
                      search || filter !== 'all'
                        ? 'No matching branches'
                        : 'No branches yet'
                    }
                    description={
                      search || filter !== 'all'
                        ? 'Try clearing the current filters.'
                        : canCreateBranch
                          ? 'Create your first branch so customers can join a queue.'
                          : 'Ask your owner to configure branch access.'
                    }
                    action={
                      search || filter !== 'all'
                        ? (
                          <Button
                            onClick={() => {
                              setSearch('');
                              setFilter('all');
                            }}
                            variant="outline"
                          >
                            Clear filters
                          </Button>
                        )
                        : canCreateBranch
                          ? (
                            <Button onClick={() => open(null)} icon={Plus}>
                              Create branch
                            </Button>
                          )
                          : null
                    }
                  />
                )
                : (
                  <div className={styles.branchTable}>
                    <TableWrap>
                      <thead>
                        <tr>
                          {canEdit && (
                            <th scope="col" className={styles.selectionCell}>
                              <SelectionCheckbox
                                checked={selection.all}
                                mixed={selection.mixed}
                                disabled={!selection.total}
                                label="Select all loaded branches"
                                onChange={selection.selectAll}
                              />
                            </th>
                          )}
                          <th>Branch</th>
                          <th>Address</th>
                          <th>Status</th>
                          {canSeeServices && <th className="numeric-cell">Services</th>}
                          {canSeeCounters && <th className="numeric-cell">Counters</th>}
                          {canSeeTeam && <th className="numeric-cell">Team</th>}
                          <th>QR &amp; queue</th>
                          {(canEdit || canDelete) && (
                            <th className="bulk-action-cell" data-column-label="Manage">
                              {canEdit && selectedRows.length > 0 ? (
                                <BulkActions
                                  selection={selection}
                                  actions={[
                                    { label: DEMO_MODE || role==='STAFF' ? 'Activate selected · Preview' : 'Activate selected', onSelect: () => setBatchPreview('activate') },
                                    { label: DEMO_MODE || role==='STAFF' ? 'Deactivate selected · Preview' : 'Deactivate selected', onSelect: () => setBatchPreview('deactivate') },
                                  ]}
                                />
                              ) : 'Manage'}
                            </th>
                          )}
                        </tr>
                      </thead>
                      <tbody>
                        {rows.map((row) => (
                          <tr
                            key={row.id}
                            className={selection.has(row.id) ? styles.selectedRow : undefined}
                            {...rowActivationProps(canEdit ? () => open(row) : null, `Edit ${row.name}`)}
                          >
                            {canEdit && (
                              <td className={styles.selectionCell}>
                                <SelectionCheckbox
                                  checked={selection.has(row.id)}
                                  disabled={!selection.total}
                                  onChange={(checked) => selection.toggle(row.id, checked)}
                                  label={`Select ${row.name}`}
                                />
                              </td>
                            )}
                            <td>
                              <div className={styles.branchIdentity}>
                                <span className={styles.branchIcon}><Building2 size={17} aria-hidden="true" /></span>
                                <div>
                                  <Link className={styles.branchLink} href={`/app/branches/${encodeURIComponent(row.id)}`}>
                                    {row.name}
                                  </Link>
                                  <span className="cell-sub">/{row.slug}</span>
                                </div>
                              </div>
                            </td>
                            <td>
                              {row.address || 'No address set'}
                            </td>
                            <td>
                              <StatusPill
                                status={row.is_active ? 'ACTIVE' : 'INACTIVE'}
                              />
                            </td>
                            {canSeeServices && <td className={`${styles.count} numeric-cell`}>{countFor(resources.offerings, (item) => belongsToBranch(item, row.id))}</td>}
                            {canSeeCounters && <td className={`${styles.count} numeric-cell`}>{countFor(resources.counters, (item) => belongsToBranch(item, row.id))}</td>}
                            {canSeeTeam && <td className={`${styles.count} numeric-cell`}>{countFor(resources.members, (item) => item.is_active === true && assignedToBranch(item, row.id))}</td>}
                            <td>
                              <div className="table-actions">
                                <Button
                                  variant="outline"
                                  size="sm"
                                  icon={QrCode}
                                  onClick={() => setQr(row)}
                                >
                                  QR code
                                </Button>
                                {can('queue', 'view') && (
                                  <Link
                                    href={`/app/queue?branch=${row.id}`}
                                    className="btn btn-ghost btn-sm"
                                  >
                                    Queue <ArrowRight size={13} />
                                  </Link>
                                )}
                              </div>
                            </td>
                            {(canEdit || canDelete) && (
                              <td>
                                <div className="table-actions">
                                  {canEdit && (
                                    <>
                                      <Toggle
                                        checked={row.is_active}
                                        onChange={(value) =>
                                          change(row, { is_active: value })
                                        }
                                        label={`Activate ${row.name}`}
                                      />
                                      <Button
                                        variant="outline"
                                        size="sm"
                                        onClick={() => open(row)}
                                      >
                                        Edit
                                      </Button>
                                    </>
                                  )}
                                  {canDelete && (
                                    <Button
                                      variant="danger-outline"
                                      size="sm"
                                      icon={Trash2}
                                      onClick={() => remove(row)}
                                      aria-label={`Delete ${row.name}`}
                                    />
                                  )}
                                </div>
                              </td>
                            )}
                          </tr>
                        ))}
                      </tbody>
                    </TableWrap>
                    <div className={styles.tableFooter}>Showing 1–{rows.length} of {rows.length} loaded matching branches</div>
                  </div>
                )
          }
        </Panel>
      )}

      {canCreateBranch && !branchId && createPreview && !loading && !loadError && (
        !DEMO_MODE && role === 'OWNER' ?
          <BranchCreateLive key={createPreview} mode={createPreview} branches={(data || []).filter((branch) => canAccessBranch(branch.id))}
            onClose={() => setCreatePreview(null)} onApplied={async () => {setCreatePreview(null); await refresh();}} /> :
          <BranchCreatePreview key={createPreview} mode={createPreview} branches={(data || []).filter((branch) => canAccessBranch(branch.id))}
            onClose={() => setCreatePreview(null)} />
      )}

      {canEdit && !branchId && batchPreview && selectedRows.length>0 && !DEMO_MODE && role!=='STAFF' && <LiveActivation key={JSON.stringify([batchPreview,selection.selected])} kind="branches" ids={selectedRows.map(row=>row.id)} isActive={batchPreview==='activate'} businessId={id} onClose={()=>setBatchPreview(null)} onApplied={async()=>{setBatchPreview(null);selection.clear();await refresh();}}/>}
      {canEdit && !branchId && (DEMO_MODE || role==='STAFF') && (
        <Modal
          open={Boolean(batchPreview && selectedRows.length)}
          onClose={() => setBatchPreview(null)}
          title={`${batchPreview === 'activate' ? 'Activate' : 'Deactivate'} selected branches — preview only`}
          description="No changes will be saved. Bulk operations require backend integration."
        >
          <p className={styles.previewText}>
            {selectedRows.length} selected loaded matching branches. The backend must validate plan limits, current tickets and authorization before any bulk change.
          </p>
          <ul className={styles.previewList}>
            {selectedRows.map((row) => (
              <li key={row.id}>
                {row.name} — {row.is_active === (batchPreview === 'activate') ? 'Already in target state' : 'Requires backend validation'}
              </li>
            ))}
          </ul>
          <Button className="preview-close" type="button" variant="outline" onClick={() => setBatchPreview(null)}>Close preview</Button>
        </Modal>
      )}

      {canEdit && (
        <Modal
          open={!!editing}
          onClose={() => setEditing(null)}
          title={editing === 'new' ? 'Add a new branch' : 'Edit branch'}
          description="Each branch receives a unique customer check-in link."
        >
          <form className="stack-form" onSubmit={save}>
            <ErrorNotice error={error} />
            <Field label="Branch name" required>
              <input
                required
                maxLength={100}
                value={form.name}
                onChange={(event) =>
                  setForm({
                    ...form,
                    name: event.target.value,
                    slug:
                      editing === 'new'
                        ? slugify(event.target.value)
                        : form.slug,
                  })
                }
                placeholder="e.g. Dhanmondi Branch"
              />
            </Field>
            <Field label="Branch slug" required>
              <input
                required
                pattern="[a-z0-9-]+"
                value={form.slug}
                onChange={(event) =>
                  setForm({
                    ...form,
                    slug: slugify(event.target.value),
                  })
                }
              />
            </Field>
            <Field label="Address (optional)">
              <input
                maxLength={200}
                value={form.address}
                onChange={(event) =>
                  setForm({ ...form, address: event.target.value })
                }
                placeholder="Street, city"
              />
            </Field>
            <FormActions
              saving={busy}
              submit={editing === 'new' ? 'Create branch' : 'Save changes'}
              cancel={() => setEditing(null)}
            />
          </form>
        </Modal>
      )}

      <Modal
        open={!!qr}
        wide
        title={`${qr?.name || 'Branch'} · Customer QR`}
        onClose={() => setQr(null)}
        description="Share this with visitors to let them join digitally."
      >
        {qr && (
          <QRCard
            name={qr.name}
            path={`/q/${business?.slug}/${qr.slug}`}
          />
        )}
      </Modal>
    </>
  );
}
