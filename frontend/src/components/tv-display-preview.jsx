'use client';

import { toastError } from '@/components/error-toast';
import { useEffect, useRef, useState } from 'react';
import { Button } from '@/components/ui';
import { observeCallEvents } from '@/lib/display-events.mjs';
import TVDisplay from './tv-display';
import styles from './tv-display.module.css';

const sample = {
  branch: 'Dhanmondi',
  now_serving: [
    { token: 'A-034', counter: 'Counter 1', state: 'CALLED' },
    { token: 'B-021', counter: 'Counter 2', state: 'SERVING' },
  ],
  up_next: [
    { service: 'Haircut', tokens: ['A-035', 'A-036', 'A-037'] },
    { service: 'Hair wash', tokens: ['B-022', 'B-023'] },
  ],
  updated_at: '2026-12-02T04:24:00Z',
};

// A short notification tone, not a voice announcement. Audio starts only
// after an explicit browser gesture, in this isolated sample environment.
function playTone(context) {
  if (!context || context.state !== 'running') return false;
  const oscillator = context.createOscillator();
  const gain = context.createGain();
  const start = context.currentTime;
  oscillator.type = 'sine';
  oscillator.frequency.setValueAtTime(660, start);
  gain.gain.setValueAtTime(0.0001, start);
  gain.gain.exponentialRampToValueAtTime(0.075, start + 0.025);
  gain.gain.exponentialRampToValueAtTime(0.0001, start + 0.22);
  oscillator.connect(gain);
  gain.connect(context.destination);
  oscillator.onended = () => { oscillator.disconnect(); gain.disconnect(); };
  oscillator.start(start);
  oscillator.stop(start + 0.23);
  return true;
}

export default function TVDisplayPreview() {
  const [enabled, setEnabled] = useState(false);
  const [offline, setOffline] = useState(false);
  const [data, setData] = useState(sample);
  const [message, setMessage] = useState('Enable sound to try a sample call or recall.');
  const [playCount, setPlayCount] = useState(0);
  const audio = useRef(null);
  const sequence = useRef(1);
  const eventId = useRef('sample-call-1');
  const seen = useRef(new Set([eventId.current]));
  const enabling = useRef(false);

  useEffect(() => () => {
    if (audio.current && audio.current.state !== 'closed') audio.current.close().catch(() => {});
  }, []);

  async function toggleSound() {
    if (enabling.current) return;
    if (enabled) {
      setEnabled(false);
      setMessage('Sample call sound disabled.');
      return;
    }
    enabling.current = true;
    try {
      const Audio = window.AudioContext || window.webkitAudioContext;
      if (!Audio) throw new Error('Audio is unavailable in this browser.');
      if (!audio.current || audio.current.state === 'closed') audio.current = new Audio();
      await audio.current.resume();
      if (audio.current.state !== 'running') throw new Error('Audio permission was not granted.');
      setEnabled(true);
      setMessage('Sound enabled. Previously seen events will not replay.');
    } catch (error) {
      setMessage(error.message || 'Could not enable sample audio.');
      toastError(error.message || 'Could not enable sample audio.');
    } finally {
      enabling.current = false;
    }
  }

  function observe(id) {
    const result = observeCallEvents(seen.current, [{ id }], { seed: offline || !enabled });
    seen.current = result.seen;
    if (result.fresh.length && playTone(audio.current)) {
      setPlayCount((old) => old + 1);
      setMessage('New sample call event played once.');
    } else {
      setMessage('No sound — repeated event, offline or sound disabled.');
    }
  }

  function newEvent(recall = false) {
    if (offline) return;
    sequence.current += 1;
    eventId.current = `sample-call-${sequence.current}`;
    if (!recall) {
      setData((old) => ({ ...old, now_serving: old.now_serving.map((ticket, index) => index === 0 ? { ...ticket, token: `A-${String(33 + sequence.current).padStart(3, '0')}` } : ticket) }));
    }
    observe(eventId.current);
  }

  return (
    <TVDisplay data={data} error={offline} branchSlug="dhanmondi" preview soundControl={
      <Button size="sm" variant="outline" onClick={toggleSound}>{enabled ? 'Disable call sound' : 'Enable call sound'}</Button>
    }>
      <div className={styles.demoControls}>
        <strong>Design preview</strong>
        <Button size="sm" variant="outline" disabled={offline} onClick={() => newEvent()}>New sample call</Button>
        <Button size="sm" variant="outline" disabled={offline} onClick={() => newEvent(true)}>Recall sample ticket</Button>
        <Button size="sm" variant="outline" onClick={() => observe(eventId.current)}>Repeat poll</Button>
        <Button size="sm" variant="outline" onClick={() => setOffline((old) => !old)}>{offline ? 'Reconnect sample' : 'Go offline'}</Button>
        <span role="status">{message} · Played: {playCount}</span>
      </div>
    </TVDisplay>
  );
}
