import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  Activity,
  Camera,
  CheckCircle2,
  ShieldAlert,
  ShieldCheck,
} from 'lucide-react';

import { useAuth } from '@/contexts/AuthContext';
import { APP_ROUTES } from '@/routes';
import {
  reportsApi,
  systemApi,
  type SummaryReport,
  type SystemInfo,
} from '@/services/platformService';

export function OverviewPage() {
  const { user, isAdmin } = useAuth();
  const [summary, setSummary] = useState<SummaryReport | null>(null);
  const [systemInfo, setSystemInfo] = useState<SystemInfo | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    Promise.all([reportsApi.summary(), systemApi.info()])
      .then(([sumRes, sysRes]) => {
        if (!active) return;
        setSummary(sumRes);
        setSystemInfo(sysRes);
      })
      .catch((err) => {
        if (active) {
          setError(err instanceof Error ? err.message : 'Unable to load dashboard summary.');
        }
      });
    return () => {
      active = false;
    };
  }, []);

  const activeCount = summary?.sessions.by_status['ACTIVE'] ?? 0;
  const completedCount = summary?.sessions.by_status['COMPLETED'] ?? 0;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <p className="text-xs font-mono uppercase tracking-[0.2em] text-cyan-400">
            Security Operations Overview
          </p>
          <h1 className="text-2xl font-semibold text-slate-100">
            Welcome, {user?.full_name || user?.username}
          </h1>
        </div>

        <div className="flex flex-wrap gap-3">
          <Link
            to={APP_ROUTES.SESSIONS}
            className="inline-flex items-center gap-2 rounded-lg border border-slate-700 bg-[#0B1326] px-4 py-2 text-xs font-medium text-slate-200 hover:border-cyan-500/50"
          >
            <Activity className="h-4 w-4 text-cyan-400" />
            Manage Sessions
          </Link>
          <Link
            to={APP_ROUTES.PERMISSIONS}
            className="inline-flex items-center gap-2 rounded-lg bg-cyan-500 px-4 py-2 text-xs font-semibold text-slate-950 hover:bg-cyan-400"
          >
            <Camera className="h-4 w-4" />
            Run Permission Test
          </Link>
        </div>
      </div>

      {error && (
        <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-4 py-3 text-xs text-rose-200">
          {error}
        </div>
      )}

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div className="rounded-xl border border-slate-800 bg-[#0B1326] p-5">
          <p className="text-xs text-slate-400">Total Testing Sessions</p>
          <p className="mt-2 text-3xl font-bold text-slate-100">
            {summary?.sessions.total_sessions ?? '—'}
          </p>
          <p className="mt-1 text-xs font-mono text-cyan-400">
            {activeCount} ACTIVE / {completedCount} COMPLETED
          </p>
        </div>

        <div className="rounded-xl border border-slate-800 bg-[#0B1326] p-5">
          <p className="text-xs text-slate-400">Permission Events Logged</p>
          <p className="mt-2 text-3xl font-bold text-slate-100">
            {summary?.permissions.total_events ?? '—'}
          </p>
          <p className="mt-1 text-xs font-mono text-blue-400">
            CAM: {summary?.permissions.by_permission_type['CAMERA'] ?? 0} | GPS:{' '}
            {summary?.permissions.by_permission_type['GPS'] ?? 0}
          </p>
        </div>

        <div className="rounded-xl border border-slate-800 bg-[#0B1326] p-5">
          <p className="text-xs text-slate-400">Retention Policy</p>
          <p className="mt-2 text-3xl font-bold text-slate-100">
            {systemInfo ? `${systemInfo.data_retention_days}d` : '—'}
          </p>
          <p className="mt-1 text-xs text-emerald-400">
            Zero raw media or precise GPS stored
          </p>
        </div>

        <div className="rounded-xl border border-slate-800 bg-[#0B1326] p-5">
          <p className="text-xs text-slate-400">
            {isAdmin ? 'Open Security Events' : 'Account Verification'}
          </p>
          {isAdmin ? (
            <>
              <p className="mt-2 text-3xl font-bold text-slate-100">
                {summary?.security?.open_security_events ?? 0}
              </p>
              <p className="mt-1 text-xs text-amber-300">
                {summary?.security?.total_audit_events ?? 0} audit records
              </p>
            </>
          ) : (
            <>
              <p className="mt-2 flex items-center gap-2 text-lg font-semibold text-emerald-400">
                <CheckCircle2 className="h-5 w-5" />
                {user?.status.toUpperCase()}
              </p>
              <p className="mt-1 text-xs text-slate-400">
                Scope: User-isolated data access
              </p>
            </>
          )}
        </div>
      </div>

      <section className="rounded-xl border border-cyan-500/20 bg-[#0B1326] p-6">
        <div className="flex items-start gap-3">
          <ShieldCheck className="mt-0.5 h-5 w-5 shrink-0 text-cyan-400" />
          <div className="space-y-1">
            <h2 className="text-sm font-semibold text-slate-100">
              Consent-First Security &amp; Privacy Architecture
            </h2>
            <p className="text-xs leading-relaxed text-slate-300">
              {systemInfo?.consent_policy ||
                'Explicit user consent via standard browser permissions is required for all camera and geolocation testing.'}
            </p>
          </div>
        </div>
      </section>

      {isAdmin && summary?.security && (
        <section className="rounded-xl border border-slate-800 bg-[#0B1326] p-6">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <ShieldAlert className="h-4 w-4 text-amber-400" />
              <h2 className="text-sm font-semibold text-slate-100">
                Security Event Breakdown (Admin)
              </h2>
            </div>
            <Link
              to={APP_ROUTES.SECURITY}
              className="text-xs text-cyan-400 hover:underline"
            >
              Open Triage Queue →
            </Link>
          </div>
          <div className="mt-4 grid gap-3 sm:grid-cols-4">
            {(['critical', 'high', 'medium', 'low'] as const).map((sev) => (
              <div
                key={sev}
                className="rounded-lg border border-slate-800 bg-[#050811] p-3"
              >
                <p className="text-[11px] font-mono uppercase text-slate-400">
                  {sev}
                </p>
                <p className="mt-1 text-xl font-bold text-slate-100">
                  {summary.security?.by_severity[sev] ?? 0}
                </p>
              </div>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}

