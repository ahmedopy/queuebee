'use client';

import { useState } from 'react';
import Link from 'next/link';
import dynamic from 'next/dynamic';
import {
  ArrowRight,
  Building2,
  Check,
  CheckCircle2,
  ClipboardList,
  Layers,
  MapPin,
  Plus,
  QrCode,
  Sparkles,
  Store,
  UserRoundCog,
} from 'lucide-react';

import { useWorkspace } from '@/components/auth-context';
import QRCard from '@/components/qr-card';
import PlanChooser from '@/components/plan-chooser';
import {
  Button,
  ErrorNotice,
  Field,
  FormActions,
  Notice,
  PageHeading,
  Panel,
} from '@/components/ui';
import { api, apiAll } from '@/lib/api';
import { slugify } from '@/lib/format.mjs';

const BranchReadiness = dynamic(() => import('@/components/branch-readiness'));

const STEPS = [
  'Business',
  'Branch',
  'Service',
  'Branch offering',
  'Counter',
  'Counter mapping',
  'Share QR',
];

export default function Setup() {
  const { business, role, refresh } = useWorkspace();

  const [step, setStep] = useState(business ? 1 : 0);
  const [showChecklist, setShowChecklist] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [message, setMessage] = useState('');
  const [made, setMade] = useState({
    business: business || null,
    branch: null,
    service: null,
    offering: null,
    counter: null,
  });
  const [form, setForm] = useState({
    plan_code: '',
    business_name: '',
    business_slug: '',
    branch_name: '',
    branch_slug: '',
    address: '',
    service_name: '',
    service_slug: '',
    description: '',
    prefix: 'A',
    counter_number: 1,
    counter_label: 'Counter 1',
  });

  const set = (key, value) => setForm((state) => ({ ...state, [key]: value }));
  const chosenBusiness = made.business || business;

  const post = async (path, data) =>
    api(path, {
      method: 'POST',
      data,
      params: path === '/businesses/' ? {} : { business: chosenBusiness.id },
    });

  async function next(event) {
    event.preventDefault();
    setBusy(true);
    setError(null);

    try {
      let updated = { ...made };

      if (step === 0) {
        if (!form.plan_code) {
          setError(new Error('Choose a business plan before continuing.'));
          setBusy(false);
          return;
        }

        const b = await api('/businesses/', {
          method: 'POST',
          data: {
            name: form.business_name.trim(),
            slug: form.business_slug || slugify(form.business_name),
            plan_code: form.plan_code,
          },
        });

        if ((b.plan_code || b.plan) !== form.plan_code) {
          throw new Error('Backend did not confirm the selected business plan.');
        }

        updated.business = b;

        const refreshed = await refresh();

        if (!refreshed) {
          throw new Error(
            'Business created, but workspace refresh failed. Reload the page.',
          );
        }
      }

      if (step === 1) {
        updated.branch = await post('/branches/', {
          name: form.branch_name.trim(),
          slug: form.branch_slug || slugify(form.branch_name),
          address: form.address,
        });
      }

      if (step === 2) {
        updated.service = await post('/services/', {
          name: form.service_name.trim(),
          slug: form.service_slug || slugify(form.service_name),
          description: form.description,
        });
      }

      if (step === 3) {
        updated.offering = await post('/branch-services/', {
          branch: updated.branch.id,
          service: updated.service.id,
          token_prefix: form.prefix.toUpperCase(),
        });
      }

      if (step === 4) {
        updated.counter = await post('/counters/', {
          branch: updated.branch.id,
          number: Number(form.counter_number),
          label: form.counter_label,
        });
      }

      if (step === 5) {
        const mappings = await apiAll('/counter-services/', {
          business: chosenBusiness.id,
        });

        if (
          !mappings.some(
            (mapping) =>
              Number(mapping.counter) === Number(updated.counter.id) &&
              Number(mapping.branch_service) === Number(updated.offering.id),
          )
        ) {
          await post('/counter-services/', {
            counter: updated.counter.id,
            branch_service: updated.offering.id,
          });
        }

        await api(`/counters/${updated.counter.id}/`, {
          method: 'PATCH',
          params: { business: chosenBusiness.id },
          data: { is_open: true },
        });
      }

      setMade(updated);
      setStep((value) => Math.min(6, value + 1));
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  if (role !== 'OWNER' && business) {
    return (
      <>
        <PageHeading eyebrow="SETUP" title="Business setup" />
        <Notice>Only business owners can create and configure a workspace.</Notice>
      </>
    );
  }

  const pageTitles = [
    'First, your business',
    'Create your first branch',
    'What service do you offer?',
    'Offer this service at your branch',
    'Set up a service counter',
    'Connect the counter',
    'Ready to welcome customers!',
  ];

  const pageDescriptions = [
    'Give your workspace a name and a shareable address. Choose a business plan before starting. Your selected subscription is stored with the business.',
    'Branches are the locations your customers visit. Each has its own queue and QR code.',
    'A service is something your customers wait for, such as a consultation, haircut or registration.',
    'A branch offering connects a reusable service to a location and gives it a ticket prefix.',
    'Every queue needs a place where staff can call and serve customers.',
    'Tell QueueBee which services this counter can handle. The counter will then open for new calls.',
    'Your setup is connected. Download the QR image or share the customer link.',
  ];

  return (
    <>
      <PageHeading
        eyebrow="A SIMPLE 7-STEP START"
        title="Let's set up your queue"
        description="Just the essentials to get your first customer from arrival to service."
      />

      {business && role === 'OWNER' && (
        <div className="button-row" style={{ marginBottom: 10 }}>
          <Button size="sm" variant={!showChecklist ? 'primary' : 'outline'} aria-pressed={!showChecklist} onClick={() => setShowChecklist(false)}>Setup wizard</Button>
          <Button size="sm" variant={showChecklist ? 'primary' : 'outline'} aria-pressed={showChecklist} onClick={() => setShowChecklist(true)}>Resume branch setup</Button>
        </div>
      )}
      {business && role === 'OWNER' && showChecklist && <BranchReadiness key={business.id} />}
      <div hidden={Boolean(business && showChecklist)}>
        <div className="setup-layout">
          <aside className="setup-side">
            <h3>Setup checklist</h3>
            <p>Follow these steps in order. We save every step to your business.</p>

            {STEPS.map((stepName, index) => (
              <div
                className={`setup-step ${index === step ? 'current' : ''} ${index < step ? 'completed' : ''}`}
                key={stepName}
              >
                <span className="step-circle">
                  {
                    index < step
                      ? (
                        <Check size={13} />
                      )
                      : (
                        String(index + 1).padStart(2, '0')
                      )
                  }
                </span>
                {stepName}
              </div>
            ))}
          </aside>

          <Panel className="setup-panel">
            <div className="setup-progress">
              <div style={{ width: `${((step + 1) / STEPS.length) * 100}%` }} />
            </div>

            <span className="eyebrow">
              STEP {step + 1} OF {STEPS.length}
            </span>
            <h2>{pageTitles[step]}</h2>
            <p>{pageDescriptions[step]}</p>
            <ErrorNotice error={error} />

            {
              step < 6
                ? (
                  <form onSubmit={next} className="stack-form">
                    {step === 0 && (
                      <>
                        <Field label="Business name" required>
                          <input
                            required
                            value={form.business_name}
                            onChange={(event) => {
                              set('business_name', event.target.value);
                              set('business_slug', slugify(event.target.value));
                            }}
                            placeholder="e.g. Brightside Health"
                            maxLength={120}
                          />
                        </Field>

                        <Field
                          label="Business slug"
                          helper="A unique, shareable identifier for your business."
                          required
                        >
                          <input
                            required
                            pattern="[a-z0-9-]+"
                            value={form.business_slug}
                            onChange={(event) =>
                              set('business_slug', slugify(event.target.value))
                            }
                            maxLength={80}
                          />
                        </Field>

                        <div className="setup-plan-select">
                          <span className="field-label">Choose a business plan *</span>
                          <PlanChooser
                            value={form.plan_code}
                            onChange={(value) => set('plan_code', value)}
                            compact
                          />
                          <p className="field-help">
                            This plan is saved on the business subscription. No payment is collected.
                          </p>
                        </div>

                        <Notice>
                          Creating a business automatically assigns you as its OWNER.
                          The chosen plan will be saved to this business.
                        </Notice>
                      </>
                    )}

                    {step === 1 && (
                      <>
                        <Field label="Branch name" required>
                          <input
                            required
                            value={form.branch_name}
                            onChange={(event) => {
                              set('branch_name', event.target.value);
                              set('branch_slug', slugify(event.target.value));
                            }}
                            placeholder="e.g. Dhanmondi Branch"
                          />
                        </Field>

                        <Field label="Branch slug" required>
                          <input
                            required
                            value={form.branch_slug}
                            onChange={(event) =>
                              set('branch_slug', slugify(event.target.value))
                            }
                            pattern="[a-z0-9-]+"
                          />
                        </Field>

                        <Field label="Address (optional)">
                          <input
                            value={form.address}
                            onChange={(event) => set('address', event.target.value)}
                            placeholder="Road 27, Dhanmondi, Dhaka"
                          />
                        </Field>
                      </>
                    )}

                    {step === 2 && (
                      <>
                        <Field label="Service name" required>
                          <input
                            required
                            value={form.service_name}
                            onChange={(event) => {
                              set('service_name', event.target.value);
                              set('service_slug', slugify(event.target.value));
                            }}
                            placeholder="e.g. General Consultation"
                          />
                        </Field>

                        <Field label="Service slug" required>
                          <input
                            required
                            value={form.service_slug}
                            onChange={(event) =>
                              set('service_slug', slugify(event.target.value))
                            }
                            pattern="[a-z0-9-]+"
                          />
                        </Field>

                        <Field label="Description (optional)">
                          <textarea
                            value={form.description}
                            onChange={(event) => set('description', event.target.value)}
                            placeholder="Briefly describe the service"
                          />
                        </Field>
                      </>
                    )}

                    {step === 3 && (
                      <>
                        <div className="setup-summary">
                          <strong>Connecting</strong>
                          <p>
                            {made.service?.name} → {made.branch?.name}
                          </p>
                        </div>

                        <Field
                          label="Ticket prefix (1–3 uppercase letters)"
                          helper="For example, A generates A-001, A-002, A-003."
                          required
                        >
                          <input
                            required
                            pattern="[A-Z]{1,3}"
                            maxLength={3}
                            value={form.prefix}
                            onChange={(event) =>
                              set(
                                'prefix',
                                event.target.value.toUpperCase().replace(/[^A-Z]/g, ''),
                              )
                            }
                          />
                        </Field>

                        <div className="token-prefix-preview">
                          <span>Example customer ticket</span>
                          <strong>
                            {form.prefix || 'A'}-001</strong>
                        </div>
                      </>
                    )}

                    {step === 4 && (
                      <>
                        <Field label="Counter number" required>
                          <input
                            required
                            type="number"
                            min="1"
                            value={form.counter_number}
                            onChange={(event) => set('counter_number', event.target.value)}
                          />
                        </Field>

                        <Field label="Counter label" required>
                          <input
                            required
                            value={form.counter_label}
                            onChange={(event) => set('counter_label', event.target.value)}
                            placeholder="Front Desk 1"
                          />
                        </Field>

                        <Notice>
                          Opening a counter requires at least one mapped service.
                          We'll connect it in the next step.
                        </Notice>
                      </>
                    )}

                    {step === 5 && (
                      <>
                        <div className="setup-summary">
                          <strong>Configuration summary</strong>
                          <ul>
                            <li>Business: {chosenBusiness?.name}</li>
                            <li>Branch: {made.branch?.name}</li>
                            <li>Service: {made.service?.name}</li>
                            <li>Token prefix: {made.offering?.token_prefix}</li>
                            <li>
                              Counter: {made.counter?.label || `Counter ${made.counter?.number}`}
                            </li>
                          </ul>
                        </div>

                        <Notice tone="success">
                          The final step creates the eligible-service mapping and opens the counter.
                        </Notice>
                      </>
                    )}

                    <div className="form-actions">
                      <Button type="submit" loading={busy}>
                        {
                          step === 0
                            ? 'Create business'
                            : step === 5
                              ? 'Connect and open counter'
                              : 'Save and continue'
                        }
                        {' '}
                        <ArrowRight size={15} />
                      </Button>
                    </div>
                  </form>
                )
                : (
                  <div className="stack">
                    <div className="success-message">
                      <CheckCircle2 size={16} /> Your first branch is ready for queue check-ins.
                    </div>

                    <QRCard
                      name={made.branch?.name || 'branch'}
                      path={`/q/${chosenBusiness?.slug}/${made.branch?.slug}`}
                    />

                    <div className="button-row">
                      <Link
                        href={`/app/queue?branch=${made.branch?.id}`}
                        className="btn btn-primary"
                      >
                        Open live queue <ArrowRight size={15} />
                      </Link>
                      <Link href="/app/branches" className="btn btn-outline">
                        View branches
                      </Link>
                    </div>
                  </div>
                )
            }
          </Panel>
        </div>
      </div>
    </>
  );
}
