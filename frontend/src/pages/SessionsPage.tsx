import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { Play, Plus, Square, Trash2, XCircle } from 'lucide-react';

import { sessionsApi } from '@/services/platformService';
import type { TestingSessionItem } from '@/types/permission';

export function SessionsPage() {
  const [sessions, setSessions] = useState<TestingSessionItem[]>([]);
  const [statusFilter, setStatusFilter] = useState('');
  const [search, setSearch] = useState('');
  const [page, setPage] = useState(1);
  const [totalPages, setTotalPages] = useState(0);
  const [error, setError] = useState<string | null>(null);

  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [sessionType, setSessionType] = useState('combined');
  const [autoStart, setAutoStart] = useState(true);
  const [consentConfirmed, setConsentConfirmed] = useState(true);
  const [creating, setCreating] = useState(false);

  const load = useCallback(async () => {
    try {
      const res = await sessionsApi.list({
        page,
        page_size: 10,
        status: statusFilter || undefined,
        search: search.trim() || undefined,
      });
      setSessions(res.items);
      setTotalPages(res.total_pages);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load sessions.');
    }
  }, [page, search, statusFilter]);

  useEffect(() => {
    void load();
  }, [load]);

  const handleCreate = async (e: FormEvent) => {
    e.preventDefault();
    setCreating(true);
    setError(null);
    try {
      await sessionsApi.create({
        name: name.trim(),
        description: description.trim() || undefined,
        session_type: sessionType,
        consent_confirmed: consentConfirmed,
        auto_start: autoStart,
      });
      setName('');
      setDescription('');
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to create session.');
    } finally {
      setCreating(false);
    }
  };

  const runAction = async (fn: () => Promise<unknown>) => {
    setError(null);
    try {
      await fn();
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Session action failed.');
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <p className="text-xs font-mono uppercase tracking-[0.2em] text-cyan-400">
          Session Engine
        </p>
        <h1 className="text-2xl font-semibold text-slate-100">
          Testing Sessions
        </h1>
      </div>

      {error && (
        <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-4 py-3 text-xs text-rose-200">
          {error}
        </div>
      )}

      <form
        onSubmit={(e) => void handleCreate(e)}
        className="rounded-xl border border-slate-800 bg-[#0B1326] p-5 space-y-4"
      >
        <h2 className="text-sm font-semibold text-slate-100">
          New Consent Testing Session
        </h2>
        <div className="grid gap-3 md:grid-cols-3">
          <input
            type="text"
            required
            minLength={3}
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="Session name (e.g., Browser Camera Audit)"
            className="rounded-lg border border-slate-700 bg-[#050811] px-3 py-2 text-xs text-slate-100"
          />
          <select
            value={sessionType}
            onChange={(e) => setSessionType(e.target.value)}
            className="rounded-lg border border-slate-700 bg-[#050811] px-3 py-2 text-xs text-slate-100"
          >
            <option value="combined">Combined (Camera + GPS)</option>
            <option value="camera_permission">Camera Permission Only</option>
            <option value="location_permission">Location Permission Only</option>
            <option value="consent_check">General Consent Check</option>
          </select>
          <input
            type="text"
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            placeholder="Optional description"
            className="rounded-lg border border-slate-700 bg-[#050811] px-3 py-2 text-xs text-slate-100"
          />
        </div>

        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex flex-wrap gap-5 text-xs text-slate-300">
            <label className="flex items-center gap-2">
              <input
                type="checkbox"
                checked={consentConfirmed}
                onChange={(e) => setConsentConfirmed(e.target.checked)}
                className="h-4 w-4 rounded border-slate-600 bg-slate-900"
              />
              Explicit consent confirmed
            </label>
            <label className="flex items-center gap-2">
              <input
                type="checkbox"
                checked={autoStart}
                onChange={(e) => setAutoStart(e.target.checked)}
                className="h-4 w-4 rounded border-slate-600 bg-slate-900"
              />
              Start immediately (ACTIVE)
            </label>
          </div>
          <button
            type="submit"
            disabled={creating || !consentConfirmed}
            className="inline-flex items-center gap-1.5 rounded-lg bg-cyan-500 px-4 py-2 text-xs font-semibold text-slate-950 hover:bg-cyan-400 disabled:opacity-50"
          >
            <Plus className="h-4 w-4" />
            {creating ? 'Creating...' : 'Create Session'}
          </button>
        </div>
      </form>

      <div className="rounded-xl border border-slate-800 bg-[#0B1326] p-5">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap gap-2">
            <input
              type="text"
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                setPage(1);
              }}
              placeholder="Search sessions..."
              className="rounded-lg border border-slate-700 bg-[#050811] px-3 py-1.5 text-xs text-slate-100"
            />
            <select
              value={statusFilter}
              onChange={(e) => {
                setStatusFilter(e.target.value);
                setPage(1);
              }}
              className="rounded-lg border border-slate-700 bg-[#050811] px-3 py-1.5 text-xs text-slate-100"
            >
              <option value="">All Statuses</option>
              <option value="CREATED">CREATED</option>
              <option value="ACTIVE">ACTIVE</option>
              <option value="COMPLETED">COMPLETED</option>
              <option value="CANCELLED">CANCELLED</option>
              <option value="EXPIRED">EXPIRED</option>
            </select>
          </div>

          {totalPages > 1 && (
            <div className="flex items-center gap-2 text-xs">
              <button
                type="button"
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                disabled={page <= 1}
                className="rounded border border-slate-700 px-2.5 py-1 disabled:opacity-40"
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
                className="rounded border border-slate-700 px-2.5 py-1 disabled:opacity-40"
              >
                Next
              </button>
            </div>
          )}
        </div>

        {sessions.length === 0 ? (
          <p className="py-8 text-center text-xs text-slate-500">
            No testing sessions match your filter.
          </p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-800 text-slate-400">
                <tr>
                  <th className="py-2 pr-4 font-medium">Name</th>
                  <th className="py-2 pr-4 font-medium">Scope</th>
                  <th className="py-2 pr-4 font-medium">Status</th>
                  <th className="py-2 pr-4 font-medium">Created</th>
                  <th className="py-2 font-medium">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {sessions.map((s) => (
                  <tr key={s.id}>
                    <td className="py-3 pr-4 font-medium text-slate-100">{s.name}</td>
                    <td className="py-3 pr-4 font-mono text-slate-300">
                      {s.session_type}
                    </td>
                    <td className="py-3 pr-4">
                      <span className="rounded-full border border-slate-700 bg-slate-800/80 px-2.5 py-0.5 font-mono text-[11px] text-cyan-300">
                        {s.status}
                      </span>
                    </td>
                    <td className="py-3 pr-4 font-mono text-slate-400">
                      {new Date(s.created_at).toLocaleString()}
                    </td>
                    <td className="py-3 flex flex-wrap gap-2">
                      {s.status === 'CREATED' && (
                        <button
                          type="button"
                          onClick={() => void runAction(() => sessionsApi.start(s.id))}
                          className="inline-flex items-center gap-1 rounded border border-emerald-500/40 bg-emerald-500/10 px-2.5 py-1 text-[11px] text-emerald-300 hover:bg-emerald-500/20"
                        >
                          <Play className="h-3 w-3" /> Start
                        </button>
                      )}
                      {s.status === 'ACTIVE' && (
                        <button
                          type="button"
                          onClick={() => void runAction(() => sessionsApi.end(s.id))}
                          className="inline-flex items-center gap-1 rounded border border-blue-500/40 bg-blue-500/10 px-2.5 py-1 text-[11px] text-blue-300 hover:bg-blue-500/20"
                        >
                          <Square className="h-3 w-3" /> End
                        </button>
                      )}
                      {(s.status === 'CREATED' || s.status === 'ACTIVE') && (
                        <button
                          type="button"
                          onClick={() => void runAction(() => sessionsApi.cancel(s.id))}
                          className="inline-flex items-center gap-1 rounded border border-amber-500/40 bg-amber-500/10 px-2.5 py-1 text-[11px] text-amber-300 hover:bg-amber-500/20"
                        >
                          <XCircle className="h-3 w-3" /> Cancel
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={() => void runAction(() => sessionsApi.remove(s.id))}
                        className="inline-flex items-center gap-1 rounded border border-rose-500/40 bg-rose-500/10 px-2.5 py-1 text-[11px] text-rose-300 hover:bg-rose-500/20"
                      >
                        <Trash2 className="h-3 w-3" /> Delete
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}

