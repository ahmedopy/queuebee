'use client';

import CustomerLanguageSwitch from '@/components/customer-language-switch';
import { useCustomerLanguage } from '@/hooks/use-customer-language';

import { useParams } from 'next/navigation';
import { useState } from 'react';
import Link from 'next/link';
import {
  ArrowLeft,
  CheckCheck,
  Clock3,
  MapPin,
  RefreshCw,
  ShieldCheck,
  TicketCheck,
  WifiOff,
  XCircle
} from 'lucide-react';
import Brand from '@/components/brand';
import { Button, EmptyState, ErrorNotice, Modal, Notice, StatusPill } from '@/components/ui';
import { api } from '@/lib/api';
import { useLive } from '@/hooks/use-live';
import { timeDisplay } from '@/lib/format.mjs';
import styles from '@/components/customer-journey.module.css';

const MESSAGES = {
  WAITING: {
    title: "You're in the queue!",
    detail: 'Stay comfortable. Your position updates automatically.',
    icon: Clock3
  },
  CALLED: { title: "It's your turn!", detail: 'Please proceed to the assigned counter.', icon: TicketCheck },
  SERVING: { title: 'Service in progress', detail: 'Your ticket has been picked up by the team.', icon: CheckCheck },
  COMPLETED: { title: 'All done. Thank you!', detail: 'We hope your visit went smoothly.', icon: CheckCheck },
  CANCELLED: { title: 'Ticket cancelled', detail: 'Your place in this queue has been released.', icon: XCircle },
  NO_SHOW: {
    title: 'You were marked no-show',
    detail: 'The team did not start service within the calling window.',
    icon: XCircle
  },
  EXPIRED: {
    title: 'This ticket has expired',
    detail: 'The queue day has closed. Please join again on a new day.',
    icon: Clock3
  }
};

export default function Track() {
  const { language, t } = useCustomerLanguage();
  const { trackingToken } = useParams(),
    [confirm, setConfirm] = useState(false),
    [busy, setBusy] = useState(false),
    [error, setError] = useState(null);
  const { data, loading, error: loadError, refresh } = useLive(() => api(`/public/tickets/${trackingToken}/`), [trackingToken],8000);
  const message = MESSAGES[data?.status] || MESSAGES.WAITING, Icon = message.icon;
  const progress = ['WAITING', 'CALLED', 'SERVING', 'COMPLETED'].indexOf(data?.status);
  async function cancel() {
    setBusy(true);
    setError(null);
    try {
      await api(`/public/tickets/${trackingToken}/cancel/`, { method: 'POST', data: {} });
      setConfirm(false);
      await refresh();
    } catch (e) {
      setError(e);
      setConfirm(false);
      await refresh();
    } finally {
      setBusy(false);
    }
  }
  return <div lang={language} className={`public-body ${styles.surface} ${styles.tracking}`}>
    <header className="public-topbar">
      <Brand href="/login" />
      <CustomerLanguageSwitch />
      <span>{t("Digital ticket tracking")}</span>
    </header>
    <main className="public-main">
      <div className="ticket-layout">
        <ErrorNotice error={error || loadError} onRetry={refresh} />
        {
          loading
            ? <div className="loading-state">{t("Checking your ticket…")}</div>
            : !data
              ? <EmptyState
                title={t("Ticket not found")}
                description={t("This tracking link may be invalid, or the ticket may no longer exist.")}
              />
              : <>
                <section className="ticket-hero" aria-label={t("Ticket status")}>
                  {loadError && (
                    <Notice tone="warning">
                      {t("Connection interrupted. This is the last known status, not current queue progress.")}
                    </Notice>
                  )}
                  <div className="ticket-status-mark">
                    <Icon size={30} />
                  </div>
                  <span className="eyebrow">{loadError ? t("LAST KNOWN DIGITAL TOKEN") : t("YOUR DIGITAL TOKEN")}</span>
                  <h1>{data.display_token}</h1>
                  <StatusPill status={data.status}>{t(data.status)}</StatusPill>
                  <h2 style={{ fontSize: 21, margin: '16px 0 5px' }}>{t(message.title)}</h2>
                  <p>{t(message.detail)}</p>
                  <strong className={styles.selectedName}>{data.service_name || t("Service")}</strong>
                  <div className="ticket-progress">
                    {['Joined', 'Called', 'Being served'].map((s, i) => <div className={progress > i ? 'past' : progress === i ? 'current' : ''} key={s}>{t(s)}</div>)}
                  </div>
                </section>
                <div className="ticket-details">
                  <div className="ticket-detail">
                    <span>{t("People ahead")}</span>
                    <strong>
                      {data.number_ahead === null || data.number_ahead === undefined ? '—' : data.number_ahead}
                    </strong>
                  </div>
                  <div className="ticket-detail">
                    <span>{t("Assigned counter")}</span>
                    <strong>
                      {data.counter_number != null ? `${t("Counter")} ${data.counter_number}` : t("Not called yet")}
                    </strong>
                  </div>
                  <div className="ticket-detail">
                    <span>{t("Service")}</span>
                    <strong style={{ fontSize: 14 }}>
                      {data.service_name || t("Service")}
                    </strong>
                  </div>
                  <div className="ticket-detail">
                    <span>{t("Joined at")}</span>
                    <strong style={{ fontSize: 14 }}>
                      {timeDisplay(data.created_at)}
                    </strong>
                  </div>
                </div>
                <div className="ticket-actions">
                  <Button variant="outline" icon={RefreshCw} onClick={() => refresh()}>{t("Refresh status")}</Button>
                  {data.can_cancel && data.status === 'WAITING' && <Button variant="danger-outline" icon={XCircle} onClick={() => setConfirm(true)}>{t("Cancel my waiting ticket")}</Button>}
                </div>
                <div className={`ticket-connection ${loadError ? styles.stale : ""}`} role="status">
                  <i />
                  {loadError ? t("Connection interrupted — last known status shown") : t("Automatically checking for updates every 8 seconds")}
                </div>
                <div className="notice notice-info" style={{ marginTop: 22 }}>
                  <ShieldCheck size={17} />
                  <span>{t("Your tracking link lets anyone with the link view this ticket. Only the original browser session can cancel it while it is waiting.")}</span>
                </div>
              </>
        }
      </div>
    </main>
    <footer className="public-footer">{t("Powered by QueueBee · No more standing in line.")}</footer>
    <Modal
      open={confirm}
      onClose={() => setConfirm(false)}
      title={t("Cancel your waiting ticket?")}
      description={t("This action cannot be undone.")}
    >
      <p className="muted">{t("Your current ticket will be cancelled and your place released. You can join again with a new ticket if the queue is still open.")}</p>
      <div className="form-actions">
        <Button variant="outline" onClick={() => setConfirm(false)}>{t("Keep ticket")}</Button>
        <Button variant="danger" loading={busy} onClick={cancel}>{t("Cancel ticket")}</Button>
      </div>
    </Modal>
  </div>;
}
