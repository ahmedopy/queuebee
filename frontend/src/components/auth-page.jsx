'use client';

import { ArrowRight, CheckCircle2, LockKeyhole, ShieldCheck, Zap } from 'lucide-react';
import Brand from './brand';
import { DemoNotice } from './ui';

export default function AuthPage({ children, title, description, compact = false }) {
  return <div className={`auth-shell ${compact ? 'auth-shell-compact' : ''}`}>
    <div className="auth-story">
      <div className="auth-story-inner">
        <Brand href="/login" />
        <div className="auth-story-main">
          <span className="eyebrow eyebrow-dark">THE SMARTER WAY TO SERVE</span>
          <h1>Less waiting.<br />
            <em>More welcoming.</em>
          </h1>
          <p>Turn crowded waiting rooms into calm, organized customer experiences. One queue at a time.</p>
          <div className="auth-preview">
            <div className="auth-preview-head">
              <span className="live-indicator">
                <i /> LIVE QUEUE</span>
              <span>Brightside Health</span>
            </div>
            <div className="auth-preview-token">
              <span>NOW SERVING</span>
              <strong>A-024</strong>
              <small>Counter 02</small>
            </div>
            <div className="auth-preview-footer">
              <span>
                <CheckCircle2 size={16} /> No more paper tickets</span>
              <span>
                <Zap size={16} /> Real-time updates</span>
            </div>
          </div>
        </div>
        <div className="auth-story-footer">
          <ShieldCheck size={18} /> Secure by design. Simple by nature.</div>
      </div>
    </div>
    <main className="auth-main">
      <div className="auth-mobile-brand">
        <Brand href="/login" />
      </div>
      <div className="auth-form-card">
        <div className="auth-head">
          <h2>{title}</h2>
          {description && <p>{description}</p>}
        </div>
        {children}
        <DemoNotice />
      </div>
      <p className="auth-bottom">© QueueBee · No more standing in line.</p>
    </main>
  </div>;
}
