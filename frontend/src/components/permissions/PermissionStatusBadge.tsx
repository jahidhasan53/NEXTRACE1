import type { CameraUiState, LocationUiState } from '@/types/permission';

type CombinedState = CameraUiState | LocationUiState;

const STATE_STYLES: Record<CombinedState, string> = {
  idle: 'border-slate-700 bg-slate-800/70 text-slate-300',
  requesting: 'border-cyan-500/50 bg-cyan-500/15 text-cyan-300',
  granted: 'border-emerald-500/50 bg-emerald-500/15 text-emerald-300',
  denied: 'border-rose-500/50 bg-rose-500/15 text-rose-300',
  dismissed: 'border-amber-500/50 bg-amber-500/15 text-amber-300',
  unavailable: 'border-amber-500/50 bg-amber-500/15 text-amber-300',
  timeout: 'border-amber-500/50 bg-amber-500/15 text-amber-300',
  revoked: 'border-rose-500/50 bg-rose-500/15 text-rose-300',
  stopped: 'border-blue-500/40 bg-blue-500/15 text-blue-300',
  cleared: 'border-slate-600 bg-slate-800/80 text-slate-300',
  error: 'border-rose-500/60 bg-rose-500/20 text-rose-200',
};

interface PermissionStatusBadgeProps {
  state: CombinedState;
}

export function PermissionStatusBadge({ state }: PermissionStatusBadgeProps) {
  return (
    <span
      className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-mono uppercase tracking-wider ${STATE_STYLES[state]}`}
    >
      {state}
    </span>
  );
}

