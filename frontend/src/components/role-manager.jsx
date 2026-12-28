'use client';

import { rowActivationProps } from '@/lib/row-activation.mjs';

import { useState } from 'react';
import { Plus, Shield, Trash2 } from 'lucide-react';

import { api, apiAll } from '@/lib/api';
import {
  defaultPermissions,
  normalizePermissions,
  PERMISSION_ACTIONS,
  PERMISSION_PAGES,
} from '@/lib/permissions.mjs';
import { useLive } from '@/hooks/use-live';
import { SelectionCheckbox } from './bulk-selection';
import { eligiblePermissionPages, applyPermissionColumn } from '@/lib/permission-selection.mjs';
import { ManagementSelection, useManagementSelection } from './management-selection';
import {
  Button,
  EmptyState,
  ErrorNotice,
  Field,
  FormActions,
  Modal,
  Notice,
  Panel,
  Pagination,
  TableWrap,
} from '@/components/ui';

const BUILT_IN = [
  { code: 'MANAGER', name: 'Manager' },
  { code: 'STAFF', name: 'Staff' },
];

export function useBusinessRoles(businessId, enabled = true) {
  return useLive(async () => {
    if (!businessId || !enabled) return { roles: [], legacy: false };

    try {
      return { roles: await apiAll('/roles/', { business: businessId }), legacy: false };
    } catch (error) {
      if (error.status !== 404) throw error;
      // Existing Django installs continue to show their original role choices.
      return {
        roles: BUILT_IN.map((role) => ({
          ...role,
          id: null,
          is_system: true,
          permissions: defaultPermissions(role.code),
        })),
        legacy: true,
      };
    }
  }, [businessId, enabled]);
}

export default function RoleManager({
  businessId,
  onRolesChanged,
  rolesData,
  rolesLoading,
  rolesLoadError,
  refreshRoles,
}) {
  const data = rolesData;
  const loading = rolesLoading;
  const loadError = rolesLoadError;
  const refresh = refreshRoles;
  const [editing, setEditing] = useState(null);
  const [name, setName] = useState('');
  const [template, setTemplate] = useState('STAFF');
  const [permissions, setPermissions] = useState(defaultPermissions('STAFF'));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const roles = data?.roles || [];
  const selection = useManagementSelection(roles, {
    enabled: !loading && !loadError && !data?.legacy,
    eligible: (role) => Boolean(role.id) && role.code !== 'OWNER' && !role.is_system,
    scope: `roles:${businessId}`,
  });

  function open(role = null) {
    setError(null);
    setEditing(role || 'new');
    setName(role?.name || '');
    setTemplate(role?.code === 'MANAGER' ? 'MANAGER' : 'STAFF');
    setPermissions(role
      ? normalizePermissions(role.permissions)
      : defaultPermissions('STAFF'));
  }

  function setPermission(page, action, allowed) {
    setPermissions((previous) => {
      const next = { ...previous[page], [action]: allowed };
      if (allowed && action !== 'view') next.view = true;
      if (!allowed && action === 'view') {
        next.edit = false;
        next.delete = false;
      }
      return { ...previous, [page]: next };
    });
  }

  function chooseTemplate(nextTemplate) {
    setTemplate(nextTemplate);
    if (editing === 'new') setPermissions(defaultPermissions(nextTemplate));
  }

  async function save(event) {
    event.preventDefault();
    setBusy(true);
    setError(null);

    try {
      const path = editing === 'new' ? '/roles/' : `/roles/${editing.id}/`;
      await api(path, {
        method: editing === 'new' ? 'POST' : 'PATCH',
        params: { business: businessId },
        data: { name: name.trim(), permissions },
      });
      setEditing(null);
      await refresh();
      onRolesChanged?.();
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  async function remove(role) {
    if (role.code === 'OWNER' || role.is_system) return;
    if (!window.confirm(`Delete the ${role.name} role? Assigned roles cannot be deleted.`)) return;

    try {
      setError(null);
      await api(`/roles/${role.id}/`, {
        method: 'DELETE',
        params: { business: businessId },
      });
      await refresh();
      onRolesChanged?.();
    } catch (err) {
      setError(err);
    }
  }

  return (
    <>
      <ErrorNotice error={loadError || error} onRetry={refresh} />
      {data?.legacy && (
        <Notice>
          Your Django backend has not enabled the Roles API yet. The original
          Manager and Staff roles are shown for reference. New role changes
          require the backend endpoints in the RBAC handoff.
        </Notice>
      )}
      <Panel
        title="Business roles"
        subtitle="Set a role's default page and action permissions. Existing members on that role inherit any changes."
        action={<Button icon={Plus} onClick={() => open()}>Create role</Button>}
      >
        {
          loading
            ? (
              <div className="loading-state">Loading roles…</div>
            )
            : roles.length
              ? (
                <>
                
                <TableWrap>
                  <thead>
                    <tr>
                      {selection.enabled && <th>{selection.header}</th>}
                      <th>Role</th>
                      <th className="numeric-cell">Page access</th>
                      <th>Type</th>
                      <th className="bulk-action-cell" data-column-label="Actions">
                      <ManagementSelection selection={selection} label="custom roles" liveRole={{businessId,onApplied:async()=>{await refresh();onRolesChanged?.();}}} actions={['Delete selected']} />
                    </th>
                    </tr>
                  </thead>
                  <tbody>
                    {selection.rows.map((role) => {
                      const rolePermissions = normalizePermissions(role.permissions);
                      const viewCount = PERMISSION_PAGES.filter(
                        (page) => rolePermissions[page.key].view,
                      ).length;

                      return (
                        <tr
                          key={role.id || role.code}
                          {...rowActivationProps(role.code !== 'OWNER' ? () => open(role) : null, `Edit ${role.name}`)}
                        >
                          {selection.enabled && <td>{selection.checkbox(role.id, `Select ${role.name}`)}</td>}
                          <td className="cell-main">
                            {role.name}
                            <span className="cell-sub">{role.code}</span>
                          </td>
                          <td className="numeric-cell">{viewCount} of {PERMISSION_PAGES.length} pages</td>
                          <td>
                            {role.is_system ? 'Built-in' : 'Custom'}
                          </td>
                          <td>
                            {
                              role.code === 'OWNER'
                                ? (
                                  <span className="hint">Owner access is protected</span>
                                )
                                : (
                                  <div className="table-actions">
                                    <Button variant="outline" size="sm" onClick={() => open(role)}>
                                      Edit permissions
                                    </Button>
                                    {!role.is_system && (
                                      <Button
                                        icon={Trash2}
                                        variant="danger-outline"
                                        size="sm"
                                        aria-label={`Delete role ${role.name}`}
                                        onClick={() => remove(role)}
                                      />
                                    )}
                                  </div>
                                )
                            }
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </TableWrap>
                <Pagination page={selection.page} setPage={selection.setPage} total={roles.length} pageSize={selection.pageSize} />
                </>
              )
              : (
                <EmptyState
                  icon={Shield}
                  title="No roles yet"
                  description="Create a role with access to the pages this team needs."
                />
              )
        }
      </Panel>

      <Modal
        open={Boolean(editing)}
        onClose={() => setEditing(null)}
        title={editing === 'new' ? 'Create a custom role' : `Edit ${editing?.name || 'role'}`}
        description="Role permissions apply to everyone assigned to this role in this business."
        wide
      >
        <form onSubmit={save} className="stack-form">
          <ErrorNotice error={error} />
          <Field label="Role name" required>
            <input
              value={name}
              onChange={(event) => setName(event.target.value)}
              maxLength={80}
              required
              placeholder="e.g. Branch supervisor"
            />
          </Field>
          {editing === 'new' && (
            <Field label="Start with preset permissions">
              <select value={template} onChange={(event) => chooseTemplate(event.target.value)}>
                <option value="STAFF">Staff preset</option>
                <option value="MANAGER">Manager preset</option>
              </select>
            </Field>
          )}

          <div className="permission-matrix-wrap">
            <table className="permission-matrix">
              <thead>
                <tr>
                  <th scope="col">Page</th>
                  {PERMISSION_ACTIONS.map((action) => {
                    const pages = eligiblePermissionPages(action);
                    const checked = pages.filter((page) => permissions[page.key]?.[action] === true).length;
                    return (
                      <th scope="col" key={action}>
                        <label className="permission-check">
                          <SelectionCheckbox
                            label={`Select all ${action} permissions`}
                            checked={pages.length > 0 && checked === pages.length}
                            mixed={checked > 0 && checked < pages.length}
                            disabled={!pages.length || busy}
                            onChange={(allowed) => setPermissions((previous) => applyPermissionColumn(previous, action, allowed))}
                          />
                          <span>{action[0].toUpperCase() + action.slice(1)}</span>
                        </label>
                      </th>
                    );
                  })}
                </tr>
              </thead>
              <tbody>
                {PERMISSION_PAGES.map((page) => (
                  <tr key={page.key}>
                    <th scope="row">{page.label}</th>
                    {PERMISSION_ACTIONS.map((action) => {
                      // Sensitive business ownership operations remain owner-only,
                      // regardless of a configurable role's page permissions.
                      const ownerOnly = ['team', 'plan', 'setup'].includes(page.key) && action !== 'view';
                      return (
                        <td key={action}>
                          <label className="permission-check">
                            <input
                              type="checkbox"
                              checked={permissions[page.key]?.[action] || false}
                              disabled={ownerOnly}
                              onChange={(event) => setPermission(page.key, action, event.target.checked)}
                              aria-label={`${page.label}: ${action}`}
                            />
                            <span className="sr-only">{page.label} {action}</span>
                          </label>
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="hint">
            Edit includes create/update and operational actions (Call Next, Start,
            Complete, No-show, close queue day). Delete is for actual deletion only.
            Team and subscription changes remain owner-only. Reports have no
            edit or delete operations. Backend authorization is mandatory.
          </p>
          <FormActions
            saving={busy}
            cancel={() => setEditing(null)}
            submit={editing === 'new' ? 'Create role' : 'Save permissions'}
          />
        </form>
      </Modal>
    </>
  );
}
