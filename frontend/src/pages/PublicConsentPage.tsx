import { Link, useSearchParams } from 'react-router-dom';
import {
  CheckCircle2,
  Eye,
  Lock,
  LogIn,
  ShieldCheck,
  Sparkles,
} from 'lucide-react';

import { NextraceLogo } from '@/components/common/NextraceLogo';
import { CameraPermissionPanel } from '@/components/permissions/CameraPermissionPanel';
import { LocationPermissionPanel } from '@/components/permissions/LocationPermissionPanel';
import { useAuth } from '@/contexts/AuthContext';
import { APP_ROUTES } from '@/routes';

/**
 * Transparent public consent-based permission diagnostics page.
 *
 * Served at `/` and `/consent` when a user visits via local or tunneled HTTPS URL.
 * Supports `?mode=combined|camera|gps` and optional `?label=...` while always
 * requiring explicit user consent and manual button click before any sensor access.
 */
export function PublicConsentPage() {
  const { isAuthenticated } = useAuth();
  const [searchParams] = useSearchParams();
  const modeParam = searchParams.get('mode');
  const sessionLabel = searchParams.get('label')?.trim() || '';
  const showCamera = modeParam !== 'gps';
  const showLocation = modeParam !== 'camera';

  return (
    <div className="cyber-grid-bg min-h-screen text-slate-100">
      <header className="sticky top-0 z-20 border-b border-slate-800/80 bg-[#070D1A]/85 backdrop-blur-md">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-4 px-6 py-3.5">
          <NextraceLogo size="md" subtitle="Consent Permission Diagnostics" />

          <div className="flex flex-wrap items-center gap-3">
            <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-500/35 bg-emerald-500/10 px-3 py-1 text-xs font-medium text-emerald-300">
              <Lock className="h-3.5 w-3.5" />
              Explicit Consent Only
            </span>
            <Link
              to={isAuthenticated ? APP_ROUTES.DASHBOARD : APP_ROUTES.LOGIN}
              className="inline-flex items-center gap-2 rounded-lg border border-cyan-500/40 bg-gradient-to-r from-cyan-500/15 to-blue-500/15 px-4 py-1.5 text-xs font-semibold text-cyan-200 transition hover:border-cyan-400 hover:from-cyan-500/25 hover:to-blue-500/25"
            >
              <LogIn className="h-3.5 w-3.5" />
              {isAuthenticated ? 'Open Operator Dashboard' : 'Operator Sign In'}
            </Link>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-6xl space-y-6 px-6 py-8">
        <section className="cyber-card relative overflow-hidden rounded-2xl border border-cyan-500/25 p-6 sm:p-8">
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div className="max-w-3xl space-y-3">
              <div className="inline-flex items-center gap-2 rounded-full border border-cyan-500/30 bg-cyan-500/10 px-3 py-1 text-[11px] font-mono uppercase tracking-wider text-cyan-300">
                <Sparkles className="h-3 w-3" />
                {sessionLabel
                  ? `Session: ${sessionLabel}`
                  : 'Authorized Security Diagnostics'}
              </div>
              <h1 className="text-2xl font-bold tracking-tight text-slate-100 sm:text-3xl">
                Transparent Browser Permission Verification
              </h1>
              <p className="text-sm leading-relaxed text-slate-300">
                Test how your browser handles{' '}
                <strong className="text-cyan-300">Camera (MediaDevices)</strong>{' '}
                and{' '}
                <strong className="text-blue-300">
                  Location (Geolocation)
                </strong>{' '}
                permission prompts over HTTPS. Every check begins only after you
                confirm consent and press a test button.
              </p>
            </div>

            <div className="grid gap-2 text-xs text-slate-300 sm:min-w-[230px]">
              <div className="flex items-center gap-2 rounded-lg border border-slate-800 bg-[#050811]/80 px-3 py-2">
                <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-400" />
                <span>Zero automatic sensor start</span>
              </div>
              <div className="flex items-center gap-2 rounded-lg border border-slate-800 bg-[#050811]/80 px-3 py-2">
                <Eye className="h-4 w-4 shrink-0 text-cyan-400" />
                <span>Local-only camera preview</span>
              </div>
              <div className="flex items-center gap-2 rounded-lg border border-slate-800 bg-[#050811]/80 px-3 py-2">
                <ShieldCheck className="h-4 w-4 shrink-0 text-blue-400" />
                <span>Coordinates omitted by default</span>
              </div>
            </div>
          </div>
        </section>

        <div
          className={`grid gap-6 ${
            showCamera && showLocation ? 'lg:grid-cols-2' : 'mx-auto max-w-2xl'
          }`}
        >
          {showCamera && (
            <CameraPermissionPanel sessionId={null} isAuthenticated={false} />
          )}
          {showLocation && (
            <LocationPermissionPanel sessionId={null} isAuthenticated={false} />
          )}
        </div>
      </main>
    </div>
  );
}
