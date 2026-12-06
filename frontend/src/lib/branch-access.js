
import { apiAll } from './api';

export async function getAuthorizedBranches({
  businessId,
  access,
}) {
  if (
    !businessId ||
    !access ||
    access.source !== 'backend' ||
    String(access.businessId) !== String(businessId)
  ) {
    return [];
  }

  if (
    !access.allBranches &&
    !access.branchIds?.length
  ) {
    return [];
  }

  const branches = await apiAll(
    '/branches/',
    { business: businessId }
  );

  if (access.allBranches === true) {
    return branches;
  }

  const allowed = new Set(
    access.branchIds.map(String)
  );

  return branches.filter(
    (branch) => allowed.has(String(branch.id))
  );
}
