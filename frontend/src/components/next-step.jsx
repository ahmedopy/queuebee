'use client';

import Link from 'next/link';
import { ArrowRight, Check, Circle, ClipboardList } from 'lucide-react';
import { Button } from './ui';

// One obvious next action rather than instructions hidden beneath an empty table.
export default function NextStep({
  title,
  description,
  actionLabel,
  href,
  onAction,
  steps = [],
  compact = false,
  insidePanel = false
}) {
  const Heading = insidePanel ? 'h3' : 'h2';
  return <section
    className={`next-step ${compact ? 'next-step-compact' : ''}`}
    aria-label="Recommended next step"
  >
    <div className="next-step-body">
      <div className="next-step-icon">
        <ClipboardList size={22} aria-hidden="true" />
      </div>
      <div className="next-step-copy">
        <span className="next-step-eyebrow">NEXT STEP</span>
        <Heading>{title}</Heading>
        <p>{description}</p>
        {steps.length > 0 && <div className="next-step-progress" aria-label="Setup progress">
          {steps.map(step => <span key={step.label} className={step.done ? 'step-done' : ''}>
            {step.done ? <Check size={13} aria-hidden="true" /> : <Circle size={11} aria-hidden="true" />}
            {step.label}
          </span>)}
        </div>}
      </div>
    </div>
    {actionLabel && (href
      ? <Link className="btn btn-primary next-step-cta" href={href}>
        {actionLabel}
        <ArrowRight size={16} aria-hidden="true" />
      </Link>
      : onAction
        ? <Button className="next-step-cta" onClick={onAction}>
          {actionLabel}
          <ArrowRight size={16} aria-hidden="true" />
        </Button>
        : null)}
  </section>;
}
