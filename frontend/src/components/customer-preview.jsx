'use client';

import CustomerLanguageSwitch from '@/components/customer-language-switch';
import { useCustomerLanguage } from '@/hooks/use-customer-language';

import { ErrorAlert } from '@/components/error-toast';
import { useState } from 'react';
import Link from 'next/link';
import { ArrowRight, CheckCircle2, MapPin } from 'lucide-react';
import Brand from '@/components/brand';
import { Button, StatusPill } from '@/components/ui';
import { SelectAll, SelectionCheckbox, useBulkSelection } from '@/components/bulk-selection';
import { sampleServices, eligibleSampleStaff, SAMPLE_BRANCHES, DEFAULT_SAMPLE_PACKAGES, DEFAULT_SAMPLE_BONUS, catalogTotals, catalogSummary, activeSamplePackages, configuredSampleBonus, previewDiscount, sortSampleBranches, stageProgress, sampleBranchReplacement, sampleRemoteJoinAllowed, sampleStageRecovery } from '@/lib/customer-preview.mjs';
import { usePreviewState } from '@/hooks/use-preview-state';
import styles from './customer-journey.module.css';
const branches = SAMPLE_BRANCHES.map(item => ({ ...item, name: item.label, address: ({ dhanmondi: 'Road 27, Dhanmondi', gulshan: 'Gulshan Avenue', uttara: 'Sector 7' })[item.id] }));
const staffModes = [['best-fit', 'No preference / Best fit'], ['preferred', 'Preferred staff']];
const bonusScenarios = [['new', 'First-time verified customer'], ['returning', 'Returning customer (any branch)'], ['anonymous', 'Anonymous customer'], ['expired', 'Expired offer'], ['service-excluded', 'Service excluded'], ['branch-excluded', 'Branch excluded'], ['below-minimum', 'Below minimum visit value'], ['previously-cancelled', 'Previously cancelled before service']];
const screens = {
  branches: 'Choose a branch',
  services: 'Choose services',
  staff: 'Choose staff',
  otp: 'Verify your phone',
  confirm: 'Review your visit',
  payment: 'Payment stage',
  tracking: 'Your ticket',
  called: 'Your turn',
  serving: 'Service in progress',
  terminal: 'Visit ended',
  consent: 'Approve a change?',
  alternative: 'Choose an alternative branch',
  feedback: 'Thank you for visiting',
  offline: 'Offline ticket status'
};
const money = value => `৳${value.toLocaleString('en-BD')}`;
function Panel({
  title,
  children
}) {
  const { t } = useCustomerLanguage();
  return <section className={styles.panel}>
    {title && <h2>
      {t(title)}
    </h2>}
    {children}
  </section>;
}
function Row({
  label,
  value
}) {
  const { t } = useCustomerLanguage();
  return <div className={styles.row}>
    <span>
      {t(label)}
    </span>
    <strong>
      {typeof value === 'string' ? t(value) : value}
    </strong>
  </div>;
}
function LocalButton({
  children,
  onClick,
  variant = 'primary',
  disabled
}) {
  const { t } = useCustomerLanguage();
  return <Button variant={variant} onClick={onClick} disabled={disabled}>
    {typeof children === 'string' ? t(children) : children}
  </Button>;
}
function TicketPreview({
  screen,
  summary,
  branch,
  staff, stages, stageIndex, phase, token = 'A-034'
}) {
  const { t } = useCustomerLanguage();
  const offline = screen === 'offline';
  const called = phase === 'CALLED' || phase === 'SERVING';
  const stage = stages[stageIndex];
  return <>
    {offline && <div className={styles.warning}>{t("Connection interrupted. Last known sample status from 10:24 AM. Queue progress may have changed.")}</div>}
    <Panel>
      <div className={styles.center}>
        <StatusPill status={phase}>{t(phase)}</StatusPill>
        <div className={styles.token}>{token}</div>
        <strong>
          {stage?.name || summary.services.map(service => service.name).join(' + ') || t('Sample visit')}
        </strong>
        <p className={styles.muted}>{branch} · {t(offline ? 'Last known sample' : 'Illustrative ticket')}</p>
      </div>
      <Row label="People ahead" value={called ? '0' : '4'} />
      <Row label="Estimated wait" value={called ? 'Your turn' : '10–20 min (sample)'} />
      <Row
        label="Assigned staff"
        value={stage?.staffName || staff || 'Pending'}
      />
      <Row label="Assigned counter" value={called ? `${t('Counter')} ${stageIndex + 1} · ${t('sample')}` : 'Not assigned'} />
    </Panel>
    {!offline && <Panel title="Service journey">
      <Row label="Joined queue" value="10:24 AM" />
      <Row label={called ? 'Called' : 'Waiting for call'} value={called ? '10:34 AM' : 'Current'} />
      {stageProgress(stages, stageIndex, phase).map(service => <Row key={service.id} label={service.name} value={`${t(service.status)} · ${service.minutes} ${t("min")}`} />)}
      <Row label="Next stage" value={stages[stageIndex + 1]?.name || 'None'} />
      <Row label="Remaining service time (sample)" value={`${stages.slice(stageIndex).reduce((sum, item) => sum + item.minutes, 0)} ${t('min')}`} />
    </Panel>}
  </>;
}
export default function CustomerPreview() {
  const { language, t } = useCustomerLanguage();
  const [screen, setScreen] = useState('branches');
  const [branch, setBranch] = useState('Dhanmondi');
  const [search, setSearch] = useState('');
  const [sort, setSort] = useState('Least wait');
  const [packages] = usePreviewState('synthetic-catalog', DEFAULT_SAMPLE_PACKAGES);
  const [bonusConfig] = usePreviewState('synthetic-bonus', DEFAULT_SAMPLE_BONUS);
  const [packageIds, setPackageIds] = useState(['hair-care']);
  const [staffSort, setStaffSort] = useState('rated');
  const [requestedService, setRequestedService] = useState('');
  const [location, setLocation] = useState('manual');
  const [remote, setRemote] = useState(false);
  const [locationConsent, setLocationConsent] = useState(false);
  const [manualArea, setManualArea] = useState('dhanmondi');
  const [branchTransferFailure, setBranchTransferFailure] = useState(false);
  const [stageIndex, setStageIndex] = useState(0);
  const [phase, setPhase] = useState('WAITING');
  const [recovery, setRecovery] = useState(null);
  const [alternativeId, setAlternativeId] = useState('');
  const [paymentStatus, setPaymentStatus] = useState('Pending');
  const [notificationOptIn, setNotificationOptIn] = useState(false);
  const [notificationType, setNotificationType] = useState('Approaching turn');
  const [notificationState, setNotificationState] = useState('Not sent');
  const [replacementFailure, setReplacementFailure] = useState(false);
  const [staffRatings, setStaffRatings] = useState({});
  const [staffMode, setStaffMode] = useState('best-fit');
  const [staffId, setStaffId] = useState('');
  const [perServiceStaff, setPerServiceStaff] = useState({});
  const [bonusScenario, setBonusScenario] = useState('new');
  const [confirmed, setConfirmed] = useState(null);
  const [otpSent, setOtpSent] = useState(false);
  const [otp, setOtp] = useState('');
  const [otpError, setOtpError] = useState('');
  const [recognized, setRecognized] = useState(false);
  const [paymentTiming, setPaymentTiming] = useState('before');
  const [notice, setNotice] = useState('');
  const [rating, setRating] = useState(0);
  const [feedback, setFeedback] = useState('');
  const branchRecord = branches.find(item => item.name === branch);
  const branchId = branchRecord?.id;
  const availablePackages = branchRecord?.available ? activeSamplePackages(packages, branchId) : [];
  const validPackageIds = packageIds.filter(id => availablePackages.some(item => item.id === id));
  const includedIds = new Set(availablePackages.filter(item => validPackageIds.includes(item.id)).flatMap(item => item.services));
  const eligible = (branchRecord?.services || []).filter(id => !includedIds.has(id));
  const selection = useBulkSelection(eligible, branch);
  const baseSummary = catalogSummary(selection.selected, validPackageIds, packages, branchId);
  const scenarioConfig = bonusScenario === 'expired' ? { ...bonusConfig, until: '2026-12-01' }
    : bonusScenario === 'service-excluded' ? { ...bonusConfig, services: [] }
    : bonusScenario === 'branch-excluded' ? { ...bonusConfig, branches: bonusConfig.branches.filter(id => id !== branchId) }
    : bonusScenario === 'below-minimum' ? { ...bonusConfig, minimum: baseSummary.total + 1 } : bonusConfig;
  const scenario = ['expired', 'service-excluded', 'branch-excluded', 'below-minimum'].includes(bonusScenario) ? 'new' : bonusScenario;
  const draftSummary = configuredSampleBonus(baseSummary, scenarioConfig, { scenario, verified: recognized && bonusScenario !== 'anonymous', branchId });
  const selectedPackageInvalid = packageIds.length !== validPackageIds.length || baseSummary.selectedPackages.length !== validPackageIds.length;
  const suggestedPackage = availablePackages.find(item => !validPackageIds.includes(item.id) && item.services.every(id => selection.selected.includes(id)) && previewDiscount(catalogTotals(item.services).price, item.discountType, item.discountValue)?.discount > 0);
  const selectedServiceIds = draftSummary.services.map((item) => item.id);
  const sharedStaff = eligibleSampleStaff(selectedServiceIds, staffMode === 'preferred' ? staffSort : 'best-fit', branchId);
  const assignments = selectedServiceIds.map((id) => {
    const candidates = eligibleSampleStaff([id], staffMode === 'preferred' ? staffSort : 'best-fit', branchId);
    const selected = staffMode === 'preferred'
      ? (sharedStaff.length ? sharedStaff.find((item) => item.id === staffId) : candidates.find((item) => item.id === perServiceStaff[id]))
      : sharedStaff[0] || candidates[0];
    return { service: id, staff: selected?.id, name: selected?.name };
  });
  const staffValid = branchRecord?.available && branchRecord.waiting < branchRecord.capacity && !selectedPackageInvalid && assignments.length > 0 && assignments.every((item) => item.staff);
  const staff = assignments.map((item) => `${sampleServices.find((service) => service.id === item.service)?.name}: ${item.name || 'Not selected'}`).join(' · ');
  const afterConfirm = ['payment', 'tracking', 'called', 'serving', 'consent', 'alternative', 'feedback', 'offline', 'terminal'].includes(screen);
  const summary = afterConfirm && confirmed ? confirmed.summary : draftSummary;
  const confirmedStaff = afterConfirm && confirmed ? confirmed.staff : staff;
  const journeyStages = (confirmed?.summary.services || []).map(service => ({ ...service, staffName: confirmed.assignments.find(item => item.service === service.id)?.name }));
  const replacements = (confirmed?.assignments || []).slice(stageIndex).map(item => ({ ...item, candidate: eligibleSampleStaff([item.service], 'best-fit', confirmed?.branchId).find(candidate => candidate.id !== item.staff) }));
  const alternatives = branches.filter(item => sampleBranchReplacement(confirmed, stageIndex, phase, item.id, { consent: true }).ok);
  const alternative = alternatives.find(item => item.id === alternativeId) || (!alternativeId ? alternatives[0] : null);
  const reviewScreens = ['branches', 'services', 'staff', 'otp', 'confirm'];
  const navigationScreens = confirmed ? [...new Set([screen, ...(!['feedback', 'terminal', 'payment'].includes(screen) && ['WAITING','CALLED','SERVING'].includes(phase) ? (phase === 'SERVING' ? ['consent', 'offline'] : ['consent', 'alternative', 'offline']) : [])])] : reviewScreens;
  function recoverStage(action) {
    const result = sampleStageRecovery(confirmed, stageIndex, phase, action, recovery);
    if (!result.ok) { localDecision('Sample recovery blocked. Original stage retained.'); return; }
    setRecovery(result.recovery);
    setPhase(result.phase);
    go(result.phase === 'CANCELLED' ? 'terminal' : result.phase === 'SERVING' ? 'serving' : result.phase === 'CALLED' ? 'called' : 'tracking');
  }
  function advanceJourney() {
    if (!confirmed) return;
    if (phase === 'WAITING') { setPhase('CALLED'); go('called'); }
    else if (phase === 'CALLED') { setPhase('SERVING'); go('serving'); }
    else if (phase === 'SERVING') {
      if (stageIndex + 1 < journeyStages.length) { setStageIndex(old => old + 1); setPhase('WAITING'); go('tracking'); }
      else { setPhase('COMPLETED'); setStageIndex(journeyStages.length); go(confirmed.paymentTiming === 'after' ? 'payment' : 'feedback'); }
    }
  }
  function applyReplacement() {
    if (!confirmed || replacements.some(item => !item.candidate) || replacementFailure) {
      localDecision('Replacement unavailable or simulated failure. Original staff retained'); return;
    }
    const next = [...confirmed.assignments.slice(0, stageIndex), ...replacements.map(item => ({ service: item.service, staff: item.candidate.id, name: item.candidate.name }))];
    setConfirmed(old => ({ ...old, assignments: next, staff: next.map(item => item.name).join(' · ') }));
    go(phase === 'SERVING' ? 'serving' : phase === 'CALLED' ? 'called' : 'tracking');
  }
  function endVisit(outcome) { setPhase(outcome); go('terminal'); }
  function resetVisit() {
    setConfirmed(null); setRecovery(null); setAlternativeId(''); setPhase('WAITING'); setStageIndex(0); setPaymentStatus('Pending'); setStaffRatings({}); setRating(0); setRecognized(false); setOtp(''); setOtpSent(false); setPackageIds([]); selection.clear(); go('branches');
  }
  function go(next) {
    setNotice('');
    if (next === 'branches') setConfirmed(null);
    setScreen(next);
  }
  function localDecision(message) {
    setNotice(message);
  }
  function verifySample() {
    if (!otpSent || otp !== '123456') {
      setOtpError('Use the sample verification code 123456.');
      return;
    }
    setOtpError('');
    setRecognized(true);
    go('confirm');
  }
  const visibleBranches = sortSampleBranches(branches.map(item => ({ ...item, distance: (location === 'gulshan' || (location === 'denied' && manualArea === 'gulshan')) ? (item.id === 'gulshan' ? 0.8 : item.distance + 3) : item.distance, travel: (location === 'gulshan' || (location === 'denied' && manualArea === 'gulshan')) ? (item.id === 'gulshan' ? 5 : item.travel + 10) : item.travel })), sort, requestedService ? [requestedService] : []).filter(item => !search.trim() || `${item.name} ${item.address} ${sampleServices.filter(service => item.services.includes(service.id)).map(service => service.name).join(' ')}`.toLowerCase().includes(search.trim().toLowerCase()));
  return <div lang={language} className={`public-body ${styles.surface} ${styles.preview}`}>
    <header className="public-topbar">
      <Brand href="/preview/customer" /><CustomerLanguageSwitch />
      <span>{t("Customer preview")}</span>
    </header>
    <main className="public-main">
      <div className={styles.previewBanner}><strong>{t("Design preview")}</strong> {t("Illustrative data · no live changes")}</div>
      <div className={styles.previewNav}>
        <label htmlFor="preview-screen">{t("Preview screen")}</label>
        <select id="preview-screen" value={screen} onChange={event => go(event.target.value)}>
          {Object.entries(screens).filter(([id]) => navigationScreens.includes(id)).map(([id, label]) => <option key={id} value={id}>
            {t(label)}
          </option>)}
        </select>
      </div>
      <Link className="btn btn-outline btn-sm" href="/preview/appointments">{t("Appointment journey · Preview")}</Link>
      <div className={styles.context}>
        <h1>
          {t(screens[screen])}
        </h1>
        <p>Glow Salon{screen !== 'branches' && ` · ${branch}`}</p>
      </div>
      <div className={styles.stack}>
        {screen === 'branches' && <>
          <label htmlFor="branch-search">{t("Search by service or location")}</label>
          <input
            id="branch-search"
            value={search}
            onChange={event => setSearch(event.target.value)}
            placeholder={t("Haircut or Dhanmondi")}
          />
          <label>{t("Requested service (sample)")}<select value={requestedService} onChange={event => setRequestedService(event.target.value)}><option value="">{t("Any service")}</option>{sampleServices.map(service => <option key={service.id} value={service.id}>{service.name}</option>)}</select></label>
          <label>{t("Location scenario")}<select value={location} onChange={event => setLocation(event.target.value)}><option value="manual">{t("Manual · Dhanmondi area")}</option><option value="gulshan">{t("Manual · Gulshan area")}</option><option value="simulated">{t("Simulated location · Dhanmondi")}</option><option value="denied">{t("Location permission denied · manual fallback")}</option></select></label>
          <label className={styles.choice}><input type="checkbox" checked={remote} onChange={event => setRemote(event.target.checked)} /> {t("Remote join scenario · sample only")}</label>
          {remote && <>
            {location === 'denied' ? <label>{t("Manual location")}<select value={manualArea} onChange={event => setManualArea(event.target.value)}><option value="dhanmondi">Dhanmondi</option><option value="gulshan">Gulshan</option></select></label> : <label className={styles.choice}><input type="checkbox" checked={locationConsent} onChange={event => setLocationConsent(event.target.checked)} /> {t("Allow illustrative location use")}</label>}
          </>}
          {remote && <p className={styles.notice}>{t("Sample distance limit 5 km · arrival within 15 minutes · 10 remote waiting slots. No location data collected.")}</p>}
          <div className={styles.actions}>
            {['Nearest', 'Least wait', 'Best fit'].map(option => <LocalButton
              key={option}
              variant={sort === option ? 'primary' : 'outline'}
              onClick={() => setSort(option)}
            >
              {option}
            </LocalButton>)}
          </div>
          {visibleBranches.map(item => <Panel key={item.name}>
            <Row label={<strong>
                {item.name}
              </strong>} value={item.available ? 'Open' : 'Closed'} />
            <p className={styles.muted}><MapPin size={14} /> {item.address} · {item.distance} {t("km (sample)")}</p>
            <Row
              label="Estimated queue wait"
              value={item.available ? `${item.wait}–${item.wait + 10} ${t("min")}` : 'Unavailable'}
            />
            <Row label="Estimated travel" value={`${item.travel} ${t("min")} (${t("sample")})`} />
            <Row label="Estimated total before service" value={item.wait == null ? '—' : `${item.travel + item.wait} ${t("min")}`} />
            <Row label={t("Available services")} value={item.available ? item.services.length : '—'} />
            <Row label="Capacity" value={`${item.waiting} / ${item.capacity} · ${t("sample")}`} />
            <LocalButton
              disabled={!item.available || item.waiting >= item.capacity || (remote && !sampleRemoteJoinAllowed(item, { consent: locationConsent, manual: location === 'denied' || location === 'manual' || location === 'gulshan' }))}
              onClick={() => {
              setPackageIds([]); setStaffId(''); setPerServiceStaff({});
              setBranch(item.name);
              go('services');
            }}
            >{t("Choose")} {item.name} <ArrowRight size={16} /></LocalButton>
          </Panel>)}
          {!visibleBranches.length && <p className={styles.muted}>{t("No matching sample branches.")}</p>}
        </>}
        {screen === 'services' && <>
          {availablePackages.length > 0 && <Panel title="Featured packages">
            {availablePackages.map(item => {
              const checked = validPackageIds.includes(item.id);
              const overlaps = !checked && item.services.some(id => includedIds.has(id));
              const totals = catalogTotals(item.services);
              const pricing = previewDiscount(totals.price, item.discountType, item.discountValue);
              return <label className={styles.choice} data-selected={checked} key={item.id}>
                <span className={styles.choiceText}><strong>{item.name}</strong><small>{item.highlight ? `${t('Featured')} · ` : ''}{totals.duration} {t('min')} · {t('Save')} {money(pricing.discount)}</small><strong>{money(pricing.total)}</strong>{overlaps && <small>{t("Overlaps with selected package")}</small>}</span>
                <input type="checkbox" checked={checked} disabled={overlaps} onChange={event => setPackageIds(old => event.target.checked ? [...new Set([...old, item.id])] : old.filter(id => id !== item.id))} />
              </label>;
            })}
          </Panel>}
          {selectedPackageInvalid && <div className={styles.warning}>{t("A selected sample package is no longer available.")} <LocalButton variant="outline" onClick={() => setPackageIds(baseSummary.selectedPackages.map(item => item.id))}>{t("Review remaining choices")}</LocalButton></div>}
          {suggestedPackage && <div className={styles.notice}>{t("Save with")} {suggestedPackage.name}. <LocalButton variant="outline" onClick={() => setPackageIds(old => [...old, suggestedPackage.id])}>{t("Choose compatible package")}</LocalButton></div>}
          <Panel title="Individual services">
            <SelectAll selection={selection} label={t("Select all compatible services")} deselectLabel={t("Deselect all")} />
            {sampleServices.filter(service => branchRecord?.services.includes(service.id)).map(service => {
              const included = includedIds.has(service.id);
              return <label className={styles.row} key={service.id}>
              <span>{service.name} · {service.minutes} {t("min")}</span>
              {included ? <strong>{t("Included")}</strong> : <>
                <SelectionCheckbox
                  label={`${t("Select")} ${service.name}`}
                  checked={selection.has(service.id)}
                  onChange={checked => selection.toggle(service.id, checked)}
                />
                <strong>
                  {money(service.price)}
                </strong>
              </>}
            </label>;
            })}
          </Panel>
          <Panel>
            <Row
              label={`${summary.services.length} ${t("services")} · ${summary.minutes} ${t("min")}`}
              value={money(summary.finalTotal ?? summary.total)}
            />
            <LocalButton disabled={!summary.services.length || selectedPackageInvalid || !branchRecord?.available} onClick={() => go('staff')}>{t("Continue")} <ArrowRight size={16} /></LocalButton>
          </Panel>
        </>}
        {screen === 'staff' && <>
          <Panel title={t("Staff preference")}>
            <p className={styles.muted}>{t("Optional · sample qualified staff for selected services")}</p>
            <div className={styles.options}>
              {staffModes.map(([id, label]) => (
                <label key={id} className={styles.choice} data-selected={staffMode === id}>
                  <input type="radio" name="staff-preference" checked={staffMode === id} onChange={() => setStaffMode(id)} />
                  <span className={styles.choiceText}>{t(label)}</span>
                </label>
              ))}
            </div>
            <p className={styles.muted}>{t("Illustrative skills, ratings and estimated wait only. New staff remain eligible.")}</p>
            {staffMode === 'preferred' && <label>{t("Compare eligible staff")}<select value={staffSort} onChange={event => setStaffSort(event.target.value)}><option value="rated">{t("Best rated")}</option><option value="fastest">{t("Fastest available")}</option></select></label>}
            {staffMode === 'preferred' && (sharedStaff.length ? (
              <label className={styles.choiceText}>
                {t("Shared staff for all selected services")}
                <select value={sharedStaff.some((item) => item.id === staffId) ? staffId : ''} onChange={(event) => setStaffId(event.target.value)}>
                  <option value="">{t("Choose staff")}</option>
                  {sharedStaff.map((item) => <option key={item.id} value={item.id}>{item.name} · {item.rating == null ? t('New staff') : `${item.rating}/5 · ${item.reviews} ${t('reviews')}`}</option>)}
                </select>
              </label>
            ) : <>
              <p className={styles.muted}>{t("No shared staff member is qualified for every selected service. Choose staff per service.")}</p>
              {draftSummary.services.map((service) => (
                <label className={styles.choiceText} key={service.id}>
                  {service.name}
                  <select value={perServiceStaff[service.id] || ''} onChange={(event) => setPerServiceStaff((old) => ({ ...old, [service.id]: event.target.value }))}>
                    <option value="">{t("Choose staff")}</option>
                    {eligibleSampleStaff([service.id], staffSort, branchId).map((item) => <option key={item.id} value={item.id}>{item.name} · {item.rating == null ? t('New staff') : `${item.rating}/5`}</option>)}
                  </select>
                </label>
              ))}
            </>)}
            {staffMode !== 'preferred' && <>
              <p className={styles.muted}>{t(sharedStaff.length ? 'Shared eligible staff · Sample' : 'Separate qualified staff by service · Sample')}</p>
              {assignments.map((item) => <Row key={item.service} label={sampleServices.find((service) => service.id === item.service)?.name} value={item.name || 'No eligible staff'} />)}
              {sharedStaff.map((item) => <Row key={item.id} label={item.name} value={`${item.rating == null ? t('New staff') : `${item.rating}/5 · ${item.reviews} ${t('reviews')}`} · ${item.wait} ${t("min")}`} />)}
            </>}
          </Panel>
          <div className={styles.notice}>{t("Confirmed staff changes require your approval.")}</div>
          <div className={styles.actions}>
            <LocalButton variant="outline" onClick={() => go('services')}>{t("Back")}</LocalButton>
            <LocalButton disabled={!staffValid} onClick={() => go('otp')}>{t("Continue")}</LocalButton>
          </div>
        </>}
        {screen === 'otp' && <>
          <Panel title="Secure verification">
            <p className={styles.muted}>{t("Optional for walk-ins. This example never sends an SMS or collects your phone number.")}</p>
            <label htmlFor="sample-phone">{t("Sample mobile number")}</label>
            <input id="sample-phone" value="+880 1X XXXX XXXX" readOnly />
            <LocalButton onClick={() => {
              setOtpSent(true);
              setOtpError('');
            }}>
              {otpSent ? 'Resend sample code' : 'Send sample code'}
            </LocalButton>
            {otpSent && <p role="status">{t("Sample code: 123456")}</p>}
            <label htmlFor="sample-otp">{t("Verification code")}</label>
            <input
              id="sample-otp"
              inputMode="numeric"
              maxLength={6}
              value={otp}
              onChange={event => setOtp(event.target.value.replace(/\D/g, ''))}
              placeholder={t("Sample code only")}
            />
            {otpError && <ErrorAlert message={t(otpError)} className={styles.warning}>{t(otpError)}</ErrorAlert>}
            <LocalButton onClick={verifySample}>{t("Verify sample phone")}</LocalButton>
          </Panel>
          <LocalButton
            variant="outline"
            onClick={() => {
            setRecognized(false);
            go('confirm');
          }}
          >{t("Continue anonymously")}</LocalButton>
        </>}
        {screen === 'confirm' && <>
          <Panel title="Visit summary">
            <Row label="Branch" value={branch} />
            <Row label={t("Staff preference")} value={staff} />
            {summary.services.map(service => <Row key={service.id} label={service.name} value={money(service.price)} />)}
            <Row label="Individual service total" value={money(summary.subtotal)} />
            <Row label="Package savings" value={`−${money(summary.savings)}`} />
            <label className={styles.choiceText}>{t("First-time bonus scenario · sample")}
              <select value={bonusScenario} onChange={(event) => setBonusScenario(event.target.value)}>
                {bonusScenarios.map(([id, label]) => <option key={id} value={id}>{t(label)}</option>)}
              </select>
            </label>
            <Row label="Recognition" value={recognized ? 'Sample verified · business-wide' : 'Anonymous'} />
            <Row label="First-time bonus" value={`−${money(summary.bonus)}`} />
            <Row label="Total price" value={money(summary.finalTotal)} />
            <p className={styles.muted}>{t("Applied synthetic bonus")}: {bonusConfig.enabled ? `${bonusConfig.value} ${t(bonusConfig.type)} · ${t("minimum")} ${money(Number(bonusConfig.minimum))}` : t('Disabled')}. {t("Eligibility")}: {summary.bonusEligible ? t('Eligible sample') : t('Not eligible')}. {t("No real bonus is issued.")}</p>
          </Panel>
          <Panel title="Time & payment">
            <label>{t("Sample owner payment policy")}<select value={paymentTiming} onChange={event => setPaymentTiming(event.target.value)}><option value="before">{t("Before service")}</option><option value="after">{t("After service")}</option></select></label>
            <Row label="Estimated queue wait" value="10–20 min (sample)" />
            <Row label="Service duration" value={`${summary.minutes} ${t("min")}`} />
            <Row
              label="Estimated total"
              value={`${summary.minutes + 10}–${summary.minutes + 20} ${t("min")} (${t("sample")})`}
            />
            <Row
              label="Payment policy"
              value={paymentTiming === 'before' ? 'Before service' : 'After service'}
            />
            <p className={styles.notice}>{t("No payment execution or real ticket creation in this preview.")}</p>
          </Panel>
          <LocalButton
            disabled={!summary.services.length || !staffValid}
            onClick={() => {
              setConfirmed({ summary: structuredClone(draftSummary), branchId, branch, staff, assignments: assignments.map((item) => ({ ...item })), paymentTiming });
              setRecovery(null); setAlternativeId(''); setPhase('WAITING'); setStageIndex(0); setPaymentStatus('Pending'); setStaffRatings({}); setRating(0);
              go(paymentTiming === 'before' ? 'payment' : 'tracking');
            }}
          >{t("Preview confirmation & join")}</LocalButton>
          <LocalButton variant="outline" onClick={() => go('services')}>{t("Edit services")}</LocalButton>
        </>}
        {screen === 'payment' && confirmed && <>
          <Panel title="Sample payment stage">
            <Row label="Confirmed policy" value={confirmed.paymentTiming === 'before' ? 'Before service' : 'After service'} />
            <Row label="Confirmed visit total (sample)" value={money(confirmed.summary.finalTotal)} />
            <Row label="Payment status" value={`${t(paymentStatus)} · ${t("sample only")}`} />
            <p className={styles.notice}>{t("No payment method, collection or refunds are integrated.")}</p>
            {paymentStatus !== 'Success' && <div className={styles.actions}>
              <LocalButton onClick={() => setPaymentStatus('Success')}>{paymentStatus === 'Failed' ? 'Retry sample payment' : 'Simulate payment success'}</LocalButton>
              <LocalButton variant="outline" onClick={() => setPaymentStatus('Failed')}>{t("Simulate failure")}</LocalButton>
            </div>}
          </Panel>
          <LocalButton disabled={paymentStatus !== 'Success'} onClick={() => go(confirmed.paymentTiming === 'after' ? 'feedback' : 'tracking')}>{t("Continue")}</LocalButton>
        </>}
        {['tracking', 'called', 'serving', 'offline'].includes(screen) && confirmed && <>
          <TicketPreview screen={screen} summary={summary} branch={confirmed.branch} staff={confirmedStaff} stages={journeyStages} stageIndex={stageIndex} phase={phase} token={confirmed.token} />
          {phase === 'HOLD' ? <><p className={styles.notice}>{t("Sample stage interrupted. Completed stages and confirmed price are retained.")}</p><LocalButton onClick={() => recoverStage('resume')}>{t("Resume current sample stage")}</LocalButton>{recovery?.phase !== 'SERVING' && <LocalButton variant="danger-outline" onClick={() => recoverStage('cancel')}>{t("Cancel remaining sample visit")}</LocalButton>}</> : screen === 'offline' ? <LocalButton onClick={() => go(phase === 'SERVING' ? 'serving' : phase === 'CALLED' ? 'called' : 'tracking')}>{t("Reconnect & refresh sample")}</LocalButton> : <LocalButton onClick={advanceJourney}>{phase === 'WAITING' ? 'Preview called state' : phase === 'CALLED' ? 'Preview start service' : 'Complete current sample stage'}</LocalButton>}
          {screen !== 'offline' && ['WAITING','CALLED','SERVING'].includes(phase) && <LocalButton variant="outline" onClick={() => recoverStage('interrupt')}>{t("Simulate stage interruption")}</LocalButton>}
          {phase === 'WAITING' && <LocalButton variant="danger-outline" onClick={() => endVisit('CANCELLED')}>{t("Cancel remaining sample visit")}</LocalButton>}
          {phase === 'CALLED' && <LocalButton variant="outline" onClick={() => endVisit('NO_SHOW')}>{t("Simulate no-show")}</LocalButton>}
          <Panel title="Notifications · Preview only">
            <label className={styles.choice}><input type="checkbox" checked={notificationOptIn} onChange={event => { setNotificationOptIn(event.target.checked); setNotificationState('Not sent'); }} /> {t("Opt in to example notifications")}</label>
            <label>{t("Event")}<select value={notificationType} onChange={event => { setNotificationType(event.target.value); setNotificationState('Not sent'); }}>{['Approaching turn', 'Called / recall', 'Delay', 'Transfer', 'Closure', 'Completion', 'Appointment reminder'].map(event => <option key={event} value={event}>{t(event)}</option>)}</select></label>
            <Row label={notificationType} value={notificationState} />
            <div className={styles.actions}><LocalButton disabled={!notificationOptIn} onClick={() => setNotificationState('Delivered in preview')}>{notificationState === 'Failed' ? 'Retry example' : 'Simulate delivery'}</LocalButton><LocalButton disabled={!notificationOptIn} variant="outline" onClick={() => setNotificationState('Failed')}>{t("Simulate failure")}</LocalButton></div>
            <p className={styles.muted}>{t("No external messages or push notifications are sent.")}</p>
          </Panel>
        </>}
        {screen === 'terminal' && confirmed && <Panel title="Sample visit ended"><StatusPill status={phase}>{t(phase)}</StatusPill><p>{t("Completed stages remain in the local history. No live record changed.")}</p>{journeyStages.map((stage, index) => <Row key={stage.id} label={stage.name} value={index < stageIndex ? 'Completed' : phase} />)}<LocalButton onClick={resetVisit}>{t("Start another preview")}</LocalButton></Panel>}
        {screen === 'consent' && confirmed && <>
          <p className={styles.muted}>{t("Your confirmed staff member is temporarily unavailable.")}</p>
          <Panel title="Proposed replacement">
            <Row label="Original staff" value={confirmedStaff || 'Not confirmed'} />
            <Row label="Reason" value="Unexpected absence" />
            {replacements.map(item => <Row key={item.service} label={`${item.name} → ${t("proposed for")} ${item.service}`} value={item.candidate ? `${item.candidate.name} · ${item.candidate.rating ?? t('New staff')} · ${item.candidate.wait} ${t('min')}` : 'No qualified alternative'} />)}
            <label className={styles.choice}><input type="checkbox" checked={replacementFailure} onChange={event => setReplacementFailure(event.target.checked)} /> {t("Simulate replacement failure")}</label>
            <Row label="Service duration" value={`${summary.minutes} ${t("min")}`} />
            <Row label="Price difference" value="৳0" />
          </Panel>
          <p className={styles.notice}>{t("Your original selection remains until you approve a change.")}</p>
          {['Accept replacement', 'Wait for original staff', 'Decline change', 'Cancel visit'].map((action, index) => <LocalButton
            key={action}
            variant={index === 0 ? 'primary' : index === 3 ? 'danger-outline' : 'outline'}
            disabled={index === 3 && phase === 'SERVING'}
            onClick={() => index === 0 ? applyReplacement() : index === 3 ? endVisit('CANCELLED') : go(phase === 'SERVING' ? 'serving' : phase === 'CALLED' ? 'called' : 'tracking')}
          >
            {t(action)}
          </LocalButton>)}
        </>}
        {screen === 'alternative' && confirmed && <>
          <p className={styles.muted}>{t("Example temporary closure due to a power outage.")}</p>
          <Panel title="Suggested branch">
            <label>{t('Choose an alternative branch')}<select value={alternative?.id || ''} onChange={event => setAlternativeId(event.target.value)}><option value="">{t('No compatible open sample branch')}</option>{alternatives.map(item => <option key={item.id} value={item.id}>{item.name} · {item.wait} {t("min")}</option>)}</select></label>
            <Row label="Original ticket" value={confirmed.token || 'A-034'} />
            <Row label="Alternative" value={alternative?.name || 'No compatible open sample branch'} />
            <Row label="Estimated wait" value={alternative ? `${alternative.wait} ${t("min")} (${t("sample")})` : 'Unknown'} />
            <Row label="Price difference" value="৳0" />
            <Row label="Services" value={summary.services.map(service => service.name).join(' + ')} />
          </Panel>
          <p className={styles.notice}>{t("The original ticket remains until an approved replacement succeeds.")}</p>
          <label className={styles.choice}><input type="checkbox" checked={branchTransferFailure} onChange={event => setBranchTransferFailure(event.target.checked)} /> {t("Simulate replacement failure")}</label>
          <LocalButton disabled={!alternative} onClick={() => {
            const result = sampleBranchReplacement(confirmed, stageIndex, phase, alternative.id, { consent: true, fail: branchTransferFailure });
            if (!result.ok) { localDecision(result.reason); return; }
            setConfirmed(result.journey);
            setAlternativeId('');
            setPhase('WAITING');
            go('tracking');
          }}>{t("Accept alternative")}</LocalButton>
          <LocalButton variant="outline" onClick={() => { go(phase === 'CALLED' ? 'called' : 'tracking'); localDecision('Original ticket retained'); }}>{t("Decline and keep original ticket")}</LocalButton>
          <LocalButton variant="danger-outline" onClick={() => endVisit('CANCELLED')}>{t("Cancel visit")}</LocalButton>
        </>}
        {screen === 'feedback' && confirmed && phase === 'COMPLETED' && <>
          <Panel>
            <div className={styles.center}>
              <CheckCircle2 size={24} />
              <StatusPill status="COMPLETED">{t("COMPLETED")}</StatusPill>
              <div className={styles.token}>{confirmed.token || 'A-034'}</div>
            </div>
            {summary.services.map(service => <Row key={service.id} label={service.name} value="Completed (sample)" />)}
            <Row label="Final confirmed price" value={money(summary.finalTotal ?? summary.total)} />
          </Panel>
          <Panel title="Sample visit rating">
            <p className={styles.center}>{t("How was your visit?")}</p>
            <div className={styles.rating} role="group" aria-label={t("Visit rating")}>
              {[1, 2, 3, 4, 5].map(value => <button
                type="button"
                key={value}
                aria-label={`${value} ${t("stars")}`}
                aria-pressed={rating === value}
                onClick={() => setRating(value)}
              >
                {value <= rating ? '★' : '☆'}
              </button>)}
            </div>
            <label htmlFor="sample-feedback">{t("Optional sample feedback (no personal information)")}</label>
            <textarea
              id="sample-feedback"
              value={feedback}
              maxLength={300}
              onChange={event => setFeedback(event.target.value)}
            />
            {[...new Set(confirmed.assignments.map(item => item.name))].map(name => <label key={name}>{name} · {t("sample staff rating")}<select value={staffRatings[name] || ''} onChange={event => setStaffRatings(old => ({ ...old, [name]: Number(event.target.value) }))}><option value="">{t("Choose rating")}</option>{[1, 2, 3, 4, 5].map(value => <option key={value}>{value}</option>)}</select></label>)}
            <LocalButton disabled={!rating || [...new Set(confirmed.assignments.map(item => item.name))].some(name => !staffRatings[name])} onClick={() => localDecision('Sample feedback reviewed')}>{t("Preview feedback")}</LocalButton>
          </Panel>
          <LocalButton variant="outline" onClick={resetVisit}>{t("Done")}</LocalButton>
        </>}
        {notice && <div className={styles.notice} role="status">
          {t(notice)} — {t("preview only. No live ticket changed.")}
        </div>}
      </div>
    </main>
    <footer className="public-footer">{t("QueueBee design preview · no real queue operations")}</footer>
  </div>;
}
