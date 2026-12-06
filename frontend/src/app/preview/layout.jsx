import { notFound } from 'next/navigation';

export const metadata = {
  title: 'QueueBee design previews',
  robots: { index: false, follow: false },
};

// Keep public sample workflows out of production by default. The optional
// server-only flag is intended for a controlled staging demonstration.
export const dynamic = 'force-dynamic';

export default function PreviewLayout({ children }) {
  if (
    process.env.NODE_ENV === 'production' &&
    process.env.QUEUEBEE_ENABLE_PUBLIC_PREVIEWS !== 'true'
  ) {
    notFound();
  }

  return children;
}
