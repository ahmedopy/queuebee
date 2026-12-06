'use client';

import { toastError } from '@/components/error-toast';
import { useEffect, useState } from 'react';
import { Copy, Download, ExternalLink, QrCode } from 'lucide-react';
import Link from 'next/link';
import Image from 'next/image';
import { Button, CopyButton } from './ui';

export default function QRCard({ path, name = 'Customer queue' }) {
  const [url, setUrl] = useState('');
  const [dataUrl, setDataUrl] = useState('');
  useEffect(() => {
    if (typeof window !== 'undefined') setUrl(new URL(path, window.location.origin).href);
  }, [path]);
  useEffect(() => {
    let active = true;
    if (!url) return;
    import('qrcode').then(QR => QR.toDataURL(url, { width: 360, margin: 2, color: { dark: '#173c3f', light: '#ffffff' } })).then(d => {
      if (active) setDataUrl(d);
    }).catch(() => {
      if (active) toastError('Could not generate the QR code. Please try again.');
    });
    return () => {
      active = false;
    };
  }, [url]);
  const download = () => {
    if (!dataUrl) return;
    const a = document.createElement('a');
    a.download = `queuebee-${name.toLowerCase().replace(/[^a-z0-9]+/g, '-')}-qr.png`;
    a.href = dataUrl;
    a.click();
  };
  return <div className="qr-card">
    <div className="qr-visual">
      {dataUrl
        ? <Image
          unoptimized
          src={dataUrl}
          alt={`QR code for ${name}`}
          width={200}
          height={200}
        />
        : <QrCode size={84} />}
    </div>
    <div className="qr-copy">
      <span className="eyebrow">CUSTOMER CHECK-IN</span>
      <h3>Scan. Join. You're in.</h3>
      <p>Print this code at the reception or share the link. Customers don't need an account.</p>
      <div className="qr-url">
        {url || path}
      </div>
      <div className="button-row">
        <Button
          variant="primary"
          icon={Download}
          onClick={download}
          disabled={!dataUrl}
        >Download PNG</Button>
        <CopyButton value={url} />
        <Link className="btn btn-outline btn-sm" href={path} target="_blank">
          <ExternalLink size={15} /> Open</Link>
      </div>
    </div>
  </div>;
}
