'use client';

import { useCallback, useMemo, useSyncExternalStore } from 'react';

// Non-personal configuration for isolated design scenarios only. No auth,
// customer identifiers, phone numbers or live records may be written here.
const prefix = 'queuebee-preview-v9:';
const memory = new Map();
const eventName = 'queuebee:preview-config';

export function usePreviewState(scope, initial) {
  const key = prefix + scope;
  const initialJson = JSON.stringify(initial);
  const subscribe = useCallback(listener => {
    function onChange(event) {
      if (event.detail === key || event.key === key) listener();
    }
    window.addEventListener(eventName, onChange);
    window.addEventListener('storage', onChange);
    return () => {
      window.removeEventListener(eventName, onChange);
      window.removeEventListener('storage', onChange);
    };
  }, [key]);
  const read = useCallback(() => {
    if (typeof window === 'undefined') return initialJson;
    if (memory.has(key)) return memory.get(key);
    try {
      const stored = window.sessionStorage.getItem(key);
      if (stored != null) { JSON.parse(stored); return stored; }
    } catch { /* blocked browser storage: use in-memory preview */ }
    return memory.get(key) || initialJson;
  }, [key, initialJson]);
  const serverSnapshot = useCallback(() => initialJson, [initialJson]);
  const snapshot = useSyncExternalStore(subscribe, read, serverSnapshot);
  const value = useMemo(() => JSON.parse(snapshot), [snapshot]);
  function setValue(update) {
    const next = typeof update === 'function' ? update(JSON.parse(read())) : update;
    const json = JSON.stringify(next);
    memory.set(key, json);
    try { window.sessionStorage.setItem(key, json); } catch { /* local memory fallback */ }
    window.dispatchEvent(new CustomEvent(eventName, { detail: key }));
  }
  return [value, setValue];
}
