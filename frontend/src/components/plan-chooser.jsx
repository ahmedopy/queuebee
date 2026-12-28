'use client';

import { Check, Building2, Monitor, Users } from 'lucide-react';
import {usePlanCatalog} from '@/hooks/use-plan-catalog';

/** Controlled, accessible plan picker. Selection is not itself a subscription update. */
export default function PlanChooser({
  value,
  onChange,
  currentCode = '',
  blockers = {},
  compact = false,
  ultraCompact = false,
  plans: suppliedPlans
}) {
  const {data,error,loading}=usePlanCatalog();
  const plans=suppliedPlans??data??[];
  if(!plans.length) return <p role="status">{error?"Plan catalog unavailable.":loading?"Loading available plans…":"No active plans available."}</p>;
  return <div
    className={`plan-picker ${ultraCompact ? 'plan-picker-mini ' : ''}${compact ? 'plan-picker-compact' : ''}`}
    role="radiogroup"
    aria-label="Choose subscription plan"
  >
    {plans.map(plan => {
      const selected = value === plan.code, current = currentCode === plan.code;
      const reasons = blockers[plan.code] || [], disabled = !current && reasons.length > 0;
      if (ultraCompact) return <button
        key={plan.code}
        type="button"
        role="radio"
        aria-checked={selected}
        aria-disabled={disabled}
        disabled={disabled}
        onClick={() => onChange(plan.code)}
        className={`plan-mini ${selected ? 'plan-mini-selected' : ''}`}
      >
        <span className="plan-mini-title">
          <strong>{plan.name}</strong>
          <span className="plan-mini-radio">
            {selected && <Check size={12} strokeWidth={3} />}
          </span>
        </span>
        <span>
          {plan.max_branches} {plan.max_branches === 1 ? 'branch' : 'branches'} · {plan.max_counters} counters</span>
        <span>{plan.max_staff} team members</span>
      </button>;
      return <button
        key={plan.code}
        type="button"
        role="radio"
        aria-checked={selected}
        aria-disabled={disabled}
        disabled={disabled}
        onClick={() => onChange(plan.code)}
        className={`plan-choice plan-choice-${plan.accent} ${selected ? 'plan-choice-selected' : ''} ${current ? 'plan-choice-current' : ''}`}
      >
        <span className="plan-choice-top">
          <span className="plan-choice-bubble">
            {selected ? <Check size={14} strokeWidth={3} /> : null}
          </span>
          {current && <span className="plan-choice-label">CURRENT</span>}
        </span>
        <strong className="plan-choice-name">{plan.name}</strong>
        <span className="plan-choice-description">{plan.description}</span>
        <span className="plan-choice-facts">
          <span>
            <Building2 size={14} /> {plan.max_branches} {plan.max_branches === 1 ? 'branch' : 'branches'}
          </span>
          <span>
            <Monitor size={14} /> {plan.max_counters} counters</span>
          <span>
            <Users size={14} /> {plan.max_staff} team members</span>
        </span>
        {disabled && <span className="plan-choice-blocker">Reduce usage before switching to this plan</span>}
        {!disabled && <span className="plan-choice-action">
          {current ? 'Your current plan' : selected ? 'Selected' : 'Choose this plan'}
        </span>}
      </button>;
    })}
  </div>;
}
