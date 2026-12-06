'use client';

import Link from 'next/link';

export function BeeMark({ size = 36 }) {
  return <span className="bee-mark" style={{ width: size, height: size }} aria-hidden="true">
    <svg
      viewBox="0 0 48 48"
      width="100%"
      height="100%"
      fill="none"
    >
      <rect
        x="3"
        y="3"
        width="42"
        height="42"
        rx="14"
        fill="#FFCA58"
      />
      <path
        d="M24 13 34 19v11l-10 6-10-6V19l10-6Z"
        stroke="#183D40"
        strokeWidth="2.4"
        strokeLinejoin="round"
      />
      <path d="m14 20 10 5 10-5M24 25v10" stroke="#183D40" strokeWidth="2" />
      <path
        d="m18.5 15 5.5 3 5.5-3"
        stroke="#183D40"
        strokeWidth="2"
        strokeLinecap="round"
      />
    </svg>
  </span>;
}

export default function Brand({ compact = false, href = '/' }) {
  return <Link href={href} className="brand" aria-label="QueueBee home">
    <BeeMark size={38} />
    {!compact && <span>Queue<span className="brand-accent">Bee</span>
      <small>SMART QUEUE MANAGER</small>
    </span>}
  </Link>;
}
