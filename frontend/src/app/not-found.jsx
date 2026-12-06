import Link from 'next/link';
import Brand from '@/components/brand';

export default function NotFound() {
  return <main className="center-page">
    <Brand />
    <div className="error-page">
      <span className="eyebrow">404 · PAGE NOT FOUND</span>
      <h1>This queue ends here.</h1>
      <p>We couldn't find the page you're looking for.</p>
      <Link className="btn btn-primary" href="/app">Return to workspace</Link>
    </div>
  </main>;
}
