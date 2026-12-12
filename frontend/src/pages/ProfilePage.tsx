import { useState, type FormEvent } from 'react';

import { useAuth } from '@/contexts/AuthContext';
import { authApi, usersApi } from '@/services/platformService';

export function ProfilePage() {
  const { user, setUser, logout } = useAuth();
  const [fullName, setFullName] = useState(user?.full_name ?? '');
  const [username, setUsername] = useState(user?.username ?? '');
  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const handleProfileSave = async (e: FormEvent) => {
    e.preventDefault();
    setMessage(null);
    setError(null);
    try {
      const updated = await usersApi.updateMe({
        full_name: fullName.trim() || null,
        username: username.trim(),
      });
      setUser(updated);
      setMessage('Profile updated successfully.');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to update profile.');
    }
  };

  const handlePasswordChange = async (e: FormEvent) => {
    e.preventDefault();
    setMessage(null);
    setError(null);
    try {
      const res = await authApi.changePassword({
        current_password: currentPassword,
        new_password: newPassword,
      });
      setMessage(res.message);
      setCurrentPassword('');
      setNewPassword('');
      await logout(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to change password.');
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <p className="text-xs font-mono uppercase tracking-[0.2em] text-cyan-400">
          Account Settings
        </p>
        <h1 className="text-2xl font-semibold text-slate-100">
          Profile &amp; Security
        </h1>
      </div>

      {message && (
        <div className="rounded-lg border border-emerald-500/40 bg-emerald-500/10 px-4 py-3 text-xs text-emerald-200">
          {message}
        </div>
      )}
      {error && (
        <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-4 py-3 text-xs text-rose-200">
          {error}
        </div>
      )}

      <div className="grid gap-6 lg:grid-cols-2">
        <form
          onSubmit={(e) => void handleProfileSave(e)}
          className="rounded-xl border border-slate-800 bg-[#0B1326] p-6 space-y-4"
        >
          <h2 className="text-sm font-semibold text-slate-100">
            Profile Information
          </h2>
          <div>
            <label className="mb-1 block text-xs text-slate-400">Username</label>
            <input
              type="text"
              required
              minLength={3}
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              className="w-full rounded-lg border border-slate-700 bg-[#050811] px-3 py-2 text-xs text-slate-100"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs text-slate-400">Full Name</label>
            <input
              type="text"
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              className="w-full rounded-lg border border-slate-700 bg-[#050811] px-3 py-2 text-xs text-slate-100"
            />
          </div>
          <button
            type="submit"
            className="rounded-lg bg-cyan-500 px-4 py-2 text-xs font-semibold text-slate-950 hover:bg-cyan-400"
          >
            Save Profile
          </button>
        </form>

        <form
          onSubmit={(e) => void handlePasswordChange(e)}
          className="rounded-xl border border-slate-800 bg-[#0B1326] p-6 space-y-4"
        >
          <h2 className="text-sm font-semibold text-slate-100">
            Change Password
          </h2>
          <div>
            <label className="mb-1 block text-xs text-slate-400">
              Current Password
            </label>
            <input
              type="password"
              required
              value={currentPassword}
              onChange={(e) => setCurrentPassword(e.target.value)}
              className="w-full rounded-lg border border-slate-700 bg-[#050811] px-3 py-2 text-xs text-slate-100"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs text-slate-400">
              New Strong Password
            </label>
            <input
              type="password"
              required
              minLength={12}
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
              className="w-full rounded-lg border border-slate-700 bg-[#050811] px-3 py-2 text-xs text-slate-100"
            />
          </div>
          <button
            type="submit"
            className="rounded-lg bg-blue-500 px-4 py-2 text-xs font-semibold text-white hover:bg-blue-400"
          >
            Update Password &amp; Revoke Sessions
          </button>
        </form>
      </div>
    </div>
  );
}

