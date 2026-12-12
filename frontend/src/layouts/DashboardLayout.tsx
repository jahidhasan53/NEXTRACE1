import { useState } from 'react';
import { NavLink, Outlet } from 'react-router-dom';
import {
  Activity,
  Camera,
  ExternalLink,
  FileSearch,
  LayoutDashboard,
  LogOut,
  Menu,
  ShieldAlert,
  UserCog,
  Users,
  X,
} from 'lucide-react';

import { NextraceLogo } from '@/components/common/NextraceLogo';
import { useAuth } from '@/contexts/AuthContext';
import { APP_ROUTES } from '@/routes';

export function DashboardLayout() {
  const { user, isAdmin, logout } = useAuth();
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  const navItems = [
    { to: APP_ROUTES.DASHBOARD, label: 'Overview', icon: LayoutDashboard, adminOnly: false },
    { to: APP_ROUTES.SESSIONS, label: 'Testing Sessions', icon: Activity, adminOnly: false },
    { to: APP_ROUTES.PERMISSIONS, label: 'Camera & GPS Tests', icon: Camera, adminOnly: false },
    { to: APP_ROUTES.AUDIT, label: 'Audit Trail', icon: FileSearch, adminOnly: false },
    { to: APP_ROUTES.SECURITY, label: 'Security Events', icon: ShieldAlert, adminOnly: true },
    { to: APP_ROUTES.USERS, label: 'User Management', icon: Users, adminOnly: true },
    { to: APP_ROUTES.PROFILE, label: 'Profile & Security', icon: UserCog, adminOnly: false },
  ].filter((item) => !item.adminOnly || isAdmin);

  const renderNavLinks = (onSelect?: () => void) => (
    <nav className="space-y-1">
      {navItems.map((item) => {
        const Icon = item.icon;
        return (
          <NavLink
            key={item.to}
            to={item.to}
            end={item.to === APP_ROUTES.DASHBOARD}
            onClick={onSelect}
            className={({ isActive }) =>
              `flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium transition ${
                isActive
                  ? 'border border-cyan-500/40 bg-gradient-to-r from-cyan-500/15 to-blue-500/10 text-cyan-300'
                  : 'text-slate-400 hover:bg-slate-800/60 hover:text-slate-100'
              }`
            }
          >
            <Icon className="h-4 w-4 shrink-0" />
            <span>{item.label}</span>
          </NavLink>
        );
      })}
    </nav>
  );

  return (
    <div className="cyber-grid-bg min-h-screen text-slate-100 lg:flex">
      {/* Desktop Sidebar */}
      <aside className="hidden w-64 shrink-0 flex-col border-r border-slate-800/80 bg-[#070D1A]/95 p-5 lg:flex">
        <div className="border-b border-slate-800 pb-5">
          <NextraceLogo size="sm" subtitle="CONSENT SEC-OPS" />
        </div>

        <div className="mt-6 flex-1">{renderNavLinks()}</div>

        <div className="mt-4 space-y-2 border-t border-slate-800 pt-4">
          <NavLink
            to={APP_ROUTES.ROOT}
            className="flex items-center justify-between rounded-lg border border-slate-800 bg-[#0B1326] px-3 py-2 text-xs text-slate-300 hover:border-cyan-500/40 hover:text-cyan-300"
          >
            <span>Public Consent Page</span>
            <ExternalLink className="h-3.5 w-3.5" />
          </NavLink>

          <div className="rounded-lg border border-slate-800 bg-[#0B1326] p-3">
            <p className="truncate text-xs font-semibold text-slate-200">
              {user?.username}
            </p>
            <p className="truncate text-[11px] text-slate-400">{user?.email}</p>
            <span className="mt-1.5 inline-block rounded bg-blue-500/15 px-2 py-0.5 font-mono text-[10px] text-blue-300">
              {user?.roles.join(', ')}
            </span>
          </div>
          <button
            type="button"
            onClick={() => void logout(false)}
            className="flex w-full items-center justify-center gap-2 rounded-lg border border-slate-700 bg-slate-800/70 px-3 py-2 text-xs font-medium text-slate-200 transition hover:bg-slate-800"
          >
            <LogOut className="h-3.5 w-3.5" />
            Sign Out
          </button>
        </div>
      </aside>

      {/* Mobile Topbar + Drawer */}
      <div className="flex flex-1 flex-col">
        <header className="flex items-center justify-between border-b border-slate-800/80 bg-[#070D1A]/95 px-4 py-3 lg:hidden">
          <NextraceLogo size="sm" subtitle="CONSENT SEC-OPS" />
          <button
            type="button"
            onClick={() => setMobileMenuOpen((v) => !v)}
            aria-label="Toggle navigation menu"
            className="rounded-lg border border-slate-700 p-2 text-slate-300"
          >
            {mobileMenuOpen ? <X className="h-4 w-4" /> : <Menu className="h-4 w-4" />}
          </button>
        </header>

        {mobileMenuOpen && (
          <div className="border-b border-slate-800 bg-[#070D1A] p-4 lg:hidden">
            {renderNavLinks(() => setMobileMenuOpen(false))}
            <button
              type="button"
              onClick={() => void logout(false)}
              className="mt-4 flex w-full items-center justify-center gap-2 rounded-lg border border-slate-700 bg-slate-800 px-3 py-2 text-xs text-slate-200"
            >
              <LogOut className="h-3.5 w-3.5" />
              Sign Out
            </button>
          </div>
        )}

        <main className="flex-1 p-5 lg:p-8">
          <div className="mx-auto max-w-6xl">
            <Outlet />
          </div>
        </main>
      </div>
    </div>
  );
}
