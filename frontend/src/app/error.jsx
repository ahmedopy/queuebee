'use client';

import { useEffect } from 'react';
import { useErrorToast } from '@/components/error-toast';
import { Button } from '@/components/ui';

export default function Error({ error, reset }) {
  useErrorToast(error ? 'This page could not load. Please try again.' : '');
  useEffect(() => {
    console.error(error);
  }, [error]);
  return <main className="center-page">
    <div className="error-page">
      <h1>That didn't go as planned.</h1>
      <p>This page couldn't load. Your queue information is still managed by the backend.</p>
      <Button onClick={reset}>Try again</Button>
    </div>
  </main>;
}
