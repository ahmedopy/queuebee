'use client';

import CustomerLanguageSwitch from '@/components/customer-language-switch';
import { useCustomerLanguage } from '@/hooks/use-customer-language';

import { toastError } from '@/components/error-toast';
import Link from 'next/link';
import { useState } from 'react';
import { usePreviewState } from '@/hooks/use-preview-state';
import Brand from '@/components/brand';
import { Button, Field, StatusPill } from '@/components/ui';
import { SelectAll, SelectionCheckbox, useBulkSelection } from './bulk-selection';
import {
  APPOINTMENT_SERVICES, SAMPLE_DATE, SAMPLE_OPERATORS, SLOT_TIMES,
  DEFAULT_APPOINTMENT_POLICY, policySlots, policySelection, policySlotAvailable, dateOffset, minuteOf, operatorFor, sampleSlotAvailable, serviceFor, appointmentSelection, appointmentStaffOptions, multiStageSlotAvailable, sampleArrivalAllowed,
} from '@/lib/appointment-preview.mjs';
import styles from './appointment-preview.module.css';
import customer from './customer-journey.module.css';

const money = (amount) => `৳${amount.toLocaleString('en-BD')}`;
const steps = {
  booking: 'Book an appointment',
  review: 'Review appointment',
  confirmed: 'Appointment reserved',
  checkin: 'Appointment check-in',
  reschedule: 'Reschedule appointment',
  cancelled: 'Review cancellation',
  'cancelled-done': 'Sample reservation cancelled',
  'no-show': 'Sample no-show',
  ticket: 'Your sample ticket',
};

function Panel({ title, children }) {
  return <section className={customer.panel}><h2>{title}</h2>{children}</section>;
}

function DetailRow({ label, value }) {
  return <div className={customer.row}><span>{label}</span><strong>{value}</strong></div>;
}

function endTime(time, duration) {
  if (!time) return '—';
  const minutes = minuteOf(time) + duration;
  return `${String(Math.floor(minutes / 60)).padStart(2, '0')}:${String(minutes % 60).padStart(2, '0')}`;
}

function Summary({ booking }) {
  const service = booking.summary || appointmentSelection(booking.services || [], booking.packageSelected);
  return <>
    <DetailRow label="Branch" value={booking.branch} />
    <DetailRow label="Services" value={service.name} />
    <DetailRow label="Staff" value={service.stages.map((item) => `${item.name}: ${operatorFor(booking.staffByService?.[item.id])?.name || 'Not selected'}`).join(' · ')} />
    <DetailRow label="Appointment" value={`${booking.date} · ${booking.time || 'Not selected'}`} />
    <DetailRow label="Estimated completion" value={endTime(booking.time, service.minutes)} />
    <DetailRow label="Duration" value={`${service.minutes} min`} />
    <DetailRow label="Package savings" value={money(service.savings)} />
    <DetailRow label="Total price" value={money(service.price)} />
  </>;
}

export default function CustomerAppointmentPreview() {
  const { language, t } = useCustomerLanguage();
  const [policy] = usePreviewState('appointment-policy', DEFAULT_APPOINTMENT_POLICY);
  const [screen, setScreen] = useState('booking');
  const [draft, setDraft] = useState({ branch: 'Dhanmondi', services: [], packageSelected: true, sharedStaff: 'rafi', staffByService: {}, date: SAMPLE_DATE, time: '' });
  const [booking, setBooking] = useState(null);
  const [otpSent, setOtpSent] = useState(false);
  const [otp, setOtp] = useState('');
  const [verified, setVerified] = useState(false);
  const [consent, setConsent] = useState(false);
  const [message, setMessage] = useState('');
  const [arrivalOffset, setArrivalOffset] = useState(0);
  const [hoursBefore, setHoursBefore] = useState(24);
  const [changeReason, setChangeReason] = useState('');
  const eligibleIds = ['haircut', 'wash', 'beard', 'facial'].filter((id) => !draft.packageSelected || !['haircut', 'wash'].includes(id));
  const bookingService = screen === 'reschedule' && booking ? booking.summary : policySelection(appointmentSelection(draft.services, draft.packageSelected), policy);
  const sharedOperators = appointmentStaffOptions(bookingService.stages.map((item) => item.id));
  const sharedStaff = sharedOperators.some((item) => item.id === draft.sharedStaff) ? draft.sharedStaff : '';
  function assignmentFor(time) {
    if (draft.sharedStaff !== 'automatic') return Object.fromEntries(bookingService.stages.map(item => [item.id, sharedOperators.length ? sharedStaff : draft.staffByService[item.id] || '']));
    function search(index, selected) {
      if (index === bookingService.stages.length) return policySlotAvailable({ ...draft, time, stages: bookingService.stages, staffByService: selected }, policy) ? selected : null;
      const stage = bookingService.stages[index];
      for (const operator of appointmentStaffOptions([stage.id])) {
        const result = search(index + 1, { ...selected, [stage.id]: operator.id });
        if (result) return result;
      }
      return null;
    }
    return search(0, {}) || {};
  }
  const staffByService = assignmentFor(draft.time);
  const available = time => policySlotAvailable({ ...draft, time, stages: bookingService.stages, staffByService: assignmentFor(time) }, policy);
  const valid = Boolean(draft.time && available(draft.time));
  const canCancel = booking?.status === 'Reserved' && hoursBefore >= Number(booking.policy.cancelCutoff) && (!booking.policy.reasonRequired || changeReason.trim());
  const canReschedule = booking?.status === 'Reserved' && hoursBefore >= Number(booking.policy.rescheduleCutoff) && (!booking.policy.reasonRequired || changeReason.trim());
  const arrivalAllowed = sampleArrivalAllowed(arrivalOffset, Number(booking?.policy?.early ?? policy.early), Number(booking?.policy?.late ?? policy.late));

  function go(next) {
    setMessage('');
    setScreen(next);
  }

  function updateDraft(field, value) {
    setDraft((old) => ({ ...old, [field]: value, time: '' }));
    setConsent(false);
  }

  function verifyPhone() {
    if (!otpSent || otp !== '123456') {
      setMessage('Enter sample code 123456.');
      toastError('Enter sample code 123456.');
      return;
    }
    setVerified(true);
    setMessage('Sample phone verified. No SMS was sent.');
  }

  function confirmBooking() {
    if (!verified || !valid) return;
    setBooking({ ...draft, services: [...draft.services], staffByService: { ...staffByService }, summary: structuredClone(bookingService), policy: structuredClone(policy), status: 'Reserved' });
    go('confirmed');
  }

  function startReschedule() {
    setDraft({ ...booking, time: '' });
    setConsent(false);
    go('reschedule');
  }

  function confirmReschedule() {
    if (!booking || !consent || !valid || !canReschedule) return;
    setBooking({ ...booking, date: draft.date, time: draft.time, sharedStaff: draft.sharedStaff, staffByService: { ...staffByService } });
    go('confirmed');
  }

  function reset() {
    setBooking(null);
    setDraft((old) => ({ ...old, time: '' }));
    setConsent(false);
    setOtp('');
    setOtpSent(false);
    setVerified(false);
    go('booking');
  }

  const choosing = ['booking', 'reschedule'].includes(screen);
  return (
    <div lang={language} className={`public-body ${customer.surface} ${customer.preview}`}>
      <header className="public-topbar"><Brand href="/preview/customer" /><CustomerLanguageSwitch /><span>Appointment preview</span></header>
      <main className="public-main">
        <div className={customer.previewBanner}><strong>Design preview</strong> Illustrative data · no live changes</div>
        <div className={customer.context}><h1>{t(steps[screen])}</h1><p>Glow Salon · {booking?.branch || draft.branch}</p></div>
        <div className={customer.stack}>
          {choosing && <>
            {screen === 'reschedule' && booking && <Panel title="Current appointment"><Summary booking={booking} /></Panel>}
            <Panel title="Choose date & time">
              <div className={styles.form}>
                {screen === 'booking' && <>
                  <Field label="Branch"><select value={draft.branch} onChange={(event) => updateDraft('branch', event.target.value)}><option>Dhanmondi</option><option>Gulshan</option></select></Field>
                  <fieldset>
                    <legend>Sample package</legend>
                    <label className={customer.choice}><input type="checkbox" checked={draft.packageSelected} onChange={(event) => {
                      const checked = event.target.checked;
                      setDraft((old) => ({ ...old, packageSelected: checked, services: checked ? old.services.filter((id) => !['haircut', 'wash'].includes(id)) : old.services, time: '' }));
                      setConsent(false);
                    }} /> Hair care combo · ৳650</label>
                  </fieldset>
                  <fieldset>
                    <legend>Individual services</legend>
                    <SelectAll selection={{ total: eligibleIds.length, all: eligibleIds.every((id) => draft.services.includes(id)), mixed: eligibleIds.some((id) => draft.services.includes(id)) && !eligibleIds.every((id) => draft.services.includes(id)), selectAll: (checked) => updateDraft('services', checked ? eligibleIds : []) }} />
                    {appointmentSelection(['haircut', 'wash', 'beard', 'facial'], false).stages.map((item) => (
                      <label key={item.id} className={customer.choice}>
                        <SelectionCheckbox label={item.name} disabled={!eligibleIds.includes(item.id)} checked={!eligibleIds.includes(item.id) || draft.services.includes(item.id)} onChange={(checked) => updateDraft('services', checked ? [...new Set([...draft.services, item.id])] : draft.services.filter((id) => id !== item.id))} />
                        {item.name} · {item.minutes} min · {eligibleIds.includes(item.id) ? money(item.price) : 'Included in package'}
                      </label>
                    ))}
                  </fieldset>
                </>}
                {sharedOperators.length ? <Field label="Shared staff (sample)">
                  <select value={draft.sharedStaff === 'automatic' ? 'automatic' : sharedStaff} onChange={(event) => updateDraft('sharedStaff', event.target.value)}>
                    <option value="">{t("Choose staff")}</option>
                    <option value="automatic">No preference · best fit (sample)</option>
                    {sharedOperators.map((item) => <option key={item.id} value={item.id}>{item.name} · {item.resource}</option>)}
                  </select>
                </Field> : <>
                  <p className={customer.muted}>Select qualified staff for each service; no shared staff is qualified for this combination.</p>
                  {bookingService.stages.map((stage) => <Field label={stage.name} key={stage.id}>
                    <select value={draft.staffByService[stage.id] || ''} onChange={(event) => updateDraft('staffByService', { ...draft.staffByService, [stage.id]: event.target.value })}>
                      <option value="">{t("Choose staff")}</option>
                      {appointmentStaffOptions([stage.id]).map((item) => <option key={item.id} value={item.id}>{item.name} · {item.resource}</option>)}
                    </select>
                  </Field>)}
                </>}
                <Field label="Appointment date"><input type="date" min={SAMPLE_DATE} max={dateOffset(SAMPLE_DATE, Number(policy.maxAdvance))} value={draft.date} onChange={(event) => updateDraft('date', event.target.value)} /></Field>
                <fieldset>
                  <legend>Available time slots (sample)</legend>
                  <div className={styles.slotGrid}>
                    {policySlots(policy).map((time) => <Button key={time} type="button" variant={draft.time === time ? 'primary' : 'outline'} disabled={!available(time)} aria-pressed={draft.time === time} onClick={() => { setDraft((old) => ({ ...old, time })); setConsent(false); }}>{time}</Button>)}
                  </div>
                </fieldset>
              </div>
              <DetailRow label="Estimated duration" value={`${bookingService.minutes} min`} />
              <DetailRow label="Total price" value={money(bookingService.price)} />
            </Panel>
            {screen === 'booking' ? <>
              <Panel title="Phone verification">
                <DetailRow label="Sample phone" value="+880 •••• 1234" />
                {!verified ? <div className={styles.form}>
                  <Button variant="outline" onClick={() => { setOtpSent(true); setMessage('Sample code: 123456. No SMS was sent.'); }}>Send sample code</Button>
                  {otpSent && <>
                    <Field label="Verification code"><input value={otp} inputMode="numeric" maxLength={6} autoComplete="off" onChange={(event) => setOtp(event.target.value.replace(/\D/g, '').slice(0, 6))} /></Field>
                    <Button variant="outline" onClick={verifyPhone}>Verify sample phone</Button>
                  </>}
                </div> : <StatusPill status="ACTIVE">Sample verified</StatusPill>}
              </Panel>
              <Button disabled={!valid || !verified} onClick={() => go('review')}>{t("Review appointment")}</Button>
              <p className={customer.muted}>Booking alone does not create an active queue ticket.</p>
            </> : <>
              <Panel title="Confirm the new slot">
                <DetailRow label="New time" value={`${draft.date} · ${draft.time || 'Select a time'}`} />
                <DetailRow label="Price difference" value={money(0)} />
                <Field label="Hours before original appointment (sample)"><input type="number" min="0" value={hoursBefore} onChange={event => setHoursBefore(Math.max(0, Number(event.target.value)))} /></Field>
                <Field label="Reason (sample)"><input value={changeReason} onChange={event => setChangeReason(event.target.value)} /></Field>
                {!canReschedule && <p role="alert">Sample rescheduling cutoff or required reason has not been satisfied.</p>}
                <label className={customer.choice}><input type="checkbox" checked={consent} onChange={(event) => setConsent(event.target.checked)} /> I agree to the new time and staff.</label>
                <p className={customer.muted}>The original appointment remains until a replacement is confirmed. Real availability and policy must be verified by the backend.</p>
              </Panel>
              <Button disabled={!valid || !consent || !canReschedule} onClick={confirmReschedule}>Confirm sample reschedule</Button>
              <Button variant="outline" onClick={() => go('confirmed')}>Keep original appointment</Button>
            </>}
          </>}
          {screen === 'review' && <>
            <Panel title="Appointment summary"><Summary booking={{ ...draft, staffByService, summary: bookingService }} /><DetailRow label="Phone verification" value="Sample verified" /></Panel>
            <Button disabled={!verified || !valid} onClick={confirmBooking}>Confirm sample appointment</Button>
            <Button variant="outline" onClick={() => go('booking')}>Edit selection</Button>
          </>}
          {screen === 'confirmed' && booking && <>
            <Panel title="Reservation details"><StatusPill status="ACTIVE">Reserved · Sample</StatusPill><Summary booking={booking} /><p className={customer.muted}>No active queue ticket yet. Real appointment reminders and cancellation policy require backend integration.</p></Panel>
            <Button onClick={() => { setConsent(false); setArrivalOffset(0); go('checkin'); }}>Preview check-in</Button>
            <Button variant="outline" onClick={startReschedule}>{t("Reschedule appointment")}</Button>
            <Button variant="outline" onClick={() => { setConsent(false); go('cancelled'); }}>{t("Review cancellation")}</Button>
          </>}
          {screen === 'checkin' && booking && <>
            <Panel title="Confirm arrival"><Summary booking={booking} /><p className={customer.muted}>Sample arrival window: {booking.policy.early} minutes early to {booking.policy.late} minutes late. Real rules require backend validation.</p><Field label="Arrival scenario (sample)"><select value={arrivalOffset} onChange={(event) => { setArrivalOffset(Number(event.target.value)); setConsent(false); }}><option value={-30}>Too early · 30 min before</option><option value={-10}>Early · within window</option><option value={0}>On time</option><option value={5}>Late · within window</option><option value={20}>Too late · 20 min after</option></select></Field>{!arrivalAllowed && <p role="alert" className={customer.warning}>Outside the sample check-in window. Review or reschedule; no ticket created.</p>}<label className={customer.choice}><input type="checkbox" checked={consent} onChange={(event) => setConsent(event.target.checked)} /> I have arrived at this branch.</label></Panel>
            <fieldset disabled={!arrivalAllowed}><Button disabled={!verified || !consent || booking.status !== 'Reserved'} onClick={() => { if (arrivalAllowed && booking.status === 'Reserved') { setBooking(old => ({ ...old, status: 'Checked in' })); go('ticket'); } }}>Preview confirmed check-in</Button></fieldset>
            {booking.status === 'Reserved' && arrivalOffset > Number(booking.policy.noShow) && <Button variant="outline" onClick={() => { setBooking(old => ({ ...old, status: 'No-show' })); go('no-show'); }}>Apply sample no-show</Button>}
            <Button variant="outline" onClick={() => go('confirmed')}>Back to appointment</Button>
          </>}
          {screen === 'ticket' && booking && <>
            <Panel title="Sample check-in complete"><div className={customer.center}><StatusPill status="WAITING" /><div className={customer.token}>A-034</div><strong>{booking.summary.name}</strong></div><DetailRow label="Assigned staff" value={Object.values(booking.staffByService).map((id) => operatorFor(id)?.name).filter(Boolean).join(' · ')} /><DetailRow label={t("People ahead")} value="Not available" /><p className={customer.muted}>Illustrative ticket only. No real queue position or ticket was created.</p></Panel>
            <Button variant="outline" onClick={reset}>Start another preview</Button>
          </>}
          {screen === 'cancelled' && booking && <>
            <Panel title={t("Review cancellation")}><Summary booking={booking} /><p>Sample cancellation cutoff: {booking.policy.cancelCutoff} hours before arrival. Real cutoff, fees and refunds require an approved policy; no payment execution.</p><label className={customer.choice}><input type="checkbox" checked={consent} onChange={(event) => setConsent(event.target.checked)} /> Confirm sample cancellation.</label>
            <Field label="Hours before appointment (sample)"><input type="number" min="0" value={hoursBefore} onChange={event => setHoursBefore(Math.max(0, Number(event.target.value)))} /></Field>
            <Field label="Reason (sample)"><input value={changeReason} onChange={event => setChangeReason(event.target.value)} /></Field>
            {!canCancel && <p role="alert">Sample cancellation cutoff or required reason has not been satisfied.</p>}
            </Panel>
            <Button disabled={!consent || !canCancel} onClick={() => { if (!canCancel) return; setBooking(old => ({ ...old, status: 'Cancelled' })); go('cancelled-done'); }}>Cancel sample appointment</Button>
            <Button variant="outline" onClick={() => go('confirmed')}>Keep appointment</Button>
          </>}
          {screen === 'no-show' && <Panel title="Sample no-show"><p>No queue ticket was issued.</p><Button onClick={reset}>Start another preview</Button></Panel>}
          {screen === 'cancelled-done' && <Panel title={t("Sample reservation cancelled")}><p>No queue ticket or refund was issued.</p><Button onClick={reset}>Start another preview</Button></Panel>}
          {message && <div className={customer.notice} role="status">{message}</div>}
          <Link className="btn btn-outline" href="/preview/customer">Back to customer design preview</Link>
        </div>
      </main>
    </div>
  );
}
