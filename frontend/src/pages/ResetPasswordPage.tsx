import React, { useState } from 'react';
import { Link } from 'react-router-dom';
import { api } from '../services/api';
import { Button, Card, Input } from '../components/ui/Primitives';

export function ResetPasswordPage() {
  const [email, setEmail] = useState('');
  const [token, setToken] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [step, setStep] = useState<'request' | 'confirm'>('request');
  const [msg, setMsg] = useState('');
  const [err, setErr] = useState('');
  const [loading, setLoading] = useState(false);

  const handleRequest = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr('');
    setLoading(true);
    try {
      const res = await api.requestPasswordReset(email);
      setMsg(res.message + (res.reset_token_preview ? ` Dev token: ${res.reset_token_preview}` : ''));
      if (res.reset_token_preview) setToken(res.reset_token_preview);
      setStep('confirm');
    } catch (error) {
      setErr(error instanceof Error ? error.message : 'Request failed');
    } finally {
      setLoading(false);
    }
  };

  const handleConfirm = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr('');
    setLoading(true);
    try {
      const res = await api.confirmPasswordReset({ email, reset_token: token, new_password: newPassword });
      setMsg(res.message);
    } catch (error) {
      setErr(error instanceof Error ? error.message : 'Reset failed');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-slate-50 px-4 dark:bg-navy-950">
      <Card className="w-full max-w-md p-6">
        <h1 className="text-lg font-semibold text-slate-900 dark:text-white">Reset Password</h1>
        <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
          Request a reset token and set a new password.
        </p>

        {msg && (
          <div className="mt-4 rounded-md border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-400 break-all">
            {msg}
          </div>
        )}
        {err && (
          <div className="mt-4 rounded-md border border-red-500/30 bg-red-500/10 px-3 py-2 text-xs text-red-400">
            {err}
          </div>
        )}

        {step === 'request' ? (
          <form onSubmit={handleRequest} className="mt-4 space-y-4">
            <Input
              type="email"
              required
              placeholder="Account email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
            <Button type="submit" loading={loading} className="w-full">
              Request Reset Token
            </Button>
          </form>
        ) : (
          <form onSubmit={handleConfirm} className="mt-4 space-y-4">
            <Input
              required
              placeholder="Reset token"
              value={token}
              onChange={(e) => setToken(e.target.value)}
            />
            <Input
              type="password"
              required
              minLength={8}
              placeholder="New password (min 8 chars)"
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
            />
            <Button type="submit" loading={loading} className="w-full">
              Confirm New Password
            </Button>
          </form>
        )}

        <p className="mt-4 text-center text-xs">
          <Link to="/login" className="text-blue-500 hover:underline">
            Back to Sign In
          </Link>
        </p>
      </Card>
    </div>
  );
}
