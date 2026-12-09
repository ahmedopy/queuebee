'use client';

import { useWorkspace } from '@/components/auth-context';
import { BonusPreview } from '@/components/service-previews';
import BonusReviewsLive from './bonus-reviews-live';
import { DEMO_MODE } from '@/lib/api';
import NextStep from '@/components/next-step';
import { PageHeading, Panel } from '@/components/ui';

export default function BonusReviewsWorkspace() {
  const { business, role, access, can } = useWorkspace();
  const globalAccess = role === 'OWNER' || access?.allBranches === true;
  const canEdit = can('services', 'edit') && globalAccess;

  if (!business || !can('services', 'view')) {
    return (
      <NextStep
        title="Access restricted"
        description="You do not have permission to view this workspace."
      />
    );
  }

  return (
    <>
      <PageHeading title="Bonus & reviews" />
      <Panel>
        {DEMO_MODE ? <BonusPreview canEdit={canEdit}/> : <BonusReviewsLive key={business.id} businessId={business.id} canEdit={role==='OWNER'&&canEdit}/>} 
      </Panel>
    </>
  );
}
