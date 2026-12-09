'use client';

import { ErrorAlert } from '@/components/error-toast';
import Link from 'next/link';
import { usePathname, useRouter } from 'next/navigation';
import {
  Fragment,
  useEffect,
  useRef,
  useState,
} from 'react';
import {
  Activity,
  ArrowRight,
  BarChart3,
  Building2,
  ClipboardList,
  CreditCard,
  LayoutDashboard,
  LogOut,
  UserRound,
  Settings2,
  Users,
  Layers3,
  Star,
} from 'lucide-react';

import Brand from './brand';
import AccountDetails, { AccountAvatar } from './account-details';
import { useWorkspace } from './auth-context';
import { Button, DemoNotice, ErrorNotice, LoadingState } from './ui';

const NAV = [
  {
    href: '/app',
    label: 'Overview',
    icon: LayoutDashboard,
    page: 'overview',
    exact: true
  },
  { href: '/app/queue', label: 'Live queue', icon: Activity, page: 'queue' },
  { href: '/app/branches', label: 'Branches', icon: Building2, page: 'branches' },
  { href: '/app/services', label: 'Services', icon: Layers3, page: 'services' },
  { href: '/app/bonus-reviews', label: 'Bonus & reviews', icon: Star, page: 'services', exact: true },
  { href: '/app/counters', label: 'Counters', icon: ClipboardList, page: 'counters' },
  { href: '/app/staff', label: 'Team members', icon: Users, page: 'team' },
  { href: '/app/reports', label: 'Reports', icon: BarChart3, page: 'reports' },
  { href: '/app/plan', label: 'My plan', icon: CreditCard, page: 'plan' },
  { href: '/app/setup', label: 'Setup guide', icon: Settings2, page: 'setup' },
];

function currentPage(pathname) {
  return NAV.find((item) =>
    item.exact ? pathname === item.href : pathname === item.href || pathname.startsWith(`${item.href}/`)
  )?.page;
}

export default function AppShell({ children }) {
  const {
    user,
    businesses,
    business,
    selectedId,
    selectBusiness,
    role,
    roleName,
    access,
    can,
    accessLoading,
    accessError,
    refreshAccess,
    loading,
    switching,
    signingOut,
    error,
    refresh,
    logout,
  } = useWorkspace();

  const pathname = usePathname();
  const router = useRouter();
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [accountMenuOpen, setAccountMenuOpen] = useState(false);
  const [accountDetailsOpen, setAccountDetailsOpen] = useState(false);
  const [pendingBusinessSettingsOpen, setPendingBusinessSettingsOpen] =
    useState(false);
  const accountMenuRef = useRef(null);

  // Close the mobile sidebar after navigating to a different page.
  useEffect(() => {
    setMobileMenuOpen(false);
    setAccountMenuOpen(false);
  }, [pathname]);

  useEffect(() => {
    if (!pendingBusinessSettingsOpen || pathname !== '/app') {
      return;
    }

    window.dispatchEvent(new Event('queuebee:open-business-settings'));
    setPendingBusinessSettingsOpen(false);
  }, [pendingBusinessSettingsOpen, pathname]);

  // Dismiss the account menu on outside click or Escape.
  useEffect(() => {
    if (!accountMenuOpen) return;

    function handleOutsideClick(event) {
      if (!accountMenuRef.current?.contains(event.target)) {
        setAccountMenuOpen(false);
      }
    }

    function handleEscape(event) {
      if (event.key === 'Escape') setAccountMenuOpen(false);
    }

    document.addEventListener('pointerdown', handleOutsideClick);
    document.addEventListener('keydown', handleEscape);

    return () => {
      document.removeEventListener('pointerdown', handleOutsideClick);
      document.removeEventListener('keydown', handleEscape);
    };
  }, [accountMenuOpen]);

  // Keep private workspace content hidden while the logout request and
  // navigation are in progress. Do not show the no-business onboarding state.
  if (signingOut) {
    return (
      <main className="center-page">
        <Brand />
        <LoadingState label="Signing out…" />
      </main>
    );
  }

  if (loading || switching) {
    return (
      <main className="center-page">
        <Brand />
        <LoadingState
          label={
            switching
              ? 'Switching business…'
              : 'Opening your workspace…'
          }
        />
      </main>
    );
  }

  if (error && !user) {
    return (
      <main className="center-page">
        <Brand />
        <ErrorNotice error={error} onRetry={refresh} />
      </main>
    );
  }

  // A missing session can briefly occur while redirecting to /login.
  // Never mistake it for an authenticated user with no business membership.
  if (!user) {
    return (
      <main className="center-page">
        <Brand />
        <LoadingState label="Redirecting to sign in…" />
      </main>
    );
  }

  const visibleNavigation = NAV.filter((item) =>
    business ? can(item.page, 'view') : ['/app', '/app/setup'].includes(item.href),
  );

  const accountRole = roleName || 'No role';
  const canOpenBusinessSettings = Boolean(
    business &&
    role === 'OWNER' &&
    !accessLoading &&
    can('overview', 'view') &&
    access?.source === 'backend' &&
    String(access.businessId) === String(business.id)
  );
  const activePage = currentPage(pathname);
  const authorizedPage = !business || !activePage || can(activePage, 'view');

  return (
    <div className="app-frame">
      <aside className={`sidebar ${mobileMenuOpen ? 'sidebar-open' : ''}`}>
        <div className="sidebar-top">
          <Brand href="/app" />
        </div>

        <div className="sidebar-scroll">
          <div className="sidebar-section-label nav-label">WORKSPACE</div>

          {/* Preserve multi-business switching without the large workspace card. */}
          {(
            businesses.length > 1 ||
            (!business && businesses.length > 0)
          ) && (
              <div className="sidebar-business-tools">
                <label className="sidebar-business-label" htmlFor="sidebar-business-select">
                  Switch business
                </label>
                <select
                  id="sidebar-business-select"
                  className="sidebar-business-select"
                  value={selectedId || ''}
                  onChange={(event) => selectBusiness(event.target.value)}
                >
                  {!selectedId && (
                    <option value="" disabled>
                      Select a business
                    </option>
                  )}
                  {businesses.map((item) => (
                    <option key={item.id} value={item.id}>
                      {item.name}
                    </option>
                  ))}
                </select>
              </div>
            )}

          {/* Keep the login code accessible to owners without restoring the card. */}
          {business && role === 'OWNER' && business.business_code && (
            <div className="sidebar-business-code">
              Business code: <strong>{business.business_code}</strong>
            </div>
          )}

          <nav aria-label="Main navigation">
            {visibleNavigation.map((item) => {
              const Icon = item.icon;
              const active = item.exact
                ? pathname === item.href
                : pathname === item.href || pathname.startsWith(`${item.href}/`);

              return (
                <Link
                  key={item.href}
                  href={item.href}
                  aria-current={active ? 'page' : undefined}
                  className={`nav-link ${active ? 'nav-active' : ''}`}
                >
                  <Icon size={18} />
                  <span>{item.label}</span>
                  {active && <span className="nav-dot" />}
                </Link>
              );
            })}
          </nav>
        </div>

      </aside>

      {mobileMenuOpen && (
        <button
          type="button"
          aria-label="Close navigation menu"
          className="sidebar-scrim"
          onClick={() => setMobileMenuOpen(false)}
        />
      )}

      <div className="app-body">
        <header className="topbar">
          <div className="topbar-left">
            {/* Mobile sidebar stays accessible without the old hamburger icon. */}
            <button
              type="button"
              className="topbar-mobile-menu"
              onClick={() => setMobileMenuOpen(true)}
              aria-label="Open navigation menu"
            >
              Menu
            </button>
          </div>

          <div className="topbar-right topbar-account-actions">
            {can('queue', 'view') && (
              <Link
                href="/app/queue"
                className="topbar-icon-button topbar-live-queue"
                title="Open live queue"
                aria-label="Open live queue"
              >
                <Activity size={19} aria-hidden="true" />
              </Link>
            )}

            <div className="account-menu-wrap" ref={accountMenuRef}>
              <button
                type="button"
                className="topbar-profile-button"
                aria-label="Open account menu"
                aria-expanded={accountMenuOpen}
                aria-haspopup="true"
                aria-controls="queuebee-account-menu"
                onClick={() => setAccountMenuOpen((isOpen) => !isOpen)}
              >
                <AccountAvatar user={user} size={40} />
              </button>

              {accountMenuOpen && (
                <div
                  id="queuebee-account-menu"
                  className="account-dropdown"
                  aria-label="Account options"
                >
                  <div className="account-dropdown-identity">
                    <AccountAvatar user={user} size={43} />
                    <div className="account-dropdown-person">
                      <strong title={user?.email || ''}>
                        {user?.email || 'Signed in'}
                      </strong>
                      <small>{accountRole}</small>
                    </div>
                  </div>

                  <div className="account-dropdown-divider" />

                  <button
                    type="button"
                    className="account-dropdown-item"
                    onClick={() => {
                      setAccountMenuOpen(false);
                      setAccountDetailsOpen(true);
                    }}
                  >
                    <UserRound size={17} aria-hidden="true" />
                    Account details
                  </button>

                  {canOpenBusinessSettings && (
                    <>
                      <div className="account-dropdown-divider" />

                      <button
                        type="button"
                        className="account-dropdown-item"
                        onClick={() => {
                          setAccountMenuOpen(false);

                          if (pathname === '/app') {
                            window.dispatchEvent(
                              new Event('queuebee:open-business-settings'),
                            );
                            return;
                          }

                          setPendingBusinessSettingsOpen(true);
                          router.push('/app');
                        }}
                      >
                        <Settings2 size={17} aria-hidden="true" />
                        Business settings
                      </button>
                    </>
                  )}

                  <div className="account-dropdown-divider" />

                  <button
                    type="button"
                    className="account-dropdown-item account-dropdown-signout"
                    onClick={() => {
                      setAccountMenuOpen(false);
                      logout();
                    }}
                  >
                    <LogOut size={17} aria-hidden="true" />
                    Sign out
                  </button>
                </div>
              )}
            </div>
          </div>
        </header>

        <AccountDetails
          open={accountDetailsOpen}
          onClose={() => setAccountDetailsOpen(false)}
          user={user}
          onSaved={refresh}
        />

        <DemoNotice />

        <main className="app-content">
          {error && user && <ErrorNotice error={error} onRetry={refresh} />}

          {
            business && accessLoading
              ? (
                <LoadingState label="Checking workspace permissions…" />
              )
              : business && accessError
                ? (
                  <ErrorNotice error={accessError} onRetry={refreshAccess} />
                )
                : business && !authorizedPage
                  ? (
                    <ErrorAlert as="section" className="panel" message="You do not have View permission for this page." style={{ padding: 24 }}>
                      <h1>Access restricted</h1>
                      <p>You do not have View permission for this page. Contact your business owner.</p>
                      <Link href="/app" className="btn btn-outline">Go to overview</Link>
                    </ErrorAlert>
                  )
                  : !business && pathname !== '/app/setup'
                    ? (
                      <section className="onboarding-empty">
                        <div className="onboarding-icon">
                          <Users size={32} />
                        </div>
                        <h1>No business workspace is linked to this login.</h1>
                        <p>
                          Ask your business owner to create or reactivate your staff account.
                          If you just registered a new business, check that its setup
                          completed successfully.
                        </p>

                        <div className="onboarding-paths">
                          <div className="onboarding-path">
                            <span className="eyebrow">BUSINESS OWNER</span>
                            <h2>Create another business</h2>
                            <p>
                              Choose a plan and create a business workspace with its own
                              unique login code.
                            </p>
                            <Link href="/app/setup" className="btn btn-primary">
                              Create business <ArrowRight size={16} />
                            </Link>
                          </div>

                          <div className="onboarding-path">
                            <span className="eyebrow">TEAM ACCESS</span>
                            <h2>Check your membership</h2>
                            <p>
                              Staff and manager accounts are created by the owner from
                              Team members. Ask your owner to confirm your access, or sign
                              out and use the correct business code.
                            </p>
                            <Button onClick={refresh} variant="outline">
                              Refresh access
                            </Button>
                          </div>
                        </div>
                      </section>
                    )
                    : (
                      <Fragment key={selectedId ?? 'no-business'}>
                        {children}
                      </Fragment>
                    )
          }
        </main>

        <footer className="app-footer">
          QueueBee <span>·</span> No more standing in line.
          <span className="footer-right">Built for the everyday rush.</span>
        </footer>
      </div>
    </div>
  );
}
