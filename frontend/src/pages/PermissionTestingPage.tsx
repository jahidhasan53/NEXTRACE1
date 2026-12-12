import { useCallback, useEffect, useState } from 'react';
import { History, Lock, RefreshCw, ShieldAlert } from 'lucide-react';

import { CameraPermissionPanel } from '@/components/permissions/CameraPermissionPanel';
import { LocationPermissionPanel } from '@/components/permissions/LocationPermissionPanel';
import { useAuth } from '@/contexts/AuthContext';
import {
  listActiveSessions,
  listSessionPermissionEvents,
} from '@/services/permissionService';
import type {
  PermissionEventRecord,
  TestingSessionItem,
} from '@/types/permission';

export function PermissionTestingPage() {
  const { isAuthenticated } = useAuth();
  const [sessions, setSessions] = useState<TestingSessionItem[]>([]);
  const [selectedSessionId, setSelectedSessionId] = useState<string>('');
  const [events, setEvents] = useState<PermissionEventRecord[]>([]);
  const [page, setPage] = useState(1);
  const [totalPages, setTotalPages] = useState(0);
  const [syncError, setSyncError] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(false);

  const loadSessions = useCallback(async () => {
    if (!isAuthenticated) {
      setSessions([]);
      setSelectedSessionId('');
      return;
    }
    setIsLoading(true);
    try {
      const res = await listActiveSessions();
      setSessions(res.items);
      if (res.items.length > 0) {
        setSelectedSessionId((prev) =>
          res.items.some((item) => item.id === prev) ? prev : res.items[0].id
        );
      } else {
        setSelectedSessionId('');
      }
      setSyncError(null);
    } catch (err) {
      setSyncError(
        err instanceof Error ? err.message : 'Failed to load active sessions.'
      );
    } finally {
      setIsLoading(false);
    }
  }, [isAuthenticated]);

  const loadHistory = useCallback(async () => {
    if (!isAuthenticated || !selectedSessionId) {
      setEvents([]);
      setTotalPages(0);
      return;
    }
    try {
      const res = await listSessionPermissionEvents(selectedSessionId, {
        page,
        pageSize: 10,
      });
      setEvents(res.items);
      setTotalPages(res.total_pages);
      setSyncError(null);
    } catch (err) {
      setSyncError(
        err instanceof Error ? err.message : 'Failed to load permission history.'
      );
    }
  }, [isAuthenticated, page, selectedSessionId]);

  useEffect(() => {
    void loadSessions();
  }, [loadSessions]);

  useEffect(() => {
    void loadHistory();
  }, [loadHistory]);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <p className="text-xs font-mono uppercase tracking-[0.2em] text-cyan-400">
            Permission Verification
          </p>
          <h1 className="text-2xl font-semibold text-slate-100">
            Consent-Based Camera &amp; GPS Testing
          </h1>
        </div>
        <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-500/30 bg-emerald-500/10 px-3 py-1 text-xs font-medium text-emerald-300">
          <Lock className="h-3.5 w-3.5" />
          Explicit Browser Consent Enforced
        </span>
      </div>

      <section className="rounded-xl border border-slate-800 bg-[#0B1326] p-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-sm font-semibold text-slate-100">
              Active Testing Session Binding
            </h2>
            <p className="text-xs text-slate-400">
              Permission events are recorded only to an ACTIVE session owned by
              your account.
            </p>
          </div>
          <button
            type="button"
            onClick={() => void loadSessions()}
            disabled={isLoading}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800 px-3 py-1.5 text-xs text-slate-200 hover:bg-slate-700"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Refresh Active Sessions
          </button>
        </div>

        <div className="mt-4">
          <select
            value={selectedSessionId}
            onChange={(e) => {
              setSelectedSessionId(e.target.value);
              setPage(1);
            }}
            disabled={sessions.length === 0}
            aria-label="Active testing session"
            className="w-full rounded-lg border border-slate-700 bg-[#050811] px-3 py-2 text-xs text-slate-200 disabled:opacity-50"
          >
            {sessions.length === 0 ? (
              <option value="">
                No ACTIVE sessions found — start a session on the Testing Sessions page
                to persist events
              </option>
            ) : (
              sessions.map((sess) => (
                <option key={sess.id} value={sess.id}>
                  {sess.name} ({sess.session_type})
                </option>
              ))
            )}
          </select>
        </div>

        {syncError && (
          <div className="mt-3 flex items-center gap-2 rounded-lg border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-200">
            <ShieldAlert className="h-4 w-4 shrink-0" />
            <span>{syncError}</span>
          </div>
        )}
      </section>

      <div className="grid gap-6 lg:grid-cols-2">
        <CameraPermissionPanel
          sessionId={selectedSessionId || null}
          isAuthenticated={isAuthenticated}
          onEventRecorded={() => void loadHistory()}
        />

        <LocationPermissionPanel
          sessionId={selectedSessionId || null}
          isAuthenticated={isAuthenticated}
          onEventRecorded={() => void loadHistory()}
        />
      </div>

      <section className="rounded-xl border border-slate-800 bg-[#0B1326] p-6">
        <div className="flex items-center justify-between gap-3 border-b border-slate-800 pb-3">
          <div className="flex items-center gap-2">
            <History className="h-4 w-4 text-cyan-400" />
            <h2 className="text-sm font-semibold text-slate-100">
              Session Permission Event History
            </h2>
          </div>
          {totalPages > 1 && (
            <div className="flex items-center gap-2 text-xs">
              <button
                type="button"
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                disabled={page <= 1}
                className="rounded border border-slate-700 px-2.5 py-1 text-slate-300 disabled:opacity-40"
              >
                Prev
              </button>
              <span className="font-mono text-slate-400">
                {page} / {totalPages}
              </span>
              <button
                type="button"
                onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                disabled={page >= totalPages}
                className="rounded border border-slate-700 px-2.5 py-1 text-slate-300 disabled:opacity-40"
              >
                Next
              </button>
            </div>
          )}
        </div>

        {events.length === 0 ? (
          <p className="py-6 text-center text-xs text-slate-500">
            {selectedSessionId
              ? 'No permission events recorded in this session yet.'
              : 'Select or start an active testing session above to record persisted events.'}
          </p>
        ) : (
          <div className="mt-4 overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-800 text-slate-400">
                <tr>
                  <th className="py-2 pr-4 font-medium">Type</th>
                  <th className="py-2 pr-4 font-medium">Event</th>
                  <th className="py-2 pr-4 font-medium">Status</th>
                  <th className="py-2 pr-4 font-medium">Consent</th>
                  <th className="py-2 font-medium">Recorded At</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70 text-slate-300">
                {events.map((ev) => (
                  <tr key={ev.id}>
                    <td className="py-2.5 pr-4 font-mono text-cyan-300">
                      {ev.permission_type}
                    </td>
                    <td className="py-2.5 pr-4 font-mono">{ev.event_type}</td>
                    <td className="py-2.5 pr-4">{ev.permission_status}</td>
                    <td className="py-2.5 pr-4">
                      {ev.consent_given ? 'Explicit' : 'Missing'}
                    </td>
                    <td className="py-2.5 font-mono text-slate-400">
                      {new Date(ev.created_at).toLocaleString()}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
