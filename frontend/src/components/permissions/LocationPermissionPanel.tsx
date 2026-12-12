import { useState } from 'react';
import { Eraser, Info, MapPin, ShieldCheck } from 'lucide-react';

import { useLocationPermissionTest } from '@/hooks/useLocationPermissionTest';
import { PermissionStatusBadge } from './PermissionStatusBadge';

interface LocationPermissionPanelProps {
  sessionId: string | null;
  isAuthenticated: boolean;
  onEventRecorded?: () => void;
}

export function LocationPermissionPanel({
  sessionId,
  isAuthenticated,
  onEventRecorded,
}: LocationPermissionPanelProps) {
  const [consentConfirmed, setConsentConfirmed] = useState(false);

  const {
    status,
    statusMessage,
    backendWarning,
    lastCheckedAt,
    requestLocationPermission,
    clearLocationState,
  } = useLocationPermissionTest({
    sessionId,
    isAuthenticated,
    onEventRecorded,
  });

  return (
    <section
      aria-labelledby="gps-permission-heading"
      className="rounded-xl border border-slate-800 bg-[#0B1326] p-6 shadow-lg"
    >
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800/80 pb-4">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-lg border border-blue-500/30 bg-blue-500/10 text-blue-400">
            <MapPin className="h-5 w-5" />
          </div>
          <div>
            <h2
              id="gps-permission-heading"
              className="text-lg font-semibold text-slate-100"
            >
              GPS / Location Permission Verification
            </h2>
            <p className="text-xs text-slate-400">
              Single-Shot Browser Geolocation API (No Coordinate Storage)
            </p>
          </div>
        </div>
        <PermissionStatusBadge state={status} />
      </div>

      <div className="mt-4 rounded-lg border border-blue-500/20 bg-blue-950/20 p-4 text-sm text-slate-300">
        <div className="flex items-start gap-2.5">
          <Info className="mt-0.5 h-4 w-4 shrink-0 text-blue-400" />
          <div className="space-y-1">
            <p className="font-medium text-blue-300">
              Privacy-first geolocation check
            </p>
            <p className="text-xs leading-relaxed text-slate-300">
              Clicking <strong>Request GPS Permission</strong> triggers a single
              browser geolocation permission check. NEXTRACE does not track your
              location continuously and does not transmit or store exact GPS
              coordinates on the backend by default.
            </p>
          </div>
        </div>
      </div>

      <label className="mt-4 flex cursor-pointer items-start gap-3 rounded-lg border border-slate-800 bg-[#070D1A] p-3.5 text-sm text-slate-200 transition hover:border-blue-500/40">
        <input
          type="checkbox"
          checked={consentConfirmed}
          onChange={(e) => setConsentConfirmed(e.target.checked)}
          className="mt-0.5 h-4 w-4 rounded border-slate-600 bg-slate-900 text-blue-500 focus:ring-blue-500"
        />
        <span className="text-xs leading-relaxed text-slate-300">
          I explicitly consent to run a one-time browser geolocation permission
          test and understand exact coordinates are discarded rather than stored.
        </span>
      </label>

      <div className="mt-4 flex flex-wrap items-center gap-3">
        <button
          type="button"
          onClick={() => void requestLocationPermission(consentConfirmed)}
          disabled={!consentConfirmed || status === 'requesting'}
          className="inline-flex items-center gap-2 rounded-lg bg-blue-500 px-4 py-2 text-sm font-medium text-white transition hover:bg-blue-400 disabled:cursor-not-allowed disabled:opacity-50"
        >
          <ShieldCheck className="h-4 w-4" />
          {status === 'requesting'
            ? 'Checking Permission...'
            : 'Request GPS Permission'}
        </button>

        <button
          type="button"
          onClick={() => void clearLocationState()}
          className="inline-flex items-center gap-2 rounded-lg border border-slate-700 bg-slate-800/60 px-4 py-2 text-sm font-medium text-slate-200 transition hover:bg-slate-800"
        >
          <Eraser className="h-4 w-4" />
          Clear Status &amp; Metadata
        </button>
      </div>

      <div
        role="status"
        aria-live="polite"
        className="mt-4 rounded-lg border border-slate-800 bg-[#050811] px-4 py-3 text-xs text-slate-300"
      >
        {statusMessage}
      </div>

      {backendWarning && (
        <div className="mt-3 rounded-lg border border-amber-500/30 bg-amber-500/10 px-4 py-2.5 text-xs text-amber-200">
          {backendWarning}
        </div>
      )}

      <div className="mt-4 rounded-lg border border-slate-800 bg-[#050811] p-4 text-xs text-slate-400">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span>Coordinate Transmission Policy:</span>
          <span className="font-mono text-emerald-400">
            OMITTED_BY_DEFAULT (METADATA ONLY)
          </span>
        </div>
        {lastCheckedAt && (
          <div className="mt-2 flex flex-wrap items-center justify-between gap-2 border-t border-slate-800/80 pt-2">
            <span>Last Explicit Check:</span>
            <span className="font-mono text-slate-300">{lastCheckedAt}</span>
          </div>
        )}
      </div>
    </section>
  );
}

