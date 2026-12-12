import { useState, type FormEvent } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { ArrowLeft, Lock } from 'lucide-react';

import { NextraceLogo } from '@/components/common/NextraceLogo';
import { useAuth } from '@/contexts/AuthContext';
import { APP_ROUTES } from '@/routes';

export function LoginPage() {
  const { login } = useAuth();
  const navigate = useNavigate();

  const [identifier, setIdentifier] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setIsSubmitting(true);
    try {
      await login(identifier.trim(), password);
      navigate(APP_ROUTES.DASHBOARD, { replace: true });
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to sign in.');
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div className="cyber-grid-bg flex min-h-screen items-center justify-center px-4 py-12 text-slate-100">
      <div className="cyber-card w-full max-w-md rounded-2xl border border-cyan-500/25 p-8">
        <div className="flex items-center justify-between gap-2">
          <NextraceLogo size="md" subtitle="Operator Access" />
          <Link
            to={APP_ROUTES.ROOT}
            className="inline-flex items-center gap-1 text-xs text-slate-400 hover:text-cyan-300"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            Diagnostics
          </Link>
        </div>

        <h1 className="mt-6 text-xl font-semibold text-slate-100">
          Sign in to Platform
        </h1>
        <p className="mt-1.5 text-xs leading-relaxed text-slate-400">
          Access tokens remain strictly in browser memory alongside HttpOnly
          refresh cookies with CSRF verification.
        </p>

        {error && (
          <div className="mt-4 rounded-lg border border-rose-500/40 bg-rose-500/10 px-4 py-2.5 text-xs text-rose-200">
            {error}
          </div>
        )}

        <form onSubmit={(e) => void handleSubmit(e)} className="mt-6 space-y-4">
          <div>
            <label className="mb-1.5 block text-xs font-medium text-slate-300">
              Username or Email
            </label>
            <input
              type="text"
              required
              value={identifier}
              onChange={(e) => setIdentifier(e.target.value)}
              placeholder="alice@example.com"
              className="w-full rounded-lg border border-slate-700 bg-[#050811] px-3.5 py-2.5 text-sm text-slate-100 placeholder-slate-500 focus:border-cyan-500 focus:outline-none"
            />
          </div>

          <div>
            <label className="mb-1.5 block text-xs font-medium text-slate-300">
              Password
            </label>
            <input
              type="password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="••••••••••••"
              className="w-full rounded-lg border border-slate-700 bg-[#050811] px-3.5 py-2.5 text-sm text-slate-100 placeholder-slate-500 focus:border-cyan-500 focus:outline-none"
            />
          </div>

          <button
            type="submit"
            disabled={isSubmitting}
            className="flex w-full items-center justify-center gap-2 rounded-lg bg-gradient-to-r from-cyan-500 to-blue-500 px-4 py-2.5 text-sm font-semibold text-slate-950 transition hover:from-cyan-400 hover:to-blue-400 disabled:opacity-50"
          >
            <Lock className="h-4 w-4" />
            {isSubmitting ? 'Authenticating...' : 'Sign In'}
          </button>
        </form>

        <p className="mt-6 text-center text-xs text-slate-400">
          Need an account?{' '}
          <Link to={APP_ROUTES.REGISTER} className="text-cyan-400 hover:underline">
            Create standard user account
          </Link>
        </p>
      </div>
    </div>
  );
}
