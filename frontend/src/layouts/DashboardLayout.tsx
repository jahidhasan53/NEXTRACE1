import { useState } from 'react';
import { NavLink, Outlet } from 'react-router-dom';
import {
  Activity,
  Camera,
  FileSearch,
  LayoutDashboard,
  LogOut,
  Menu,
  ShieldAlert,
  ShieldCheck,
  UserCog,
  Users,
  X,
} from 'lucide-react';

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
                  ? 'border border-cyan-500/40 bg-cyan-500/10 text-cyan-300'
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
    <div className="min-h-screen bg-[#050811] text-slate-100 lg:flex">
      {/* Desktop Sidebar */}
      <aside className="hidden w-64 shrink-0 flex-col border-r border-slate-800/80 bg-[#070D1A] p-5 lg:flex">
        <div className="flex items-center gap-2.5 border-b border-slate-800 pb-5">
          <div className="flex h-9 w-9 items-center justify-center rounded-lg border border-cyan-500/40 bg-cyan-500/10 text-cyan-400">
            <ShieldCheck className="h-5 w-5" />
          </div>
          <div>
            <p className="text-sm font-bold tracking-wider text-slate-100">NEXTRACE</p>
            <p className="text-[11px] font-mono text-cyan-400">CONSENT SEC-OPS</p>
          </div>
        </div>

        <div className="mt-6 flex-1">{renderNavLinks()}</div>

        <div className="mt-6 border-t border-slate-800 pt-4">
          <div className="mb-3 rounded-lg border border-slate-800 bg-[#0B1326] p-3">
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
        <header className="flex items-center justify-between border-b border-slate-800/80 bg-[#070D1A] px-4 py-3 lg:hidden">
          <div className="flex items-center gap-2">
            <ShieldCheck className="h-5 w-5 text-cyan-400" />
            <span className="text-sm font-bold tracking-wider">NEXTRACE</span>
          </div>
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

