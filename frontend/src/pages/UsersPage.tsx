import { useCallback, useEffect, useState } from 'react';

import { usersApi, type AuthUser } from '@/services/platformService';

export function UsersPage() {
  const [users, setUsers] = useState<AuthUser[]>([]);
  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const res = await usersApi.list({
        search: search.trim() || undefined,
        status: statusFilter || undefined,
      });
      setUsers(res.items);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load users.');
    }
  }, [search, statusFilter]);

  useEffect(() => {
    void load();
  }, [load]);

  const runAction = async (fn: () => Promise<unknown>) => {
    setError(null);
    try {
      await fn();
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Operation failed.');
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <p className="text-xs font-mono uppercase tracking-[0.2em] text-cyan-400">
          RBAC Administration
        </p>
        <h1 className="text-2xl font-semibold text-slate-100">User Management</h1>
      </div>

      {error && (
        <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-4 py-3 text-xs text-rose-200">
          {error}
        </div>
      )}

      <div className="rounded-xl border border-slate-800 bg-[#0B1326] p-5">
        <div className="mb-4 flex flex-wrap gap-2">
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search username or email..."
            className="rounded-lg border border-slate-700 bg-[#050811] px-3 py-1.5 text-xs text-slate-100"
          />
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="rounded-lg border border-slate-700 bg-[#050811] px-3 py-1.5 text-xs text-slate-100"
          >
            <option value="">All Statuses</option>
            <option value="active">active</option>
            <option value="inactive">inactive</option>
            <option value="suspended">suspended</option>
            <option value="pending_verification">pending_verification</option>
          </select>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-800 text-slate-400">
              <tr>
                <th className="py-2 pr-4 font-medium">User</th>
                <th className="py-2 pr-4 font-medium">Email</th>
                <th className="py-2 pr-4 font-medium">Roles</th>
                <th className="py-2 pr-4 font-medium">Status</th>
                <th className="py-2 font-medium">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {users.map((u) => {
                const hasAdmin = u.roles.includes('ADMIN');
                return (
                  <tr key={u.id}>
                    <td className="py-3 pr-4 font-medium text-slate-100">
                      {u.username}
                    </td>
                    <td className="py-3 pr-4 text-slate-300">{u.email}</td>
                    <td className="py-3 pr-4 font-mono text-cyan-300">
                      {u.roles.join(', ')}
                    </td>
                    <td className="py-3 pr-4 font-mono">{u.status}</td>
                    <td className="py-3 flex flex-wrap gap-2">
                      {u.is_active ? (
                        <button
                          type="button"
                          onClick={() => void runAction(() => usersApi.deactivate(u.id))}
                          className="rounded border border-rose-500/40 bg-rose-500/10 px-2.5 py-1 text-[11px] text-rose-300"
                        >
                          Deactivate
                        </button>
                      ) : (
                        <button
                          type="button"
                          onClick={() => void runAction(() => usersApi.activate(u.id))}
                          className="rounded border border-emerald-500/40 bg-emerald-500/10 px-2.5 py-1 text-[11px] text-emerald-300"
                        >
                          Activate
                        </button>
                      )}
                      {hasAdmin ? (
                        <button
                          type="button"
                          onClick={() =>
                            void runAction(() => usersApi.removeRole(u.id, 'ADMIN'))
                          }
                          className="rounded border border-amber-500/40 bg-amber-500/10 px-2.5 py-1 text-[11px] text-amber-300"
                        >
                          Revoke ADMIN
                        </button>
                      ) : (
                        <button
                          type="button"
                          onClick={() =>
                            void runAction(() => usersApi.assignRole(u.id, 'ADMIN'))
                          }
                          className="rounded border border-blue-500/40 bg-blue-500/10 px-2.5 py-1 text-[11px] text-blue-300"
                        >
                          Grant ADMIN
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={() =>
                          void runAction(() => usersApi.revokeSessions(u.id))
                        }
                        className="rounded border border-slate-700 bg-slate-800 px-2.5 py-1 text-[11px] text-slate-300"
                      >
                        Revoke Sessions
                      </button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}

