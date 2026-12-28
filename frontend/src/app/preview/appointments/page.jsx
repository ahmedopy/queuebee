import { redirect } from 'next/navigation';

export default function LegacyPreviewRoute() {
  redirect('/app/branches');
}
