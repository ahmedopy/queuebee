export const metadata = { title: 'Workspace', robots: { index: false, follow: false } };

import { WorkspaceProvider } from '@/components/auth-context';
import AppShell from '@/components/app-shell';

export default function WorkspaceLayout({ children }) {
  return <WorkspaceProvider>
    <AppShell>{children}</AppShell>
  </WorkspaceProvider>;
}
