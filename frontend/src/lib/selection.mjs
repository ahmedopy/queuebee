// Selection is always restricted to the caller's currently eligible records.
export function eligibleSelection(selectedIds, eligibleIds) {
  const eligible = new Set(eligibleIds.map(String));

  return [...new Set(selectedIds.map(String))].filter((id) =>
    eligible.has(id),
  );
}

export function selectionStatus(selectedIds, eligibleIds) {
  const uniqueEligible = [...new Set(eligibleIds.map(String))];
  const selected = eligibleSelection(selectedIds, uniqueEligible);

  return {
    selected,
    all: uniqueEligible.length > 0 && selected.length === uniqueEligible.length,
    mixed: selected.length > 0 && selected.length < uniqueEligible.length,
  };
}

// Apply a page selection without discarding selections from other loaded pages.
export function updateGroupSelection(selectedIds, groupIds, eligibleIds, checked) {
  const current = eligibleSelection(selectedIds, eligibleIds);
  const group = new Set(eligibleSelection(groupIds, eligibleIds));

  return checked
    ? [...new Set([...current, ...group])]
    : current.filter((id) => !group.has(id));
}
