'use client';

import { useState } from 'react';
import { useRouter } from 'next/navigation';
import { ArrowRight, Lock } from 'lucide-react';
import AuthPage from '@/components/auth-page';
import { Button, ErrorNotice, Field } from '@/components/ui';
import { api } from '@/lib/api';

// Team accounts receive a temporary password from their owner.
// On first login the backend may require changing it before workspace access.
export default function ChangePassword() {
  const router = useRouter();
  const [oldPassword, setOldPassword] = useState('');
  const [password, setPassword] = useState('');
  const [confirm, setConfirm] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  async function submit(e) {
    e.preventDefault();
    setError(null);
    if (password.length < 8) {
      setError(new Error('Use at least 8 characters.'));
      return;
    }
    if (password !== confirm) {
      setError(new Error('Passwords do not match.'));
      return;
    }
    setBusy(true);
    try {
      await api('/auth/change-password/', { method: 'POST', data: { current_password: oldPassword, new_password: password } });
      router.replace('/app');
      router.refresh();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }
  return <AuthPage title="Set your password" compact>
    <p className="login-instruction">Your owner created your account. Replace your temporary password before opening the workspace.</p>
    <form onSubmit={submit} className="stack-form auth-compact-form">
      <ErrorNotice error={error} />
      <Field label="Temporary password" required>
        <div className="input-icon">
          <Lock size={16} />
          <input
            type="password"
            value={oldPassword}
            onChange={e => setOldPassword(e.target.value)}
            required
            autoComplete="current-password"
          />
        </div>
      </Field>
      <Field label="New password" required>
        <div className="input-icon">
          <Lock size={16} />
          <input
            type="password"
            value={password}
            onChange={e => setPassword(e.target.value)}
            minLength={8}
            required
            autoComplete="new-password"
          />
        </div>
      </Field>
      <Field label="Confirm new password" required>
        <div className="input-icon">
          <Lock size={16} />
          <input
            type="password"
            value={confirm}
            onChange={e => setConfirm(e.target.value)}
            minLength={8}
            required
            autoComplete="new-password"
          />
        </div>
      </Field>
      <Button type="submit" loading={busy} className="full-button">Save password <ArrowRight size={16} />
      </Button>
    </form>
  </AuthPage>;
}
