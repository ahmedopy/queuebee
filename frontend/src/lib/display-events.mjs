// Only explicit event identifiers can identify a unique call or recall.
// Token, counter, poll timestamp and array position are not event IDs.
export function observeCallEvents(seen, events, { seed = false } = {}) {
  const nextSeen = new Set(seen);
  const fresh = [];
  for (const event of events) {
    if (typeof event?.id !== 'string' || !event.id.trim() || nextSeen.has(event.id)) continue;
    nextSeen.add(event.id);
    if (!seed) fresh.push(event.id);
  }
  return { seen: nextSeen, fresh };
}
