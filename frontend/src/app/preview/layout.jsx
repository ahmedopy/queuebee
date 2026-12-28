import { redirect } from 'next/navigation';

export const metadata = { title: 'Choose a live branch', robots: {index:false,follow:false} };

export default function PreviewLayout() {
  redirect('/app/branches');
}
