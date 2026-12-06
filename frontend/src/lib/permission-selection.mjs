import { PERMISSION_ACTIONS, PERMISSION_PAGES } from './permissions.mjs';

export function eligiblePermissionPages(action) {
  if (!PERMISSION_ACTIONS.includes(action)) return [];
  return PERMISSION_PAGES.filter((page) => action === 'view' ||
    !['team', 'plan', 'setup', 'reports'].includes(page.key));
}

// Same view dependency as the existing individual permission editor.
// Only eligible cells in the selected column are changed.
export function applyPermissionColumn(previous, action, allowed) {
  const result = { ...previous };
  for (const { key } of eligiblePermissionPages(action)) {
    const next = { ...previous[key], [action]: allowed };
    if (allowed && action !== 'view') next.view = true;
    if (!allowed && action === 'view') {
      next.edit = false;
      next.delete = false;
    }
    result[key] = next;
  }
  return result;
}
