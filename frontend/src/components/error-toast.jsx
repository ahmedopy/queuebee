'use client';

import { useEffect, useSyncExternalStore } from 'react';
import { AlertCircle, X } from 'lucide-react';

const EMPTY = [];
let messages = EMPTY;
let nextId = 0;
const listeners = new Set();
const recent = new Map();
const timers = new Map();

function notify() {
  listeners.forEach((listener) => listener());
}

function subscribe(listener) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

function dismiss(id) {
  clearTimeout(timers.get(id));
  timers.delete(id);
  messages = messages.filter((message) => message.id !== id);
  notify();
}

export function toastError(value) {
  if (typeof window === 'undefined' || !value) return;

  const text = String(value).trim().slice(0, 600);
  if (!text) return;

  const now = Date.now();
  // Avoid duplicate notices from auto-refresh, Strict Mode and shared views.
  for (const [message, time] of recent) {
    if (now - time >= 8000) recent.delete(message);
  }
  if (recent.has(text)) return;
  recent.set(text, now);

  const id = ++nextId;
  if (messages.length >= 4) dismiss(messages[0].id);
  messages = [...messages, { id, text }];
  timers.set(id, setTimeout(() => dismiss(id), 7000));
  notify();
}

export function useErrorToast(message) {
  useEffect(() => {
    if (message) toastError(message);
  }, [message]);
}

// Preserve existing inline error messages and their retry/correction controls.
export function ErrorAlert({ as: Tag = 'p', message, children, ...props }) {
  useErrorToast(message ?? (typeof children === 'string' ? children : ''));
  return <Tag {...props} role="alert">{children}</Tag>;
}

export default function ErrorToastHost() {
  const toasts = useSyncExternalStore(subscribe, () => messages, () => EMPTY);

  useEffect(() => {
    function invalid(event) {
      const field = event.target;
      const name = field.getAttribute?.('aria-label') || field.labels?.[0]?.textContent?.trim();
      const detail = field.validationMessage || 'Check the required form fields.';
      toastError(name ? `${name}: ${detail}` : detail);
    }

    function runtimeError(event) {
      if (event.error) toastError('An unexpected error occurred. Please retry.');
    }

    function unhandledRejection(event) {
      if (event.reason?.name !== 'AbortError') {
        toastError('An unexpected error occurred. Please retry.');
      }
    }

    document.addEventListener('invalid', invalid, true);
    window.addEventListener('error', runtimeError);
    window.addEventListener('unhandledrejection', unhandledRejection);
    return () => {
      document.removeEventListener('invalid', invalid, true);
      window.removeEventListener('error', runtimeError);
      window.removeEventListener('unhandledrejection', unhandledRejection);
    };
  }, []);

  return (
    <div className="error-toast-host" aria-live="polite" aria-relevant="additions">
      {toasts.map(({ id, text }) => (
        <div className="error-toast" key={id}>
          <AlertCircle size={19} aria-hidden="true" />
          <div>
            <strong>Unable to complete</strong>
            <p>{text}</p>
          </div>
          <button type="button" aria-label="Dismiss error notification" onClick={() => dismiss(id)}>
            <X size={17} aria-hidden="true" />
          </button>
        </div>
      ))}
    </div>
  );
}
