'use client';

import { useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import Link from 'next/link';
import { ArrowRight, Eye, EyeOff, Lock, Mail, KeyRound } from 'lucide-react';
import AuthPage from '@/components/auth-page';
import { Button, ErrorNotice, Field } from '@/components/ui';
import { api, DEMO_MODE } from '@/lib/api';

export default function Login() {
  const router = useRouter();
  const [businessCode, setBusinessCode] = useState(DEMO_MODE ? 'QB-BRIGHT1' : '');
  const [email, setEmail] = useState(DEMO_MODE ? 'owner@queuebee.demo' : '');
  const [password, setPassword] = useState(DEMO_MODE ? 'password123' : '');
  const [show, setShow] = useState(false);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const [hydrated, setHydrated] = useState(false);
  useEffect(() => { setHydrated(true); }, []);
  async function submit(e) {
    e.preventDefault();
    if (!hydrated || busy) return;
    setBusy(true);
    setError(null);
    try {
      const result = await api('/auth/login/', {
        method: 'POST',
        data: { email: email.trim().toLowerCase(), password, business_code: businessCode.trim().toUpperCase() }
      });
      if (result?.must_change_password) {
        router.replace('/change-password');
        return;
      }
      const next = new URLSearchParams(window.location.search).get('next');
      router.replace(next?.startsWith('/') && !next.startsWith('//') ? next : '/app');
      router.refresh();
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }
  return <AuthPage title="Welcome back" compact>
    <form onSubmit={submit} className="stack-form auth-compact-form">
      <ErrorNotice error={error} />
      <Field label="Business code" required>
        <div className="input-icon">
          <KeyRound size={17} />
          <input
            value={businessCode}
            onChange={e => setBusinessCode(e.target.value.toUpperCase().replace(/[^A-Z0-9-]/g, ''))}
            placeholder="e.g. QB-BRIGHT1"
            autoComplete="off"
            disabled={!hydrated || busy}
            required
          />
        </div>
      </Field>
      <Field label="Email address" required>
        <div className="input-icon">
          <Mail size={17} />
          <input
            type="email"
            value={email}
            onChange={e => setEmail(e.target.value)}
            placeholder="you@business.com"
            autoComplete="email"
            disabled={!hydrated || busy}
            required
          />
        </div>
      </Field>
      <Field label="Password" required>
        <div className="input-icon">
          <Lock size={17} />
          <input
            type={show ? 'text' : 'password'}
            value={password}
            onChange={e => setPassword(e.target.value)}
            placeholder="Enter your password"
            autoComplete="current-password"
            disabled={!hydrated || busy}
            required
          />
          <button
            type="button"
            disabled={!hydrated || busy}
            className="input-end"
            onClick={() => setShow(!show)}
            aria-label={show ? 'Hide password' : 'Show password'}
          >
            {show ? <EyeOff size={16} /> : <Eye size={16} />}
          </button>
        </div>
      </Field>
      <Button type="submit" disabled={!hydrated} loading={busy} className="full-button">Sign in <ArrowRight size={16} />
      </Button>
    </form>
    <div className="auth-switch">New business? <Link href="/register">Create an account</Link>
    </div>
    {DEMO_MODE && <div className="demo-credentials">
      <strong>Demo:</strong> Code <code>QB-BRIGHT1</code>, password <code>password123</code>. Email: <code>owner@queuebee.demo</code>, <code>manager@queuebee.demo</code> or <code>staff@queuebee.demo</code>.</div>}
  </AuthPage>;
}
