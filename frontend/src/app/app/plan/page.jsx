'use client';

import { useState } from 'react';
import { ArrowRight, CreditCard, ShieldCheck, Info, CheckCircle2 } from 'lucide-react';
import { useWorkspace } from '@/components/auth-context';
import {usePlanCatalog} from '@/hooks/use-plan-catalog';
import PlanChooser from '@/components/plan-chooser';
import {
  Button,
  EmptyState,
  ErrorNotice,
  Modal,
  Notice,
  PageHeading,
  Panel,
  StatusPill
} from '@/components/ui';
import { api, apiAll } from '@/lib/api';
import { useLive } from '@/hooks/use-live';
import { dateDisplay } from '@/lib/format.mjs';
import { planCodeOf } from '@/lib/plans.mjs';

function Usage({
  label,
  used,
  limit
}) {
  const percent = limit > 0 ? Math.min(100, 100 * used / limit) : 0;
  return <div className="usage-row">
    <div className="usage-row-top">
      <span>{label}</span>
      <strong>{used} / {limit}</strong>
    </div>
    <div className="usage-track">
      <span
        style={{
          width: `${percent}%`,
          background: percent >= 100 ? '#d19553' : undefined
        }}
      />
    </div>
  </div>;
}

export default function Plan() {
  const {
    business,
    role,
    can
  } = useWorkspace(),
    id = business?.id;
  const [chosen, setChosen] = useState(''),
    [confirm, setConfirm] = useState(false),
    [changing, setChanging] = useState(false),
    [actionError, setActionError] = useState(null),
    [success, setSuccess] = useState('');
  const {
    data,
    error,
    loading,
    refresh
  } = useLive(async () => {
    if (!id || !can('plan', 'view')) return null;
    const [subscription, branches, counters, memberships] = await Promise.all([api('/subscription/', {
      params: {
        business: id
      }
    }), role === 'OWNER' ? apiAll('/branches/', {
      business: id
    }) : [], role === 'OWNER' ? apiAll('/counters/', {
      business: id
    }) : [], role === 'OWNER' ? apiAll('/memberships/', {
      business: id
    }) : []]);
    return {
      subscription,
      branches,
      counters,
      memberships
    };
  }, [id, role, can('plan', 'view')]);
  const catalog=usePlanCatalog();
  const plans=catalog.data||[];
  const findPlan=code=>plans.find(p=>p.code===code);
  if (!can('plan', 'view')) return <>
    <PageHeading title="My plan" />
    <Notice>You do not have permission to view subscription details.</Notice>
  </>;
  const s = data?.subscription,
    code = planCodeOf(s),
    fallback = findPlan(code) || {};
  const active = role === 'OWNER' ? {
    branches: (data?.branches || []).filter(x => x.is_active).length,
    counters: (data?.counters || []).filter(x => x.is_active).length,
    members: (data?.memberships || []).filter(x => x.is_active).length
  } : {
    branches: data?.subscription?.usage?.branches ?? 0,
    counters: data?.subscription?.usage?.counters ?? 0,
    members: data?.subscription?.usage?.members ?? 0
  };
  const blockers = Object.fromEntries(plans.map(p=>[p.code,[["Active branches",active.branches,p.max_branches],["Active counters",active.counters,p.max_counters],["Active members",active.members,p.max_staff]].filter(([,used,limit])=>used>limit).map(([label,used,limit])=>`${label}: ${used} in use, ${limit} allowed`)]));
  const selected = chosen || code,
    changingTo = selected !== code ? findPlan(selected) : null;
  const blockReasons = blockers[selected] || [];
  const currentPlan = s?.plan && typeof s.plan === 'object' ? s.plan : {};
  const limits = {
    max_branches: s?.limits?.branches ?? currentPlan.max_branches ?? s?.max_branches ?? fallback.max_branches,
    max_counters: s?.limits?.counters ?? currentPlan.max_counters ?? s?.max_counters ?? fallback.max_counters,
    max_staff: s?.limits?.members ?? currentPlan.max_members ?? currentPlan.max_staff ?? s?.max_staff ?? fallback.max_staff
  };
  async function changePlan() {
    if (!changingTo || blockReasons.length) return;
    setChanging(true);
    setActionError(null);
    setSuccess('');
    try {
      const updated = await api('/subscription/change-plan/', {
        method: 'POST',
        params: {
          business: id
        },
        data: {
          business: id,
          plan_code: changingTo.code
        }
      });
      if (planCodeOf(updated) !== changingTo.code) throw new Error('The server did not confirm your new plan. Refresh before making more changes.');
      setConfirm(false);
      setChosen('');
      setSuccess(`Your ${business.name} subscription is now on the ${changingTo.name} plan.`);
      await refresh();
    } catch (err) {
      setActionError(err);
      setConfirm(false);
    } finally {
      setChanging(false);
    }
  }
  return <>

    <PageHeading
      eyebrow="SUBSCRIPTION"
      title="My plan"
      description="See your limits, track your active resources, and switch your business plan."
    />

    <ErrorNotice error={error} onRetry={refresh} />
    <ErrorNotice error={actionError} />

    {success && <div className="notice notice-success" role="status">
      <CheckCircle2 size={18} />
      <span>{success}</span>
    </div>}

    {
      loading
        ? <div className="loading-state">Loading subscription details…</div>
        : s
          ? <>

            <div className="plan-highlight plan-highlight-enhanced">
              <div>
                <span className="eyebrow" style={{
                  color: '#9be9d8'
                }}>YOUR ACTIVE BUSINESS PLAN</span>
                <h2>
                  {fallback.name}
                  {' '}
                  <span>plan</span>
                </h2>
                <p>
                  {business?.name} · Started {dateDisplay(s.starts_at)} · Ends {dateDisplay(s.ends_at)}
                </p>
              </div>
              <div className="plan-highlight-right">
                <span className="plan-pill">{s.status} SUBSCRIPTION</span>
                <span>Changes require owner authorization</span>
              </div>
            </div>

            <div className="plan-workspace-layout">

              <div className="grid-2 plan-summary-grid">

                <Panel title="Current resource usage" subtitle="Only active resources count toward your plan.">

                  <Usage
                    label="Active branches"
                    used={active.branches}
                    limit={limits.max_branches}
                  />

                  <Usage
                    label="Active counters"
                    used={active.counters}
                    limit={limits.max_counters}
                  />

                  <Usage
                    label="Active team members (including owner)"
                    used={active.members}
                    limit={limits.max_staff}
                  />

                </Panel>

                <Panel
                  title="Subscription information"
                  subtitle="The selected plan is stored on this business, not your personal login."
                >
                  <div className="row-list">
                    <div className="row-list-item">
                      <span className="muted">Plan</span>
                      <strong>{fallback.name}</strong>
                    </div>
                    <div className="row-list-item">
                      <span className="muted">Status</span>
                      <StatusPill status={s.status} />
                    </div>
                    <div className="row-list-item">
                      <span className="muted">Started on</span>
                      <strong>
                        {dateDisplay(s.starts_at)}
                      </strong>
                    </div>
                    <div className="row-list-item">
                      <span className="muted">Ends on</span>
                      <strong>
                        {dateDisplay(s.ends_at)}
                      </strong>
                    </div>
                    <div className="row-list-item">
                      <span className="muted">Advanced reports</span>
                      <strong>
                        {s.features?.advanced_analytics === true ? 'Enabled' : s.features?.advanced_analytics === false ? 'Not enabled' : 'Unknown'}
                      </strong>
                    </div>
                  </div>
                </Panel>

              </div>

              {s.features&&<Panel title="Included features" subtitle="Authoritative subscription access. Existing records remain preserved."><div className="row-list">{Object.entries(s.features).map(([key,allowed])=><div className="row-list-item" key={key}><span>{key.replaceAll("_"," ")}</span><strong>{allowed?"Enabled":"Not enabled"}</strong></div>)}</div></Panel>}

              {role === 'OWNER' && <Panel
                title="Change your plan"
                subtitle="Compare all available plans. Changes are validated by the backend before they take effect."
              >

                <PlanChooser
                  plans={plans}
                  value={selected}
                  onChange={v => {
                    setChosen(v);
                    setActionError(null);
                    setSuccess('');
                  }}
                  currentCode={code}
                  blockers={blockers}
                />

                <div className="plan-switch-bottom">
                  <div>
                    <strong>
                      {changingTo ? `${changingTo.name} selected` : 'Your current plan is selected'}
                    </strong>
                    <p>
                      {
                        changingTo ? 'Review and confirm your plan change. Your subscription dates stay the same in this prototype.' : 'Select a different plan above to continue.'
                      }
                    </p>
                    {blockReasons.length > 0 && changingTo && <p className="plan-switch-error">
                      {blockReasons.join(' · ')}
                    </p>}
                  </div>
                  <Button
                    type="button"
                    disabled={!changingTo || blockReasons.length > 0 || s.status !== 'ACTIVE'}
                    onClick={() => setConfirm(true)}
                  >Change plan <ArrowRight size={16} />
                  </Button>
                </div>

              </Panel>}

            </div>

            <Notice>There are no prices or payments configured for this MVP. In real mode, a plan change only succeeds after the Django API approves it. Downgrading is blocked while current active usage exceeds the new limits.</Notice>

            {role === 'OWNER' && <Modal
              open={confirm}
              onClose={() => !changing && setConfirm(false)}
              title="Confirm plan change"
              description="Only the selected business subscription will be updated."
            >

              <div className="plan-confirm-summary">
                <span>Business</span>
                <strong>{business?.name}</strong>
                <span>Current plan</span>
                <strong>{fallback.name}</strong>
                <span>New plan</span>
                <strong>
                  {changingTo?.name || '—'}
                </strong>
                <span>Subscription expiry</span>
                <strong>
                  {dateDisplay(s.ends_at)}
                </strong>
              </div>

              <Notice>Confirming will send this request to the backend. No payment will be collected by this frontend.</Notice>

              <div className="form-actions">
                <Button
                  variant="outline"
                  type="button"
                  disabled={changing}
                  onClick={() => setConfirm(false)}
                >Keep current plan</Button>
                <Button
                  type="button"
                  loading={changing}
                  onClick={changePlan}
                >Confirm change <ArrowRight size={15} />
                </Button>
              </div>

            </Modal>}

          </>
          : <EmptyState
            icon={CreditCard}
            title="No subscription found"
            description="Business owners choose a plan when creating the business."
          />
    }

  </>;
}
