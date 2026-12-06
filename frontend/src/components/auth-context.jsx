
'use client';

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from 'react';

import { useRouter } from 'next/navigation';

import { api, apiAll } from '@/lib/api';

import {
  hasBranchAccess,
  normalizeEffectiveAccess,
  permissionAllowed,
} from '@/lib/permissions.mjs';


const WorkspaceContext = createContext(null);

const EMPTY_WORKSPACE = {
  user: null,
  businesses: [],
  selectedId: null,
  access: null,
  accessError: null,
};


async function readWorkspace() {
  const profile = await api('/auth/me/');

  const user = profile?.user || profile;

  if (user?.must_change_password) {
    return {
      ...EMPTY_WORKSPACE,
      mustChangePassword: true,
    };
  }

  const listedBusinesses = await apiAll('/businesses/');

  const memberships = user?.memberships ||
    profile?.memberships || [];

  const activeMemberships = memberships.filter(
    member => member.is_active !== false
  );

  const businesses = listedBusinesses.filter(
    business => activeMemberships.some(
      member =>
        String(
          member.business?.id ??
          member.business_id ??
          member.business
        ) === String(business.id)
    )
  );

  // The server session, not localStorage, determines
  // which business is currently active.
  const confirmedId =
    profile?.business_id ??
    user?.business_id ??
    null;

  const selected = businesses.find(
    business =>
      String(business.id) === String(confirmedId)
  );

  const selectedId = selected?.id ?? null;

  let access = null;
  let accessError = null;

  if (selectedId !== null) {
    try {
      const payload = await api(
        '/permissions/effective/',
        {
          params: { business: selectedId },
        }
      );

      if (!payload?.role_code || !payload?.permissions) {
        throw new Error(
          'Invalid effective permission response.'
        );
      }

      access = {
        businessId: selectedId,
        ...normalizeEffectiveAccess(payload),
      };

    } catch (err) {
      // Never substitute cached or default permissions.
      accessError = err;
    }
  }

  return {
    user: {
      ...user,
      memberships: activeMemberships,
    },
    businesses,
    selectedId,
    access,
    accessError,
  };
}


export function WorkspaceProvider({ children }) {
  const router = useRouter();

  const [workspace, setWorkspace] = useState(
    EMPTY_WORKSPACE
  );

  const [loading, setLoading] = useState(true);
  const [signingOut, setSigningOut] = useState(false);
  const [switching, setSwitching] = useState(false);
  const [error, setError] = useState(null);

  // Reject stale responses after business switching,
  // logout, or a newer permission refresh.
  const generation = useRef(0);

  // Prevent simultaneous session mutations.
  const sessionBusy = useRef(false);

  const mounted = useRef(false);

  const applyWorkspace = useCallback((next) => {
    if (next.mustChangePassword) {
      setWorkspace(EMPTY_WORKSPACE);
      router.replace('/change-password');
      return;
    }

    setWorkspace(next);
  }, [router]);

  const load = useCallback(async () => {
    if (sessionBusy.current) return false;

    const requestId = ++generation.current;

    try {
      const next = await readWorkspace();

      if (
        !mounted.current ||
        requestId !== generation.current
      ) {
        return false;
      }

      applyWorkspace(next);
      setError(null);

      return true;

    } catch (err) {
      if (
        !mounted.current ||
        requestId !== generation.current
      ) {
        return false;
      }

      if (err.status === 401 || err.status === 403) {
        setWorkspace(EMPTY_WORKSPACE);

        router.replace(
          '/login?next=' +
          encodeURIComponent(
            window.location.pathname +
            window.location.search
          )
        );

      } else {
        // Fail closed on failed workspace refresh.
        setWorkspace(previous => ({
          ...previous,
          access: null,
          accessError: err,
        }));

        setError(err);
      }

      return false;

    } finally {
      if (
        mounted.current &&
        requestId === generation.current
      ) {
        setLoading(false);
      }
    }
  }, [applyWorkspace, router]);

  useEffect(() => {
    mounted.current = true;

    load();

    return () => {
      mounted.current = false;
      generation.current++;
    };
  }, [load]);

  const selectBusiness = useCallback(async (id) => {
    const businessId = Number(id);

    if (
      !Number.isSafeInteger(businessId) ||
      businessId <= 0 ||
      sessionBusy.current
    ) {
      return false;
    }

    sessionBusy.current = true;

    const requestId = ++generation.current;

    setSwitching(true);
    setError(null);

    // Hide old workspace data during the switch.
    setWorkspace(previous => ({
      ...previous,
      access: null,
      accessError: null,
    }));

    try {
      const response = await api(
        '/auth/switch-business/',
        {
          method: 'POST',
          data: { business_id: businessId },
        }
      );

      if (
        String(response?.business_id) !==
        String(businessId)
      ) {
        throw new Error(
          'Backend did not confirm the selected business.'
        );
      }

      const next = await readWorkspace();

      if (
        String(next.selectedId) !== String(businessId) ||
        next.accessError ||
        !next.access
      ) {
        throw next.accessError || new Error(
          'Unable to verify the new workspace.'
        );
      }

      if (
        mounted.current &&
        requestId === generation.current
      ) {
        applyWorkspace(next);
      }

      return true;

    } catch (err) {
      if (
        !mounted.current ||
        requestId !== generation.current
      ) {
        return false;
      }

      setError(err);

      // A failed network response does not prove that
      // the server failed to switch. Re-read the session.
      try {
        const actual = await readWorkspace();

        if (
          mounted.current &&
          requestId === generation.current
        ) {
          applyWorkspace(actual);
        }

      } catch (refreshError) {
        if (
          mounted.current &&
          requestId === generation.current
        ) {
          setWorkspace(previous => ({
            ...previous,
            selectedId: null,
            access: null,
            accessError: refreshError,
          }));
        }
      }

      return false;

    } finally {
      sessionBusy.current = false;

      if (mounted.current) {
        setSwitching(false);
      }
    }
  }, [applyWorkspace]);

  // Refresh roles, branch scope and active membership
  // while the workspace remains open.
  useEffect(() => {
    const timer = setInterval(() => {
      if (
        document.visibilityState === 'visible' &&
        !sessionBusy.current
      ) {
        load();
      }
    }, 30000);

    return () => clearInterval(timer);
  }, [load]);

  const {
    user,
    businesses,
    selectedId,
    access,
    accessError,
  } = workspace;

  const business = businesses.find(
    item => String(item.id) === String(selectedId)
  ) || null;

  const membership = (
    user?.memberships || []
  ).find(
    member =>
      String(
        member.business?.id ??
        member.business_id ??
        member.business
      ) === String(selectedId)
  ) || null;

  const currentAccess = (
    !switching &&
    access &&
    business &&
    String(access.businessId) === String(business.id)
  ) ? access : null;

  const role = currentAccess?.roleCode || null;

  const roleName =
    currentAccess?.roleName || role;

  // Legacy single-branch consumers receive a value only
  // if there is exactly one effective authorized branch.
  const branchScope =
    currentAccess?.branchIds?.length === 1
      ? currentAccess.branchIds[0]
      : null;

  const can = useCallback(
    (page, action = 'view') => (
      Boolean(currentAccess) &&
      permissionAllowed(
        currentAccess.permissions,
        page,
        action
      )
    ),
    [currentAccess]
  );

  const canAccessBranch = useCallback(
    branchId => hasBranchAccess({
      access: currentAccess,
      branchId,
    }),
    [currentAccess]
  );

  const branchAccessKey = JSON.stringify({
    businessId: selectedId,
    branch_ids: currentAccess?.branchIds ?? [],
    all_branches:
      currentAccess?.allBranches === true,
  });

  const logout = useCallback(async () => {
    if (sessionBusy.current) return;

    sessionBusy.current = true;

    generation.current++;

    setSigningOut(true);
    setError(null);

    try {
      await api(
        '/auth/logout/',
        { method: 'POST' }
      );

      setWorkspace(EMPTY_WORKSPACE);

      router.replace('/login');
      router.refresh();

    } catch (err) {
      setError(err);
      setSigningOut(false);

    } finally {
      sessionBusy.current = false;
    }
  }, [router]);

  const value = useMemo(() => ({
    user,
    businesses,
    business,
    selectedId,
    membership,
    role,
    roleName,
    branchScope,
    branchAccessKey,

    access: currentAccess,

    accessLoading:
      switching ||
      (
        Boolean(business) &&
        !currentAccess &&
        !accessError
      ),

    accessError,
    can,
    canAccessBranch,

    refreshAccess: load,
    refresh: load,

    loading,
    switching,
    signingOut,
    error,
    selectBusiness,
    logout,

  }), [
    user,
    businesses,
    business,
    selectedId,
    membership,
    role,
    roleName,
    branchScope,
    branchAccessKey,
    currentAccess,
    accessError,
    can,
    canAccessBranch,
    load,
    loading,
    switching,
    signingOut,
    error,
    selectBusiness,
    logout,
  ]);

  return (
    <WorkspaceContext.Provider value={value}>
      {children}
    </WorkspaceContext.Provider>
  );
}


export function useWorkspace() {
  const context = useContext(WorkspaceContext);

  if (!context) {
    throw new Error(
      'useWorkspace must be used under WorkspaceProvider'
    );
  }

  return context;
}
