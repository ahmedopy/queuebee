import BranchManagement from '@/components/branch-management';

export const metadata = {
  title: 'Branch workspace',
  description: 'Manage services, counters and queue activity for a branch.',
};

export default async function BranchWorkspacePage({ params, searchParams }) {
  const { branchId } = await params;

  const { section } = await searchParams;

  return <BranchManagement branchId={branchId} section={typeof section === 'string' ? section : 'overview'} />;
}
