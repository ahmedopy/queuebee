'use client';

import { useParams } from 'next/navigation';
import TVDisplay from '@/components/tv-display';
import { api } from '@/lib/api';
import { useLive } from '@/hooks/use-live';

export default function Display() {
  const { businessSlug, branchSlug } = useParams();
  const { data, error, loading } = useLive(
    () => api(`/public/${businessSlug}/${branchSlug}/display/`),
    [businessSlug, branchSlug],5000);

  return <TVDisplay data={data} error={error} loading={loading} branchSlug={branchSlug} />;
}
