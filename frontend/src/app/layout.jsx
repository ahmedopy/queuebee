import { DM_Sans, Manrope } from 'next/font/google';
import './globals.css';
import ErrorToastHost from '@/components/error-toast';

// Fonts are self-hosted by Next.js rather than fetched by the user's browser.
const dmSans = DM_Sans({ subsets: ['latin'], display: 'swap', variable: '--font-dm-sans' });

const manrope = Manrope({ subsets: ['latin'], display: 'swap', variable: '--font-manrope' });

export const metadata = {
  title: { default: 'QueueBee — No more standing in line', template: '%s | QueueBee' },
  description: 'Simple, real-time queue management for businesses and their customers.'
};

export default function RootLayout({ children }) {
  return <html lang="en">
    <body className={`${dmSans.variable} ${manrope.variable}`}>
      {children}
      <ErrorToastHost />
    </body>
  </html>;
}
