'use client';

import { useErrorToast } from './error-toast';
import Brand from '@/components/brand';
import { WifiOff } from 'lucide-react';
import { timeDisplay } from '@/lib/format.mjs';
import styles from './tv-display.module.css';

export default function TVDisplay({ data, error, loading, branchSlug, soundControl, preview = false, children }) {
  useErrorToast(error ? 'Connection interrupted. Queue information may be stale.' : '');
  const now = data?.now_serving || [];
  const upNext = data?.up_next || [];

  return (
    <div className={`display-screen ${styles.screen}`}>
      <header className="display-header">
        <Brand href={preview ? '/preview/customer' : '/login'} />
        <div className="display-name">QUEUE STATUS{preview ? ' · SAMPLE' : ''}<strong>{data?.branch?.name || data?.branch || branchSlug?.replaceAll('-', ' ')}</strong></div>
      </header>
      {children}
      <div className="display-main-title">
        <h1>Now serving</h1>
        <div className={`display-live ${error ? styles.stale : ''}`}>
          <i /> {preview ? 'DESIGN PREVIEW' : error ? 'OFFLINE · LAST KNOWN' : loading ? 'CONNECTING…' : 'LIVE UPDATES · 5s'}
        </div>
      </div>
      {error && <div className="display-error" role="status"><WifiOff size={15} style={{ verticalAlign: 'middle', marginRight: 7 }} />Connection interrupted. {data ? 'Showing the latest available queue information.' : 'Queue information is unavailable.'}</div>}
      {loading ? (
        <div className="loading-state" style={{ color: '#b1d2cb' }}>Loading live display…</div>
      ) : error && !data ? (
        <div className="display-serving-card"><span>QUEUE STATUS</span><small>Waiting for a connection.</small></div>
      ) : !now.length ? (
        <div className="display-serving-card">
          <span>NOW SERVING</span>
          <strong style={{ fontSize: 35, color: '#c4d8d1' }}>Waiting for the first call</strong>
          <small>Your next ticket will appear here automatically.</small>
        </div>
      ) : (
        <div className="display-grid">
          {now.map((ticket, index) => (
            <div className={`display-serving-card ${ticket.state === 'CALLED' ? 'called' : ''}`} key={`${ticket.token}-${ticket.counter}-${index}`}>
              <span>{ticket.state === 'SERVING' ? 'IN SERVICE' : 'NOW CALLED'}</span>
              <strong>{ticket.token}</strong>
              <small>{ticket.counter}</small>
            </div>
          ))}
        </div>
      )}
      <div className="display-queue-lists">
        <h2>Coming up next</h2>
        {loading || (error && !data) ? (
          <p>Upcoming tickets unavailable.</p>
        ) : !upNext.length ? (
          <p style={{ color: '#b5d1cc' }}>No upcoming tickets right now.</p>
        ) : (
          <div className="display-next-grid">
            {upNext.map((service, index) => (
              <div className="display-next-card" key={`${service.service}-${index}`}>
                <strong>{service.service}</strong>
                <div className="display-next-tokens">
                  {service.tokens?.length ? service.tokens.slice(0, 5).map((token, tokenIndex) => <span key={`${token}-${tokenIndex}`}>{token}</span>) : <small style={{ color: '#b5d1cc' }}>No one waiting</small>}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
      <footer className="display-footer">
        <span>QueueBee · Please keep your ticket ready.</span>
        <div className={styles.footerControls}>
          <span>Last updated {data?.updated_at ? timeDisplay(data.updated_at) : '—'}</span>
          {soundControl || <span className={styles.soundNote}>Call sound unavailable · unique call-event IDs required.</span>}
        </div>
      </footer>
    </div>
  );
}
