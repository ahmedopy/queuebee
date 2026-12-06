import BranchManagement from '@/components/branch-management';

export const metadata = {
  title: 'Branches',
  description: 'Manage your authorized QueueBee business locations.',
};

export default function BranchesPage() {
  return <BranchManagement />;
}
