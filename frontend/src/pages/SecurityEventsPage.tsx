import { useCallback, useEffect, useState } from 'react';

import { securityApi, type SecurityEventItem } from '@/services/platformService';

export function SecurityEventsPage() {
  const [events, setEvents] = useState<SecurityEventItem[]>([]);
  const [statusFilter, setStatusFilter] = useState('');
  const [severityFilter, setSeverityFilter] = useState('');
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const res = await securityApi.list({
        status: statusFilter || undefined,
        severity: severityFilter || undefined,
      });
      setEvents(res.items);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load security events.');
    }
  }, [severityFilter, statusFilter]);

  useEffect(() => {
    void load();
  }, [load]);

  const handleStatusUpdate = async (
    eventId: string,
    status: 'investigating' | 'resolved' | 'dismissed'
  ) => {
    try {
      await securityApi.updateStatus(eventId, { status });
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Update failed.');
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <p className="text-xs font-mono uppercase tracking-[0.2em] text-cyan-400">
          Admin Security Monitoring
        </p>
        <h1 className="text-2xl font-semibold text-slate-100">Security Events</h1>
      </div>

      {error && (
        <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-4 py-3 text-xs text-rose-200">
          {error}
        </div>
      )}

      <div className="rounded-xl border border-slate-800 bg-[#0B1326] p-5">
        <div className="mb-4 flex flex-wrap gap-2">
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="rounded-lg border border-slate-700 bg-[#050811] px-3 py-1.5 text-xs text-slate-100"
          >
            <option value="">All Statuses</option>
            <option value="open">open</option>
            <option value="investigating">investigating</option>
            <option value="resolved">resolved</option>
            <option value="dismissed">dismissed</option>
          </select>
          <select
            value={severityFilter}
            onChange={(e) => setSeverityFilter(e.target.value)}
            className="rounded-lg border border-slate-700 bg-[#050811] px-3 py-1.5 text-xs text-slate-100"
          >
            <option value="">All Severities</option>
            <option value="critical">critical</option>
            <option value="high">high</option>
            <option value="medium">medium</option>
            <option value="low">low</option>
          </select>
        </div>

        {events.length === 0 ? (
          <p className="py-8 text-center text-xs text-slate-500">
            No security events recorded.
          </p>
        ) : (
          <div className="space-y-3">
            {events.map((ev) => (
              <div
                key={ev.id}
                className="flex flex-wrap items-center justify-between gap-4 rounded-lg border border-slate-800 bg-[#050811] p-4"
              >
                <div className="space-y-1">
                  <div className="flex items-center gap-2">
                    <span className="rounded bg-rose-500/15 px-2 py-0.5 font-mono text-[11px] uppercase text-rose-300">
                      {ev.severity}
                    </span>
                    <span className="rounded bg-slate-800 px-2 py-0.5 font-mono text-[11px] text-cyan-300">
                      {ev.status}
                    </span>
                    <span className="font-mono text-[11px] text-slate-400">
                      {ev.category}
                    </span>
                  </div>
                  <p className="text-sm font-medium text-slate-100">{ev.title}</p>
                  <p className="text-xs text-slate-400">{ev.description}</p>
                </div>

                <div className="flex flex-wrap gap-2">
                  <button
                    type="button"
                    onClick={() => void handleStatusUpdate(ev.id, 'investigating')}
                    className="rounded border border-blue-500/40 bg-blue-500/10 px-3 py-1 text-xs text-blue-300 hover:bg-blue-500/20"
                  >
                    Investigate
                  </button>
                  <button
                    type="button"
                    onClick={() => void handleStatusUpdate(ev.id, 'resolved')}
                    className="rounded border border-emerald-500/40 bg-emerald-500/10 px-3 py-1 text-xs text-emerald-300 hover:bg-emerald-500/20"
                  >
                    Resolve
                  </button>
                  <button
                    type="button"
                    onClick={() => void handleStatusUpdate(ev.id, 'dismissed')}
                    className="rounded border border-slate-700 bg-slate-800 px-3 py-1 text-xs text-slate-300 hover:bg-slate-700"
                  >
                    Dismiss
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

