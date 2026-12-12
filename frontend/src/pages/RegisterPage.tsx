import { useState, type FormEvent } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { ArrowLeft, UserPlus } from 'lucide-react';

import { NextraceLogo } from '@/components/common/NextraceLogo';
import { useAuth } from '@/contexts/AuthContext';
import { APP_ROUTES } from '@/routes';

export function RegisterPage() {
  const { register } = useAuth();
  const navigate = useNavigate();

  const [username, setUsername] = useState('');
  const [email, setEmail] = useState('');
  const [fullName, setFullName] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setIsSubmitting(true);
    try {
      await register({
        username: username.trim(),
        email: email.trim(),
        full_name: fullName.trim() || undefined,
        password,
      });
      navigate(APP_ROUTES.LOGIN, { replace: true });
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Registration failed.');
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div className="cyber-grid-bg flex min-h-screen items-center justify-center px-4 py-12 text-slate-100">
      <div className="cyber-card w-full max-w-md rounded-2xl border border-blue-500/25 p-8">
        <div className="flex items-center justify-between gap-2">
          <NextraceLogo size="md" subtitle="Create Account" />
          <Link
            to={APP_ROUTES.ROOT}
            className="inline-flex items-center gap-1 text-xs text-slate-400 hover:text-cyan-300"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            Diagnostics
          </Link>
        </div>

        <h1 className="mt-6 text-xl font-semibold text-slate-100">
          Register Standard Account
        </h1>

        {error && (
          <div className="mt-4 rounded-lg border border-rose-500/40 bg-rose-500/10 px-4 py-2.5 text-xs text-rose-200">
            {error}
          </div>
        )}

        <form onSubmit={(e) => void handleSubmit(e)} className="mt-6 space-y-4">
          <div>
            <label className="mb-1.5 block text-xs font-medium text-slate-300">
              Username
            </label>
            <input
              type="text"
              required
              minLength={3}
              maxLength={50}
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              placeholder="alice_sec"
              className="w-full rounded-lg border border-slate-700 bg-[#050811] px-3.5 py-2.5 text-sm text-slate-100 focus:border-cyan-500 focus:outline-none"
            />
          </div>

          <div>
            <label className="mb-1.5 block text-xs font-medium text-slate-300">
              Email Address
            </label>
            <input
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="alice@example.com"
              className="w-full rounded-lg border border-slate-700 bg-[#050811] px-3.5 py-2.5 text-sm text-slate-100 focus:border-cyan-500 focus:outline-none"
            />
          </div>

          <div>
            <label className="mb-1.5 block text-xs font-medium text-slate-300">
              Full Name (optional)
            </label>
            <input
              type="text"
              maxLength={120}
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              placeholder="Alice Security"
              className="w-full rounded-lg border border-slate-700 bg-[#050811] px-3.5 py-2.5 text-sm text-slate-100 focus:border-cyan-500 focus:outline-none"
            />
          </div>

          <div>
            <label className="mb-1.5 block text-xs font-medium text-slate-300">
              Password (min 12 chars, upper/lower/digit/special)
            </label>
            <input
              type="password"
              required
              minLength={12}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Strong!Pass#2026"
              className="w-full rounded-lg border border-slate-700 bg-[#050811] px-3.5 py-2.5 text-sm text-slate-100 focus:border-cyan-500 focus:outline-none"
            />
          </div>

          <button
            type="submit"
            disabled={isSubmitting}
            className="flex w-full items-center justify-center gap-2 rounded-lg bg-gradient-to-r from-cyan-500 to-blue-500 px-4 py-2.5 text-sm font-semibold text-slate-950 transition hover:from-cyan-400 hover:to-blue-400 disabled:opacity-50"
          >
            <UserPlus className="h-4 w-4" />
            {isSubmitting ? 'Creating Account...' : 'Register'}
          </button>
        </form>

        <p className="mt-6 text-center text-xs text-slate-400">
          Already registered?{' '}
          <Link to={APP_ROUTES.LOGIN} className="text-cyan-400 hover:underline">
            Sign in here
          </Link>
        </p>
      </div>
    </div>
  );
}
