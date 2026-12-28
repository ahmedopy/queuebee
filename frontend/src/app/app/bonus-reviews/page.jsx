import BonusReviewsWorkspace from '@/components/bonus-reviews-workspace';

export const metadata = {
  title: 'Bonus & reviews',
  robots: { index: false, follow: false },
  description: 'Manage first-time customer bonuses and verified reviews.',
};

export default function BonusReviewsPage() {
  return <BonusReviewsWorkspace />;
}
