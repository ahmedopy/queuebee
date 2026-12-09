import BonusReviewsWorkspace from '@/components/bonus-reviews-workspace';

export const metadata = {
  title: 'Bonus & reviews',
  robots: { index: false, follow: false },
  description: 'Manage first-time bonus and review previews.',
};

export default function BonusReviewsPage() {
  return <BonusReviewsWorkspace />;
}
