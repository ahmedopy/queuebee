'use client';

import CustomerLanguageSwitch from '@/components/customer-language-switch';
import { useCustomerLanguage } from '@/hooks/use-customer-language';

import { useEffect, useMemo, useState } from 'react';
import { useParams, useRouter } from 'next/navigation';
import {
  ArrowRight,
  CalendarCheck,
  CheckCircle2,
  Clock3,
  Layers3,
  MapPin,
  QrCode,
  ShieldCheck,
  Ticket,
  Users
} from 'lucide-react';
import Brand from '@/components/brand';
import ManagedJourneyJoin from '@/components/managed-journey-join';
import { SelectionCheckbox } from '@/components/bulk-selection';
import { Button, CopyButton, EmptyState, ErrorNotice, Notice, Panel } from '@/components/ui';
import { api } from '@/lib/api';
import { useLive } from '@/hooks/use-live';
import { listResults } from '@/lib/format.mjs';
import styles from '@/components/customer-journey.module.css';


function generateRequestId() {
  if (typeof globalThis.crypto.randomUUID === 'function') {
    return globalThis.crypto.randomUUID();
  }

  const bytes = globalThis.crypto.getRandomValues(
    new Uint8Array(16)
  );

  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;

  const hex = Array.from(
    bytes,
    byte => byte.toString(16).padStart(2, '0')
  ).join('');

  return [
    hex.slice(0, 8),
    hex.slice(8, 12),
    hex.slice(12, 16),
    hex.slice(16, 20),
    hex.slice(20, 32),
  ].join('-');
}


export default function PublicJoin() {
  const { language, t } = useCustomerLanguage();
  const params = useParams(),
    router = useRouter(),
    b = params.businessSlug,
    branch = params.branchSlug,
    [selected, setSelected] = useState(null),
    [staffPreference, setStaffPreference] = useState(null),
    [busy, setBusy] = useState(false),
    [error, setError] = useState(null);
  const { data, loading, error: loadError, refresh } = useLive(() => api(`/public/${b}/${branch}/services/`), [b, branch], 15000);
  const managed = data?.managed_journeys === true;
  const services = Array.isArray(data) ? data : Array.isArray(data?.services) ? data.services : listResults(data);
  const scope = `${b}/${branch}`;
  const selectedIds = selected?.scope === scope
    ? selected.ids
    : [];
  const chosenServices = services.filter((service) => selectedIds.includes(String(service.id)));
  const missingSelection = selectedIds.some(id => !services.some(service => String(service.id) === id));
  const chosen = !loading && !loadError && !missingSelection && selectedIds.length === 1 && chosenServices.length === 1 ? chosenServices[0] : null;
  const staffPreferenceMode = staffPreference?.scope === scope
    ? staffPreference.mode
    : 'automatic';
  const requiresPreferredStaff = staffPreferenceMode === 'preferred';

  function chooseStaffPreference(mode) {
    setStaffPreference({ scope, mode });
    setError(null);
  }

  function toggleService(id) {
    const key = String(id);
    const current = chosenServices.map((service) => String(service.id));
    setSelected({
      scope,
      ids: current.includes(key) ? current.filter((value) => value !== key) : [...current, key],
    });
    setError(null);
  }

  function selectAllServices(checked) {
    setSelected({ scope, ids: checked ? services.map((service) => String(service.id)) : [] });
    setError(null);
  }
  function getRequestId(offeringId) {
    const key = `qb_join_pending_${b}_${branch}_${offeringId}`;
    let id = sessionStorage.getItem(key);
    if (!id) {
      id = generateRequestId();
      sessionStorage.setItem(key, id);
    }
    return { key, id };
  }
  async function join() {
    if (!chosen) return;
    // Do not silently submit an unrestricted ticket when a customer requests a specific staff member.
    if (requiresPreferredStaff) return;
    setBusy(true);
    setError(null);
    const offeringId = chosen.branch_service_id || chosen.id;
    const { key, id: request_id } = getRequestId(offeringId);
    try {
      const result = await api(`/public/${b}/${branch}/join/`, { method: 'POST', data: { branch_service_id: offeringId, request_id } });
      if (result.tracking_url || result.tracking_token) {
        sessionStorage.removeItem(key);
        router.push(result.tracking_url || `/t/${result.tracking_token}`);
      } else throw new Error('Backend did not return a tracking URL.');
    }
    catch (e) {
      if (e.code === 'ACTIVE_TICKET_EXISTS' && e.payload?.tracking_url) {
        sessionStorage.removeItem(key);
        router.push(e.payload.tracking_url);
        return;
      }
      setError(e);
    } finally {
      setBusy(false);
    }
  }
  const countersClosed = data?.counters_open === false || data?.has_open_counters === false || data?.all_counters_closed === true;
  return (
    <div lang={language} className={`public-body ${styles.surface}`}>
      <header className="public-topbar">
        <Brand href="/login" />
      <CustomerLanguageSwitch />
        <span>{t("No account needed")}</span>
      </header>
      <main className="public-main">
        <div className={styles.context}>
          <h1>{t("Choose your services")}</h1>
          <p>
            <MapPin size={15} aria-hidden="true" />
            {data?.branch?.name || data?.branch || branch.replaceAll('-', ' ')}
            {data?.business ? ` · ${typeof data.business === 'string' ? data.business : data.business.display_name || data.business.name || ''}` : ''}
          </p>
        </div>
        {data?.business?.description && <p className={styles.muted}>{data.business.description}</p>}
        {data?.business?.instructions && <Notice>{data.business.instructions}</Notice>}
        <ErrorNotice error={error || loadError} onRetry={refresh} />
        {countersClosed && (
          <Notice tone="warning">
            {t("Counters currently closed. You can still join an open service queue; staff will need to open a counter before calling tickets.")}
          </Notice>
        )}
        {loading ? (
          <div className="loading-state">{t("Finding available services…")}</div>
        ) : loadError ? (
          <Panel>
            <EmptyState
              icon={Clock3}
              title={t("Unable to load services")}
              description={t("We couldn't retrieve the available services right now. Please use Retry above to try again.")}
            />
          </Panel>
        ) : !services.length ? (
          <Panel>
            <EmptyState
              icon={Clock3}
              title={t("Check-in is unavailable")}
              description={t("This branch has no active services right now, or its queue is not accepting new tickets. Please ask reception for assistance.")}
            />
          </Panel>
        ) : (
          <div className={styles.joinGrid}>
            <section className={styles.panel} aria-labelledby="service-options">
              <h2 id="service-options">{t("Available services")}</h2>
              <p className={styles.muted}>{t("Choose the services you need. Packages are separate from individual services.")}</p>
              {services.length > 1 && (
                <label className={styles.serviceSelectAll}>
                  <SelectionCheckbox
                    checked={chosenServices.length === services.length}
                    mixed={chosenServices.length > 0 && chosenServices.length < services.length}
                    disabled={busy}
                    label={t("Select all available services")}
                    onChange={selectAllServices}
                  />
                  <span>{chosenServices.length === services.length ? t("Deselect all") : t("Select all services")}</span>
                  <small>{chosenServices.length} {t("selected")}</small>
                </label>
              )}
              <div className={styles.options}>
                {services.map((service) => (
                  <button
                    type="button"
                    className={styles.option}
                    aria-pressed={chosenServices.some((item) => String(item.id) === String(service.id))}
                    disabled={busy}
                    key={service.id}
                    onClick={() => toggleService(service.id)}
                  >
                    <Layers3 size={20} aria-hidden="true" />
                    <span className={styles.optionText}>
                      <strong>{service.name || service.service_name || service.service?.name || 'Service'}</strong>
                      <small>{service.description || `Tickets start with ${service.token_prefix || 'a service'} prefix`}</small>
                    </span>
                    {chosenServices.some((item) => String(item.id) === String(service.id)) && <CheckCircle2 size={20} aria-hidden="true" />}
                  </button>
                ))}
              </div>
            </section>
            <aside className={styles.stack}>
              <section className={styles.panel}>
                <h2>{t("Your selected services")} ({chosenServices.length})</h2>
                {missingSelection && <Notice tone="warning">{t("A selected service is no longer available. Review the selection and choose again before joining.")}</Notice>}
                {missingSelection && <Button size="sm" variant="outline" disabled={busy} onClick={() => selectAllServices(false)}>{t("Clear unavailable selection")}</Button>}
                {chosenServices.length ? (
                  <ul className={styles.selectedServices}>
                    {chosenServices.map((service) => (
                      <li key={service.id}>
                        {service.name || service.service_name || service.service?.name || 'Service'}
                      </li>
                    ))}
                  </ul>
                ) : <p className={styles.muted}>{t("Select at least one service.")}</p>}
                {managed && !missingSelection && !loading && !loadError && <ManagedJourneyJoin key={`${scope}:${selectedIds.join(",")}`} base={`/public/${b}/${branch}`} services={selectedIds.map(id=>chosenServices.find(service=>String(service.id)===id)).filter(Boolean)} busy={busy} setBusy={setBusy} requestId={generateRequestId} />}
                {!managed && chosenServices.length > 0 && (
                  <fieldset className={styles.staffPreference} disabled={busy}>
                    <legend>{t("Staff preference")}</legend>
                    <div className={styles.options}>
                      <label
                        className={styles.choice}
                        data-selected={!requiresPreferredStaff}
                      >
                        <input
                          type="radio"
                          name="staff-preference"
                          value="automatic"
                          checked={!requiresPreferredStaff}
                          onChange={() => chooseStaffPreference('automatic')}
                        />
                        <span className={styles.choiceText}>
                          <strong>{t("No preference — Best fit")}</strong>
                          <small>{t("Continue with the existing queue.")}</small>
                        </span>
                      </label>
                      <label
                        className={styles.choice}
                        data-selected={requiresPreferredStaff}
                      >
                        <input
                          type="radio"
                          name="staff-preference"
                          value="preferred"
                          checked={requiresPreferredStaff}
                          onChange={() => chooseStaffPreference('preferred')}
                        />
                        <span className={styles.choiceText}>
                          <strong>{t("Choose preferred staff")}</strong>
                          <small>{t("Request a specific qualified staff member.")}</small>
                        </span>
                      </label>
                    </div>
                    {requiresPreferredStaff && (
                      <div className={styles.staffUnavailable}>
                        <label htmlFor="preferred-staff">{t("Preferred staff")}</label>
                        <select id="preferred-staff" disabled>
                          <option>{t("Staff selection not yet available")}</option>
                        </select>
                        <Notice tone="warning">
                          {t("Staff preference booking is not connected to this page yet. Select No preference to continue without a staff request.")}
                        </Notice>
                      </div>
                    )}
                  </fieldset>
                )}
                {!managed && <>{chosenServices.length > 1 ? (
                  <Notice tone="warning">
                    {t("Multiple services are selected. Joining them as one visit is not supported by the current server. Choose one service to join now.")}
                  </Notice>
                ) : chosen && !requiresPreferredStaff && <p className={styles.muted}>{t("Confirm to receive your unique ticket number.")}</p>}
                <Button
                  icon={Ticket}
                  onClick={join}
                  loading={busy}
                  disabled={!chosen || requiresPreferredStaff}
                  size="lg"
                >
                  {chosenServices.length > 1 ? t("Join selected services") : t("Join this queue")} <ArrowRight size={16} />
                </Button></>}
                <p className={styles.centerNote}>{t("Free check-in · No sign-in · No personal details")}</p>
                <CopyButton
                  value={typeof window !== 'undefined' ? window.location.href : ''}
                  label={t("Share branch link")}
                  variant="outline"
                />
              </section>
              <section className={styles.panel}>
                <h2>{t("How it works")}</h2>
                <ol className={styles.steps}>
                  <li>{t("Receive your ticket instantly")}</li>
                  <li>{t("Watch your queue position update")}</li>
                  <li>{t("Head to the counter when called")}</li>
                </ol>
                <p className={styles.muted}>{t("Keep the tracking link open or bookmark it. Updates are automatic every 8 seconds. Only this original browser session can cancel a waiting ticket.")}</p>
                <p className={styles.privacy}><ShieldCheck size={17} aria-hidden="true" /> {t("Your ticket is anonymous and private.")}</p>
              </section>
            </aside>
          </div>
        )}
      </main>
      <footer className="public-footer">{t("Powered by QueueBee · No more standing in line.")}</footer>
    </div>
  );
}
