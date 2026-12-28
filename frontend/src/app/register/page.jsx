'use client';

import { ErrorAlert } from '@/components/error-toast';
import { useState } from 'react';
import { useRouter } from 'next/navigation';
import Link from 'next/link';
import { ArrowRight, CheckCircle2, Copy, Lock, Mail, Building2 } from 'lucide-react';
import AuthPage from '@/components/auth-page';
import {usePlanCatalog} from '@/hooks/use-plan-catalog';
import PlanChooser from '@/components/plan-chooser';
import { Button, ErrorNotice, Field } from '@/components/ui';
import { api } from '@/lib/api';
import { slugify } from '@/lib/format.mjs';

// Public registration always creates a business and its OWNER membership.
// Manager and staff accounts are provisioned exclusively by that business owner.
export default function Register() {
  const router = useRouter();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [confirm, setConfirm] = useState('');
  const [businessName, setBusinessName] = useState('');
  const [businessSlug, setBusinessSlug] = useState('');
  const [slugEdited, setSlugEdited] = useState(false);
  const {data:plans,error:planError}=usePlanCatalog();
  const [planCode, setPlanCode] = useState('STARTER');
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const [created, setCreated] = useState(null);

  async function submit(e) {
    e.preventDefault();
    if(!plans?.some(p=>p.code===planCode)){setError(planError||new Error('Select an available plan.'));return;}
    setError(null);
    if (password !== confirm) {
      setError(new Error('Passwords do not match.'));
      return;
    }
    if (password.length < 8) {
      setError(new Error('Password must contain at least 8 characters.'));
      return;
    }
    if (!businessName.trim() || !businessSlug) {
      setError(new Error('Business name and URL are required.'));
      return;
    }
    setBusy(true);
    try {
      const result = await api('/auth/register-business/', {
        method: 'POST', data: {
          email: email.trim().toLowerCase(),
          password,
          business_name: businessName.trim(),
          business_slug: businessSlug,
          plan_code: planCode
        }
      });
      const business = result?.business;
      const code = business?.business_code || result?.business_code;
      const actual = result?.subscription?.plan_code || result?.subscription?.plan?.code || result?.plan_code;
      // The server, not the browser, must generate the unique business code.
      // The account may already exist if this response is incomplete; never retry automatically.
      if (!code || actual !== planCode) {
        setCreated({
          code: code || '',
          name: businessName,
          plan: actual || planCode,
          session: false,
          incomplete: true
        });
        return;
      }
      let session = true;
      try {
        await api('/auth/me/');
      }
      catch (e) {
        if (e.status === 401 || e.status === 403) {
          try {
            await api('/auth/login/', { method: 'POST', data: { email: email.trim().toLowerCase(), password, business_code: code } });
          }
          catch {
            session = false;
          }
        } else {
          session = false;
        }
      }
      setCreated({
        code,
        name: business?.name || businessName,
        plan: actual,
        session,
        incomplete: false
      });
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  if (created) {
    return <AuthPage title="Business created" compact>
      <div className="signup-done">
        <CheckCircle2 size={30} color="#158573" />
        <h3>{created.name}</h3>
        <p>Plan: <strong>{created.plan}</strong>
        </p>
        <div className="business-code-reveal">
          <span>Your unique business code</span>
          <strong>
            {created.code || 'Code not returned'}
          </strong>
          {created.code && <button
            type="button"
            className="btn btn-outline btn-sm"
            onClick={() => navigator.clipboard.writeText(created.code)}
          >
            <Copy size={14} /> Copy code</button>}
        </div>
        <p className="code-help">Keep this code. You and your team will use it with email and password to sign in. You can find it again in Team members.</p>
        {created.incomplete && <ErrorAlert className="field-error-inline">The backend did not confirm the selected plan or business code. Your account may already be created. Please contact your backend administrator; do not register twice.</ErrorAlert>}
        {
          created.session && !created.incomplete
            ? <Button
              type="button"
              className="full-button"
              onClick={() => {
                router.replace('/app/setup');
                router.refresh();
              }}
            >Continue to setup <ArrowRight size={15} />
            </Button>
            : <Link className="btn btn-primary full-button" href="/login">Go to login <ArrowRight size={15} />
            </Link>
        }
      </div>
    </AuthPage>;
  }

  return <AuthPage title="Create your account" compact>
    <form onSubmit={submit} className="stack-form registration-form registration-compact">
      <ErrorNotice error={error} />
      <div className="register-business-fields register-two-col">
        <Field label="Business name" required>
          <div className="input-icon">
            <Building2 size={16} />
            <input
              required
              maxLength={120}
              value={businessName}
              placeholder="e.g. Brightside Health"
              onChange={e => {
                setBusinessName(e.target.value);
                if (!slugEdited) setBusinessSlug(slugify(e.target.value));
              }}
            />
          </div>
        </Field>
        <Field label="Business URL" required>
          <input
            required
            maxLength={80}
            pattern="[a-z0-9\-]+"
            value={businessSlug}
            placeholder="brightside-health"
            onChange={e => {
              setSlugEdited(true);
              setBusinessSlug(slugify(e.target.value));
            }}
          />
        </Field>
      </div>
      <Field label="Work email" required>
        <div className="input-icon">
          <Mail size={16} />
          <input
            type="email"
            required
            autoComplete="email"
            value={email}
            placeholder="you@business.com"
            onChange={e => setEmail(e.target.value)}
          />
        </div>
      </Field>
      <div className="register-two-col">
        <Field label="Password" required>
          <div className="input-icon">
            <Lock size={16} />
            <input
              type="password"
              minLength={8}
              required
              autoComplete="new-password"
              value={password}
              placeholder="Min. 8 characters"
              onChange={e => setPassword(e.target.value)}
            />
          </div>
        </Field>
        <Field label="Confirm password" required>
          <div className="input-icon">
            <Lock size={16} />
            <input
              type="password"
              minLength={8}
              required
              autoComplete="new-password"
              value={confirm}
              placeholder="Repeat password"
              onChange={e => setConfirm(e.target.value)}
            />
          </div>
        </Field>
      </div>
      <div className="register-plan-section">
        <span className="field-label">Choose your business plan <span className="required">*</span>
        </span>
        <PlanChooser
          plans={plans}
          value={planCode}
          onChange={setPlanCode}
          compact
          ultraCompact
        />
      </div>
      <Button type="submit" loading={busy} className="full-button">Create account & business <ArrowRight size={16} />
      </Button>
      <p className="register-security-note">Every new signup creates an OWNER account. Team accounts are created by the owner.</p>
    </form>
    <div className="auth-switch">Already have an account? <Link href="/login">Sign in</Link>
    </div>
  </AuthPage>;
}
