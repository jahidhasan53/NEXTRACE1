import { useState } from 'react';
import { Camera, CameraOff, Info, ShieldCheck, VideoOff } from 'lucide-react';

import { useCameraPermissionTest } from '@/hooks/useCameraPermissionTest';
import { PermissionStatusBadge } from './PermissionStatusBadge';

interface CameraPermissionPanelProps {
  sessionId: string | null;
  isAuthenticated: boolean;
  onEventRecorded?: () => void;
}

export function CameraPermissionPanel({
  sessionId,
  isAuthenticated,
  onEventRecorded,
}: CameraPermissionPanelProps) {
  const [consentConfirmed, setConsentConfirmed] = useState(false);

  const {
    videoRef,
    status,
    statusMessage,
    backendWarning,
    isStreamActive,
    startCamera,
    stopCamera,
  } = useCameraPermissionTest({
    sessionId,
    isAuthenticated,
    onEventRecorded,
  });

  return (
    <section
      aria-labelledby="camera-permission-heading"
      className="rounded-xl border border-slate-800 bg-[#0B1326] p-6 shadow-lg"
    >
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800/80 pb-4">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-lg border border-cyan-500/30 bg-cyan-500/10 text-cyan-400">
            <Camera className="h-5 w-5" />
          </div>
          <div>
            <h2
              id="camera-permission-heading"
              className="text-lg font-semibold text-slate-100"
            >
              Camera Permission Verification
            </h2>
            <p className="text-xs text-slate-400">
              Browser MediaDevices API (Explicit User Action Only)
            </p>
          </div>
        </div>
        <PermissionStatusBadge state={status} />
      </div>

      <div className="mt-4 rounded-lg border border-cyan-500/20 bg-cyan-950/20 p-4 text-sm text-slate-300">
        <div className="flex items-start gap-2.5">
          <Info className="mt-0.5 h-4 w-4 shrink-0 text-cyan-400" />
          <div className="space-y-1">
            <p className="font-medium text-cyan-300">
              How this camera permission test works
            </p>
            <p className="text-xs leading-relaxed text-slate-300">
              Clicking <strong>Start Camera</strong> opens your browser&apos;s
              standard camera permission dialog. Any live preview remains strictly
              inside your browser tab. NEXTRACE never activates your camera
              automatically, never captures photos, and never uploads video frames.
            </p>
          </div>
        </div>
      </div>

      <label className="mt-4 flex cursor-pointer items-start gap-3 rounded-lg border border-slate-800 bg-[#070D1A] p-3.5 text-sm text-slate-200 transition hover:border-cyan-500/40">
        <input
          type="checkbox"
          checked={consentConfirmed}
          onChange={(e) => setConsentConfirmed(e.target.checked)}
          className="mt-0.5 h-4 w-4 rounded border-slate-600 bg-slate-900 text-cyan-500 focus:ring-cyan-500"
        />
        <span className="text-xs leading-relaxed text-slate-300">
          I explicitly consent to request browser camera permission now for
          security testing and understand I can stop the preview at any time.
        </span>
      </label>

      <div className="mt-4 flex flex-wrap items-center gap-3">
        <button
          type="button"
          onClick={() => void startCamera(consentConfirmed)}
          disabled={!consentConfirmed || status === 'requesting' || isStreamActive}
          className="inline-flex items-center gap-2 rounded-lg bg-cyan-500 px-4 py-2 text-sm font-medium text-slate-950 transition hover:bg-cyan-400 disabled:cursor-not-allowed disabled:opacity-50"
        >
          <ShieldCheck className="h-4 w-4" />
          {status === 'requesting' ? 'Requesting Permission...' : 'Start Camera'}
        </button>

        <button
          type="button"
          onClick={() => void stopCamera('user_stopped')}
          disabled={!isStreamActive}
          className="inline-flex items-center gap-2 rounded-lg border border-rose-500/40 bg-rose-500/10 px-4 py-2 text-sm font-medium text-rose-300 transition hover:bg-rose-500/20 disabled:cursor-not-allowed disabled:opacity-40"
        >
          <CameraOff className="h-4 w-4" />
          Stop Camera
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

      <div className="mt-4 overflow-hidden rounded-lg border border-slate-800 bg-[#050811]">
        {isStreamActive ? (
          <div className="relative">
            <video
              ref={videoRef}
              autoPlay
              playsInline
              muted
              className="aspect-video w-full bg-black object-cover"
            />
            <span className="absolute left-3 top-3 inline-flex items-center gap-1.5 rounded-full border border-emerald-500/40 bg-slate-950/80 px-2.5 py-1 text-[11px] font-mono text-emerald-300">
              <span className="h-2 w-2 rounded-full bg-emerald-400" />
              LOCAL PREVIEW ACTIVE
            </span>
          </div>
        ) : (
          <div className="flex aspect-video flex-col items-center justify-center gap-2 p-6 text-center text-slate-500">
            <VideoOff className="h-8 w-8 text-slate-600" />
            <p className="text-xs">
              Camera preview appears here only after explicit consent and browser
              permission approval.
            </p>
          </div>
        )}
      </div>
    </section>
  );
}

