import { Link, useSearchParams } from 'react-router-dom';
import { Lock, LogIn, ShieldCheck } from 'lucide-react';

import { CameraPermissionPanel } from '@/components/permissions/CameraPermissionPanel';
import { LocationPermissionPanel } from '@/components/permissions/LocationPermissionPanel';
import { useAuth } from '@/contexts/AuthContext';
import { APP_ROUTES } from '@/routes';

/**
 * Transparent public consent-based permission diagnostics page.
 *
 * Served at `/` and `/consent` when a user visits via local or tunneled HTTPS URL.
 * Supports `?mode=combined|camera|gps` from the CLI launcher while always
 * requiring explicit user consent and manual button click before any sensor access.
 */
export function PublicConsentPage() {
  const { isAuthenticated } = useAuth();
  const [searchParams] = useSearchParams();
  const modeParam = searchParams.get('mode');
  const showCamera = modeParam !== 'gps';
  const showLocation = modeParam !== 'camera';

  return (
    <div className="min-h-screen bg-[#050811] text-slate-100">
      <header className="border-b border-slate-800/80 bg-[#070D1A]/95 backdrop-blur">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-4 px-6 py-4">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl border border-cyan-500/40 bg-cyan-500/10 text-cyan-400">
              <ShieldCheck className="h-5 w-5" />
            </div>
            <div>
              <p className="text-xs font-mono uppercase tracking-[0.25em] text-cyan-400">
                NEXTRACE Diagnostics
              </p>
              <h1 className="text-lg font-semibold tracking-tight text-slate-100">
                Consent-Based Browser Permission Verification
              </h1>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-500/30 bg-emerald-500/10 px-3 py-1 text-xs font-medium text-emerald-300">
              <Lock className="h-3.5 w-3.5" />
              Explicit Consent Only
            </span>
            <Link
              to={isAuthenticated ? APP_ROUTES.DASHBOARD : APP_ROUTES.LOGIN}
              className="inline-flex items-center gap-2 rounded-lg border border-cyan-500/40 bg-cyan-500/10 px-3.5 py-1.5 text-xs font-medium text-cyan-300 transition hover:bg-cyan-500/20"
            >
              <LogIn className="h-3.5 w-3.5" />
              {isAuthenticated ? 'Open Operator Dashboard' : 'Operator Sign In'}
            </Link>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-6xl space-y-6 px-6 py-8">
        <section className="rounded-xl border border-cyan-500/25 bg-[#0B1326] p-6">
          <h2 className="text-base font-semibold text-slate-100">
            Transparent Browser Permission Security Check
          </h2>
          <p className="mt-2 text-xs leading-relaxed text-slate-300">
            This public NEXTRACE verification page allows you to explicitly test
            how your browser handles <strong>Camera (MediaDevices)</strong> and{' '}
            <strong>Location (Geolocation)</strong> permission prompts over HTTPS.
            No sensor is activated automatically, no images or video frames are
            captured or uploaded, and exact GPS coordinates are discarded rather
            than stored.
          </p>
        </section>

        <div
          className={`grid gap-6 ${
            showCamera && showLocation ? 'lg:grid-cols-2' : 'max-w-2xl'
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
