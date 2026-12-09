import { redirect } from 'next/navigation';

// Legacy URL: the canonical workspace enforces the same service permissions.
export default function LegacyBonusPage() {
  redirect('/app/bonus-reviews');
}
