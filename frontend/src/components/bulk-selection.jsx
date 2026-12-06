'use client';

import { useEffect, useRef, useState } from 'react';
import { eligibleSelection, selectionStatus, updateGroupSelection } from '@/lib/selection.mjs';
import styles from './branch-workspace.module.css';

export function useBulkSelection(eligibleIds, scope, initialIds = []) {
  const [state, setState] = useState(() => ({
    scope,
    ids: eligibleSelection(initialIds, eligibleIds),
  }));
  const eligibleKey = JSON.stringify([...new Set(eligibleIds.map(String))]);
  const eligible = JSON.parse(eligibleKey);
  const { selected, all, mixed } = selectionStatus(
    state.scope === scope ? state.ids : [],
    eligible,
  );

  // Discard removed records and old filter/tenant selections, even if a
  // previously selected record becomes visible again later.
  useEffect(() => {
    setState((previous) => {
      const ids = eligibleSelection(
        previous.scope === scope ? previous.ids : [],
        JSON.parse(eligibleKey),
      );

      if (previous.scope === scope && ids.length === previous.ids.length) {
        return previous;
      }

      return { scope, ids };
    });
  }, [scope, eligibleKey]);

  function toggle(id, checked) {
    const key = String(id);
    if (!eligible.includes(key)) return;

    setState((previous) => {
      const current = eligibleSelection(
        previous.scope === scope ? previous.ids : [],
        eligible,
      );

      return {
        scope,
        ids: checked
          ? [...new Set([...current, key])]
          : current.filter((item) => item !== key),
      };
    });
  }

  return {
    selected,
    all,
    mixed,
    total: eligible.length,
    has: (id) => selected.includes(String(id)),
    toggle,
    selectAll: (checked) => setState({ scope, ids: checked ? eligible : [] }),
    toggleGroup: (ids, checked) => setState((previous) => ({
      scope,
      ids: updateGroupSelection(previous.scope === scope ? previous.ids : [], ids, eligible, checked),
    })),
    clear: () => setState({ scope, ids: [] }),
  };
}

export function SelectionCheckbox({ checked, mixed = false, onChange, label, disabled }) {
  const input = useRef(null);

  useEffect(() => {
    if (input.current) input.current.indeterminate = mixed;
  }, [mixed]);

  return (
    <input
      ref={input}
      type="checkbox"
      className={styles.checkbox}
      aria-label={label}
      aria-checked={mixed ? 'mixed' : checked}
      checked={checked}
      disabled={disabled}
      onChange={(event) => onChange(event.target.checked)}
    />
  );
}

export function SelectAll({ selection, label = 'Select all' }) {
  return (
    <label className={styles.selectAll}>
      <SelectionCheckbox
        checked={selection.all}
        mixed={selection.mixed}
        disabled={!selection.total}
        onChange={selection.selectAll}
        label={label}
      />
      <span>{selection.all ? 'Deselect all' : label}</span>
    </label>
  );
}


// Native select avoids clipping a floating menu inside tables and dialogs.
export function BulkActions({ selection, actions = [], disabled = false, allowLoaded = false }) {
  const count = selection.selected.length;
  if (!count) return null;

  function handleChange(event) {
    const value = event.target.value;
    if (value === 'all-loaded') {
      selection.selectAll(true);
    } else if (value === 'clear') {
      selection.clear();
    } else {
      const index = Number(value.slice('action-'.length));
      actions[index]?.onSelect();
    }
  }

  return (
    <div className={styles.selectionBar} aria-label={`${count} selected records`}>
      <span className={styles.selectionCount}>{count} selected</span>
      <button
        type="button"
        className={styles.clearSelection}
        onClick={selection.clear}
        disabled={disabled}
      >
        Clear
      </button>
      <select
        className={styles.bulkActions}
        aria-label={`Bulk actions for ${count} selected records`}
        value=""
        disabled={disabled}
        onChange={handleChange}
      >
        <option value="">Actions ({count})</option>
        {actions.map((action, index) => (
          <option key={action.label} value={`action-${index}`}>
            {action.label}
          </option>
        ))}
        {allowLoaded && count < selection.total && (
          <option value="all-loaded">Select all {selection.total} loaded matches</option>
        )}
        <option value="clear">Clear selection</option>
      </select>
    </div>
  );
}
