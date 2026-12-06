import React, { useState } from 'react';
import { KeyRound, Save, UserCheck } from 'lucide-react';
import { api } from '../services/api';
import { useAuthStore } from '../stores/authStore';
import { Badge, Button, Card, Input } from '../components/ui/Primitives';

export function ProfileSettingsPage() {
  const { user, setUser } = useAuthStore();
  const [fullName, setFullName] = useState(user?.full_name || '');
  const [githubUsername, setGithubUsername] = useState(user?.github_username || '');
  const [githubToken, setGithubToken] = useState('');
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setMessage('');
    setError('');
    try {
      const updated = await api.updateProfile({
        full_name: fullName,
        github_username: githubUsername,
        ...(githubToken.trim() ? { github_token: githubToken.trim() } : {}),
      });
      setUser(updated);
      setGithubToken('');
      setMessage('Profile updated. Sensitive tokens are encrypted at rest and never exposed.');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to update profile');
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="mx-auto max-w-2xl space-y-6">
      <div>
        <h1 className="text-xl font-semibold text-slate-900 dark:text-white">Profile & Integrations</h1>
        <p className="text-xs text-slate-500 dark:text-slate-400">
          Manage your developer profile and encrypted GitHub fine-grained access token for private repositories.
        </p>
      </div>

      <Card className="p-6">
        <div className="mb-4 flex items-center justify-between">
          <div className="flex items-center gap-2 text-sm font-medium">
            <UserCheck className="h-4 w-4 text-blue-500" />
            <span>Account Details</span>
          </div>
          <Badge tone={user?.has_github_token ? 'success' : 'neutral'}>
            {user?.has_github_token ? 'GitHub Token Stored (Encrypted)' : 'No Saved GitHub Token'}
          </Badge>
        </div>

        {message && (
          <div className="mb-4 rounded-md border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-400">
            {message}
          </div>
        )}
        {error && (
          <div className="mb-4 rounded-md border border-red-500/30 bg-red-500/10 px-3 py-2 text-xs text-red-400">
            {error}
          </div>
        )}

        <form onSubmit={handleSave} className="space-y-4">
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-300">Email</label>
            <Input value={user?.email || ''} disabled />
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-300">Full Name</label>
            <Input value={fullName} onChange={(e) => setFullName(e.target.value)} required />
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-300">GitHub Username</label>
            <Input
              placeholder="octocat"
              value={githubUsername}
              onChange={(e) => setGithubUsername(e.target.value)}
            />
          </div>
          <div>
            <label className="mb-1 flex items-center gap-1.5 text-xs font-medium text-slate-600 dark:text-slate-300">
              <KeyRound className="h-3.5 w-3.5" />
              GitHub Fine-Grained Personal Access Token (optional)
            </label>
            <Input
              type="password"
              placeholder="github_pat_... (leave blank to keep existing)"
              value={githubToken}
              onChange={(e) => setGithubToken(e.target.value)}
            />
            <p className="mt-1 text-[11px] text-slate-400">
              Tokens are encrypted with Fernet before persistence and never returned in API responses or logs.
            </p>
          </div>
          <Button type="submit" loading={saving}>
            <Save className="h-4 w-4" />
            Save Profile
          </Button>
        </form>
      </Card>
    </div>
  );
}
