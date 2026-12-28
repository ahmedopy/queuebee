'use client';

import { rowActivationProps } from '@/lib/row-activation.mjs';

import { ErrorAlert } from '@/components/error-toast';
import { useState } from 'react';
import { Copy, KeyRound, Plus, Trash2, Users } from 'lucide-react';

import { useWorkspace } from '@/components/auth-context';
import RoleManager, { useBusinessRoles } from '@/components/role-manager';
import NextStep from '@/components/next-step';
import {
  Button, EmptyState, ErrorNotice, Field, FormActions, Modal,
  Notice, PageHeading, Panel, Pagination, SearchField, StatusPill, TableWrap, Toggle,
} from '@/components/ui';
import { api, apiAll, DEMO_MODE } from '@/lib/api';
import {ShiftsLive} from './operational-live';
import { branchIdsFromMembership } from '@/lib/permissions.mjs';
import { useLive } from '@/hooks/use-live';
import { ManagementSelection, useManagementSelection } from './management-selection';
import { SelectionCheckbox } from './bulk-selection';
import { StaffDetails, ShiftsPreview } from './resource-previews';
import styles from './service-workspace.module.css';

const EMPTY = {
  email: '',
  temporary_password: '',
  role: 'STAFF',
  role_id: '',
  all_branches: false,
  branch_ids: [],
  is_active: true,
};

function memberRole(member) {
  return member.role_code || member.role?.code || member.role || 'STAFF';
}

function memberRoleId(member, roles) {
  return member.role_id || member.role?.id ||
    roles.find((role) => role.code === memberRole(member))?.id || '';
}

function memberEmail(member) {
  return member.email || member.user_email || member.user?.email || `User #${member.user?.id || member.user}`;
}

export default function TeamWorkspace({ branchId = null }) {
  const { business, branchAccessKey } = useWorkspace();
  return <Staff key={JSON.stringify([business?.id, branchAccessKey, branchId])} branchId={branchId} />;
}

function Staff({ branchId }) {
  const { business, role, can, refreshAccess, canAccessBranch, branchAccessKey } = useWorkspace();
  const businessId = business?.id;
  const isOwner = role === 'OWNER';
  const canView = can('team', 'view') && (!branchId || (can('branches', 'view') && canAccessBranch(branchId)));
  const [tab, setTab] = useState('members');
  const [editing, setEditing] = useState(null);
  const [form, setForm] = useState(EMPTY);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [filter, setFilter] = useState('');
  const [created, setCreated] = useState(null);
  const [search, setSearch] = useState('');
  const [branchFilter, setBranchFilter] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [detailId, setDetailId] = useState(null);

  const { data, loading, error: loadError, refresh } = useLive(async () => {
    if (!businessId || !canView) return { members: [], branches: [] };
    const [members, branches] = await Promise.all([
      apiAll('/memberships/', { business: businessId }),
      apiAll('/branches/', { business: businessId }),
    ]);
    return { members, branches };
  }, [businessId, role, canView, branchAccessKey, branchId]);

  const {
    data: rolesData,
    error: rolesError,
    loading: rolesLoading,
    refresh: refreshRoles,
  } = useBusinessRoles(businessId, isOwner && canView);

  const roles = rolesData?.roles || [];
  const legacy = rolesData?.legacy === true;
  const branches = data?.branches || [];
  const visibleBranches = branches.filter((branch) => canAccessBranch(branch.id));
  const members = (data?.members || []).filter((member) => {
    const ids = branchIdsFromMembership(member);
    const target = branchId || branchFilter;
    return (!filter || memberRole(member) === filter) &&
      (!target || ids === null || ids.some((id) => String(id) === String(target))) &&
      (!statusFilter || Boolean(member.is_active) === (statusFilter === 'active')) &&
      `${memberEmail(member)} ${member.name || member.user?.name || ''}`.toLowerCase().includes(search.trim().toLowerCase());
  });
  const selection = useManagementSelection(members, {
    enabled: isOwner && canView && !loading && !loadError,
    eligible: (member) => memberRole(member) !== 'OWNER',
    scope: JSON.stringify([businessId, branchAccessKey, branchId, branchFilter, filter, search, statusFilter, tab, detailId]),
  });
  const detail = members.find((member) => String(member.id) === detailId);
  const selectedBranchCount = branches.filter((branch) => form.branch_ids.some((id) => String(id) === String(branch.id))).length;
  const businessCode = business?.business_code || '';

  const branchesLabel = (member) => {
    const ids = branchIdsFromMembership(member);
    if (member.all_branches === true || ids === null) return 'All branches';
    if (!ids.length) return 'No branches';
    return ids.map((id) =>
      branches.find((branch) => String(branch.id) === String(id))?.name || `Branch #${id}`,
    ).join(', ');
  };

  function open(member = null) {
    setError(null);
    setCreated(null);
    setEditing(member || 'new');
    setForm(member ? {
      email: memberEmail(member),
      temporary_password: '',
      role: memberRole(member),
      role_id: String(memberRoleId(member, roles)),
      all_branches: member.all_branches === true || branchIdsFromMembership(member) === null,
      branch_ids: branchIdsFromMembership(member) || [],
      is_active: member.is_active,
    } : {
      ...EMPTY,
      role_id: String(roles.find((item) => item.code === 'STAFF')?.id || ''),
      branch_ids: branchId ? [Number(branchId)] : [],
    });
  }

  function selectRole(code) {
    const selected = roles.find((item) => item.code === code);
    setForm((current) => ({
      ...current,
      role: code,
      role_id: selected?.id ? String(selected.id) : '',
    }));
  }

  function toggleBranch(id, checked) {
    setForm((current) => ({
      ...current,
      branch_ids: checked
        ? [...current.branch_ids, id]
        : current.branch_ids.filter((item) => String(item) !== String(id)),
    }));
  }

  async function save(event) {
    event.preventDefault();
    setBusy(true);
    setError(null);

    try {
      if (
        legacy &&
        (form.all_branches || !form.branch_ids.length)
      ) {
        throw new Error(
          'Explicit all-branch or unassigned access requires the v9 backend.'
        );
      }

      // Legacy memberships accept one branch only. Never silently save the
      // first selected branch while discarding the other selections.
      if (legacy && !form.all_branches && form.branch_ids.length > 1) {
        throw new Error(
          'Multiple branches cannot be saved with the current backend. ' +
          'Implement the v9 Roles API and membership branch_ids support first.',
        );
      }

      // Old Django remains compatible until /roles/ and multi-branch APIs ship.
      const payload = legacy ? {
        role: form.role,
        branch: form.all_branches ? null : (form.branch_ids[0] ?? null),
      } : {
        role_id: form.role_id ? Number(form.role_id) : null,
        role: form.role,
        all_branches: form.all_branches,
        branch_ids: form.all_branches ? [] : form.branch_ids.map(Number),
      };

      if (editing === 'new') {
        payload.email = form.email.trim().toLowerCase();
        payload.temporary_password = form.temporary_password;
        if (payload.temporary_password.length < 8) {
          throw new Error('Temporary password must have at least 8 characters.');
        }
        await api('/memberships/', {
          method: 'POST',
          params: { business: businessId },
          data: payload,
        });
        setCreated({
          email: payload.email,
          password: payload.temporary_password,
          role: form.role,
        });
      } else {
        payload.is_active = form.is_active;
        await api(`/memberships/${editing.id}/`, {
          method: 'PATCH',
          params: { business: businessId },
          data: payload,
        });
      }

      setEditing(null);
      await refresh();
      refreshAccess();
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  async function change(member, isActive) {
    try {
      setError(null);
      await api(`/memberships/${member.id}/`, {
        method: 'PATCH',
        params: { business: businessId },
        data: { is_active: isActive },
      });
      await refresh();
    } catch (err) {
      setError(err);
    }
  }

  async function remove(member) {
    if (memberRole(member) === 'OWNER') return;
    if (!window.confirm('Remove this team member’s access?')) return;

    try {
      setError(null);
      await api(`/memberships/${member.id}/`, {
        method: 'DELETE',
        params: { business: businessId },
      });
      await refresh();
    } catch (err) {
      setError(err);
    }
  }

  if (!canView) {
    return <>
      {!branchId && <PageHeading title="Team members" />}
      <Notice>You do not have permission to view team members.</Notice>
    </>;
  }

  return (
    <>
      {!branchId && <PageHeading title="Team members" />}
      <ErrorNotice error={error || loadError || rolesError} onRetry={refresh} />

      {isOwner && (
        <div className="compact-toolbar team-toolbar">
          <div className="pill-tabs" role="tablist" aria-label="Team management">
            <button
              type="button"
              role="tab"
              aria-selected={tab === 'members'}
              className={tab === 'members' ? 'active' : ''}
              onClick={() => setTab('members')}
            >
              Members
            </button>
            {!branchId && <button
              type="button"
              role="tab"
              aria-selected={tab === 'roles'}
              className={tab === 'roles' ? 'active' : ''}
              onClick={() => setTab('roles')}
            >
              Roles & permissions
            </button>}
            <button type="button" role="tab" aria-selected={tab === 'shifts'} className={tab === 'shifts' ? 'active' : ''}
              onClick={() => { setTab('shifts'); setDetailId(null); }}>Shifts</button>
          </div>
          {tab === 'members' && detail && (
            <Button size="sm" icon={Plus} onClick={() => open()}>
              Create team account
            </Button>
          )}
        </div>
      )}

      {
        isOwner && tab === 'roles' && !branchId
          ? (
            <RoleManager
              businessId={businessId}
              rolesData={rolesData}
              rolesLoading={rolesLoading}
              rolesLoadError={rolesError}
              refreshRoles={refreshRoles}
              onRolesChanged={() => {
                refresh();
                refreshAccess();
              }}
            />
          )
          : isOwner && tab === 'shifts' ? (
            DEMO_MODE ? <ShiftsPreview branches={visibleBranches.filter((branch) => !branchId || String(branch.id) === String(branchId))} /> : <ShiftsLive branches={visibleBranches.filter((branch) => !branchId || String(branch.id) === String(branchId))} />
          ) : (
            <>
              {isOwner && businessCode && (
                <div className="team-code-panel">
                  <div className="team-code-icon">
                    <KeyRound size={19} />
                  </div>
                  <div>
                    <span>Your business login code</span>
                    <strong>{businessCode}</strong>
                    <small>Share with team members along with their email and temporary password.</small>
                  </div>
                  <Button
                    variant="outline"
                    size="sm"
                    icon={Copy}
                    onClick={() => navigator.clipboard.writeText(businessCode)}
                  >Copy</Button>
                </div>
              )}

              {created && (
                <div className="team-created-card" role="status">
                  <div>
                    <strong>Account created — share these details securely</strong>
                    <p>Email: <b>{created.email}</b> · Role: <b>{created.role}</b>
                    </p>
                    <p>Business code: <b>{businessCode}</b> · Temporary password: <b>{created.password}</b>
                    </p>
                    <p>This password is shown here only once and must be changed at first login.</p>
                  </div>
                  <Button
                    variant="outline"
                    size="sm"
                    icon={Copy}
                    onClick={() => navigator.clipboard.writeText(`QueueBee login\nBusiness code: ${businessCode}\nEmail: ${created.email}\nTemporary password: ${created.password}\nURL: ${window.location.origin}/login`)}
                  >Copy login details</Button>
                  <button
                    type="button"
                    className="icon-button"
                    aria-label="Dismiss login details"
                    onClick={() => setCreated(null)}
                  >×</button>
                </div>
              )}

              {isOwner && !loading && !loadError && (data?.members || []).filter(
                (member) => memberRole(member) !== 'OWNER',
              ).length === 0 && (
                  <NextStep
                    compact
                    title="Bring your team onboard"
                    description="Create a staff or manager login, assign a role and choose their branches."
                    actionLabel="Create team account"
                    onAction={() => open()}
                  />
                )}

              {detail ? <StaffDetails key={detail.id} member={detail} email={memberEmail(detail)}
                roleName={detail.role_name || memberRole(detail)} branchesLabel={branchesLabel(detail)}
                branches={visibleBranches.filter(branch => (branchIdsFromMembership(detail) === null || branchIdsFromMembership(detail).some(id => String(id) === String(branch.id))) && (!branchId || String(branch.id) === String(branchId)))}
                canEdit={isOwner && memberRole(detail) !== 'OWNER'} onBack={() => setDetailId(null)}
                onEdit={() => open(detail)} /> : <Panel
                title={branchId ? 'Branch team' : 'Business team'}
                action={
                  <div className="record-toolbar">
                  <SearchField value={search} onChange={setSearch} placeholder="Search members…" />
                  {!branchId && <select className="filter-select" aria-label="Filter team branch" value={branchFilter} onChange={(event) => setBranchFilter(event.target.value)}>
                    <option value="">All branches</option>
                    {visibleBranches.map((branch) => <option key={branch.id} value={branch.id}>{branch.name}</option>)}
                  </select>}
                  <select className="filter-select" aria-label="Filter member status" value={statusFilter} onChange={(event) => setStatusFilter(event.target.value)}>
                    <option value="">All status</option><option value="active">Active</option><option value="inactive">Inactive</option>
                  </select>
                  <select
                    className="filter-select"
                    value={filter}
                    onChange={(event) => setFilter(event.target.value)}
                    aria-label="Filter role"
                  >
                    <option value="">All roles</option>
                    <option value="OWNER">Owner</option>
                    {roles.filter((role) => role.code !== 'OWNER')
                      .map((role) => (
                        <option key={role.id || role.code} value={role.code}>{role.name}</option>
                      ))}
                  </select>
                  {isOwner && tab === 'members' && (
                    <Button size="sm" icon={Plus} onClick={() => open()}>
                      Create team account
                    </Button>
                  )}
                  </div>
                }
              >
                
                {
                  loading
                    ? <div className="loading-state">Loading team…</div>
                    : !members.length
                      ? (
                        <EmptyState
                          icon={Users}
                          title="No team members"
                          description="Create a team account to get started."
                        />
                      )
                      : (
                        <>
                        <TableWrap>
                          <thead>
                            <tr>
                              {selection.enabled && <th className={styles.selectionCell}>{selection.header}</th>}
                              <th>Member</th>
                              <th>Role</th>
                              <th>Branch access</th>
                              <th>Status</th>
                              {isOwner && <th className="bulk-action-cell" data-column-label="Actions">
                      <ManagementSelection selection={selection} label="members" liveTeam={{businessId,branches:visibleBranches,roles,onApplied:async()=>{await refresh();await refreshAccess();}}} actions={['Assign branches', 'Assign role', 'Activate selected', 'Deactivate selected']} />
                    </th>}
                            </tr>
                          </thead>
                          <tbody>
                            {selection.rows.map((member) => (
                              <tr
                                key={member.id}
                                className={selection.has(member.id) ? styles.selectedRow : undefined}
                                {...rowActivationProps(isOwner && memberRole(member) !== 'OWNER' ? () => open(member) : null, `Edit ${memberEmail(member)}`)}
                              >
                                {selection.enabled && <td>{selection.checkbox(member.id, `Select ${memberEmail(member)}`)}</td>}
                                <td className="cell-main">
                                  <button type="button" className={styles.detailLink} onClick={() => setDetailId(String(member.id))}>
                                    {memberEmail(member)}
                                  </button>
                                  <span className="cell-sub">Membership #{member.id}</span>
                                </td>
                                <td>
                                  <span className="tag">
                                    {member.role_name || roles.find((item) => item.code === memberRole(member))?.name || memberRole(member)}
                                  </span>
                                </td>
                                <td>
                                  {branchesLabel(member)}
                                </td>
                                <td>
                                  <StatusPill status={member.is_active ? 'ACTIVE' : 'INACTIVE'} />
                                </td>
                                {isOwner && <td>
                                  {
                                    memberRole(member) === 'OWNER'
                                      ? <span className="hint">Protected owner</span>
                                      : (
                                        <div className="table-actions">
                                          <Toggle
                                            checked={member.is_active}
                                            onChange={(value) => change(member, value)}
                                            label="Active membership"
                                          />
                                          <Button variant="outline" size="sm" onClick={() => open(member)}>Edit</Button>
                                          <Button
                                            variant="danger-outline"
                                            icon={Trash2}
                                            size="sm"
                                            onClick={() => remove(member)}
                                            aria-label={`Remove ${memberEmail(member)}`}
                                          />
                                        </div>
                                      )
                                  }
                                </td>}
                              </tr>
                            ))}
                          </tbody>
                        </TableWrap>
                        <Pagination page={selection.page} setPage={selection.setPage} total={members.length} pageSize={selection.pageSize} />
                        </>
                      )
                }
              </Panel>}
            </>
          )
      }

      {isOwner && (
        <Modal
          open={Boolean(editing)}
          onClose={() => setEditing(null)}
          title={editing === 'new' ? 'Create team account' : 'Edit team member'}
          description={editing === 'new' ? 'Create a staff or manager login.' : 'Update role and branch access.'}
        >
          <form onSubmit={save} className="stack-form">
            <ErrorNotice error={error} />
            <Field label="Email" required>
              {
                editing === 'new'
                  ? (
                    <input
                      type="email"
                      required
                      value={form.email}
                      onChange={(event) => setForm({ ...form, email: event.target.value })}
                      placeholder="staff@business.com"
                      autoComplete="off"
                    />
                  )
                  : (
                    <input readOnly disabled value={form.email} />
                  )
              }
            </Field>
            {editing === 'new' && (
              <Field
                label="Temporary password"
                helper="At least 8 characters. The member must change it on first login."
                required
              >
                <input
                  type="text"
                  required
                  minLength={8}
                  value={form.temporary_password}
                  onChange={(event) => setForm({ ...form, temporary_password: event.target.value })}
                  autoComplete="off"
                  placeholder="Set a temporary password"
                />
              </Field>
            )}
            <Field label="Role" required>
              <select value={form.role} onChange={(event) => selectRole(event.target.value)}>
                {roles.filter((item) => item.code !== 'OWNER')
                  .map((item) => (
                    <option key={item.id || item.code} value={item.code}>{item.name}</option>
                  ))}
              </select>
            </Field>
            <fieldset className="branch-access-fieldset">
              <legend className="field-label">Branch access</legend>

              <label className="branch-access-option">
                <input
                  type="checkbox"
                  checked={form.all_branches}
                  onChange={(event) => setForm((current) => ({
                    ...current,
                    all_branches: event.target.checked,
                  }))}
                />
                All branches (including new branches)
              </label>

              {!form.all_branches && form.branch_ids.length === 0 && (
                <p className="hint" role="status">
                  No branches assigned. This member will not be able
                  to access branch-scoped resources or operate queues.
                </p>
              )}

              {
                form.all_branches
                  ? (
                    <p className="hint">
                      Uncheck All branches to choose specific locations.
                    </p>
                  )
                  : branches.length === 0
                    ? (
                      <p className="hint">No branches are available for this business.</p>
                    )
                    : (
                      <>
                      <label className="branch-access-option">
                        <SelectionCheckbox label="Select all currently listed branches"
                          checked={selectedBranchCount === branches.length}
                          mixed={selectedBranchCount > 0 && selectedBranchCount < branches.length}
                          onChange={(checked) => setForm((current) => ({ ...current, branch_ids: checked ? branches.map((branch) => Number(branch.id)) : [] }))} />
                        Select all current branches (not future branches)
                      </label>
                      {branches.map((branch) => (
                        <label key={branch.id} className="branch-access-option">
                          <input
                            type="checkbox"
                            checked={form.branch_ids.some(
                              (id) => String(id) === String(branch.id),
                            )}
                            onChange={(event) => toggleBranch(
                              Number(branch.id),
                              event.target.checked,
                            )}
                          />
                          {branch.name}
                        </label>
                      ))}
                      </>
                    )
              }

              {legacy && (
                <p className="hint" role="status">
                  Your current backend supports one selected branch or All branches.
                  Saving multiple specific branches requires the v9 Roles API
                  and multi-branch Membership API.
                </p>
              )}

              {legacy && !form.all_branches && form.branch_ids.length > 1 && (
                <ErrorAlert className="notice notice-warn" message="Multiple branches cannot be saved until your backend supports branch_ids.">
                  Multiple branches selected. They cannot be saved until your
                  backend supports branch_ids.
                </ErrorAlert>
              )}
            </fieldset>
            <FormActions
              cancel={() => setEditing(null)}
              saving={busy}
              submit={editing === 'new' ? 'Create login' : 'Save changes'}
            />
          </form>
        </Modal>
      )}
    </>
  );
}
