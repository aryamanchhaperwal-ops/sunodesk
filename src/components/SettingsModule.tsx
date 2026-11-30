import { useState } from 'react';
import {
  CheckCircle2,
  Database,
  LogIn,
  LogOut,
  RotateCcw,
  Save,
  ShieldCheck,
  Sparkles,
} from 'lucide-react';
import { ModelManagerPanel } from '@/components/ModelManagerPanel';
import { isSupabaseConfigured, supabase } from '@/lib/supabase';
import type { StorageMode } from '@/services/dataService';
import type { Business, BusinessSnapshot, VoiceLanguage } from '@/types/domain';

interface SettingsModuleProps {
  snapshot: BusinessSnapshot;
  mode: StorageMode;
  userEmail?: string | null;
  language: VoiceLanguage;
  onLanguageChange: (lang: VoiceLanguage) => void;
  onUpdateBusiness: (updates: Partial<Business>) => Promise<void>;
  onResetDemo: () => void;
  onSeedSupabaseDemo: () => Promise<void>;
  onAuthChanged: () => Promise<void>;
  onRefreshHealth?: () => Promise<void>;
  onNotify?: (type: 'success' | 'error' | 'info', title: string, message?: string) => void;
}

export function SettingsModule({
  snapshot,
  mode,
  userEmail,
  language,
  onLanguageChange,
  onUpdateBusiness,
  onResetDemo,
  onSeedSupabaseDemo,
  onAuthChanged,
  onRefreshHealth,
  onNotify,
}: SettingsModuleProps) {
  const [name, setName] = useState(snapshot.business.name);
  const [category, setCategory] = useState(snapshot.business.category);
  const [phone, setPhone] = useState(snapshot.business.phone || '');
  const [address, setAddress] = useState(snapshot.business.address || '');
  const [gstin, setGstin] = useState(snapshot.business.gstin || '');
  const [saving, setSaving] = useState(false);

  // Supabase Auth form
  const [authEmail, setAuthEmail] = useState('');
  const [authPassword, setAuthPassword] = useState('');
  const [authMode, setAuthMode] = useState<'signin' | 'signup'>('signin');
  const [authMessage, setAuthMessage] = useState<string | null>(null);
  const [authLoading, setAuthLoading] = useState(false);
  const [confirmReset, setConfirmReset] = useState(false);

  async function handleSaveBusiness(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    try {
      await onUpdateBusiness({ name, category, phone, address, gstin });
    } finally {
      setSaving(false);
    }
  }

  async function handleAuth(e: React.FormEvent) {
    e.preventDefault();
    if (!supabase) return;
    setAuthLoading(true);
    setAuthMessage(null);
    try {
      if (authMode === 'signup') {
        const { error } = await supabase.auth.signUp({
          email: authEmail,
          password: authPassword,
        });
        if (error) throw error;
        setAuthMessage('Account created! Check your email for confirmation or sign in.');
      } else {
        const { error } = await supabase.auth.signInWithPassword({
          email: authEmail,
          password: authPassword,
        });
        if (error) throw error;
        await onAuthChanged();
      }
    } catch (err) {
      setAuthMessage(err instanceof Error ? err.message : 'Authentication failed.');
    } finally {
      setAuthLoading(false);
    }
  }

  async function handleSignOut() {
    if (!supabase) return;
    await supabase.auth.signOut();
    await onAuthChanged();
  }

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-xl font-bold text-[#0B162C]">Settings & Backend Configuration</h2>
        <p className="text-xs text-slate-500">
          Manage your business profile, voice recognition language, and Supabase authentication
        </p>
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        {/* Business Profile */}
        <form
          onSubmit={handleSaveBusiness}
          className="space-y-4 rounded-2xl border border-slate-200/80 bg-white p-6 shadow-xs"
        >
          <h3 className="text-base font-bold text-[#0B162C]">Business Profile</h3>

          <div>
            <label className="mb-1 block text-xs font-semibold text-slate-600">
              Business Name
            </label>
            <input
              type="text"
              required
              value={name}
              onChange={(e) => setName(e.target.value)}
              className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm"
            />
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="mb-1 block text-xs font-semibold text-slate-600">Category</label>
              <input
                type="text"
                value={category}
                onChange={(e) => setCategory(e.target.value)}
                className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-semibold text-slate-600">Phone</label>
              <input
                type="text"
                value={phone}
                onChange={(e) => setPhone(e.target.value)}
                className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm"
              />
            </div>
          </div>

          <div>
            <label className="mb-1 block text-xs font-semibold text-slate-600">Address</label>
            <input
              type="text"
              value={address}
              onChange={(e) => setAddress(e.target.value)}
              className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm"
            />
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="mb-1 block text-xs font-semibold text-slate-600">
                GSTIN (Optional)
              </label>
              <input
                type="text"
                value={gstin}
                onChange={(e) => setGstin(e.target.value)}
                className="w-full rounded-xl border border-slate-200 px-3 py-2 font-mono text-sm"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-semibold text-slate-600">
                Default Voice Language
              </label>
              <select
                value={language}
                onChange={(e) => onLanguageChange(e.target.value as VoiceLanguage)}
                className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm"
              >
                <option value="en">English (Default)</option>
                <option value="hi">हिंदी (Hindi)</option>
                <option value="auto">Automatic Language Detection</option>
              </select>
            </div>
          </div>

          <button
            type="submit"
            disabled={saving}
            className="inline-flex items-center gap-2 rounded-xl bg-[#0B162C] px-4 py-2.5 text-xs font-semibold text-white hover:bg-[#122240]"
          >
            <Save className="h-4 w-4" />
            <span>{saving ? 'Saving...' : 'Save Business Profile'}</span>
          </button>
        </form>

        {/* Supabase Auth & Demo Management */}
        <div className="space-y-5 rounded-2xl border border-slate-200/80 bg-white p-6 shadow-xs">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Database className="h-5 w-5 text-blue-600" />
              <h3 className="text-base font-bold text-[#0B162C]">Supabase & Data Persistence</h3>
            </div>
            <span
              className={`rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${
                mode === 'supabase'
                  ? 'bg-emerald-100 text-emerald-700'
                  : 'bg-amber-100 text-amber-800'
              }`}
            >
              {mode === 'supabase' ? 'Live Supabase' : 'Local Demo Mode'}
            </span>
          </div>

          {!isSupabaseConfigured ? (
            <div className="rounded-xl border border-slate-200 bg-slate-50 p-4 text-xs leading-relaxed text-slate-600">
              <p className="font-semibold text-slate-900">
                Supabase environment variables are not configured yet.
              </p>
              <p className="mt-1">
                SunoDesk is running in <strong>Local Demo Persistence Mode</strong>. To enable live
                multi-device PostgreSQL sync and Row-Level Security, set{' '}
                <code className="rounded bg-slate-200 px-1 py-0.5 font-mono">VITE_SUPABASE_URL</code>{' '}
                and{' '}
                <code className="rounded bg-slate-200 px-1 py-0.5 font-mono">
                  VITE_SUPABASE_ANON_KEY
                </code>{' '}
                in <code className="rounded bg-slate-200 px-1 py-0.5 font-mono">.env</code> and run{' '}
                <code className="rounded bg-slate-200 px-1 py-0.5 font-mono">
                  supabase/migrations/001_initial_schema.sql
                </code>
                .
              </p>
            </div>
          ) : mode === 'supabase' && userEmail ? (
            <div className="space-y-3 rounded-xl border border-emerald-200 bg-emerald-50/60 p-4 text-xs">
              <div className="flex items-center gap-2 font-semibold text-emerald-800">
                <CheckCircle2 className="h-4 w-4" />
                <span>Authenticated as {userEmail}</span>
              </div>
              <div className="flex flex-wrap gap-2">
                <button
                  type="button"
                  onClick={() => void onSeedSupabaseDemo()}
                  className="inline-flex items-center gap-1.5 rounded-xl bg-blue-600 px-3 py-2 font-semibold text-white hover:bg-blue-700"
                >
                  <Sparkles className="h-3.5 w-3.5" />
                  Load Sample Indian Retail Data
                </button>
                <button
                  type="button"
                  onClick={() => void handleSignOut()}
                  className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 bg-white px-3 py-2 font-semibold text-slate-700 hover:bg-slate-50"
                >
                  <LogOut className="h-3.5 w-3.5" />
                  Sign Out
                </button>
              </div>
            </div>
          ) : (
            <form onSubmit={handleAuth} className="space-y-3 rounded-xl border border-slate-200 p-4">
              <div className="flex items-center justify-between">
                <span className="flex items-center gap-1.5 text-xs font-bold text-slate-800">
                  <ShieldCheck className="h-4 w-4 text-blue-600" />
                  {authMode === 'signin' ? 'Sign In to Supabase' : 'Create Supabase Account'}
                </span>
                <button
                  type="button"
                  onClick={() => setAuthMode(authMode === 'signin' ? 'signup' : 'signin')}
                  className="text-xs font-semibold text-blue-600 hover:underline"
                >
                  {authMode === 'signin' ? 'Need an account?' : 'Have an account?'}
                </button>
              </div>

              {authMessage && (
                <p className="rounded-lg bg-blue-50 px-3 py-2 text-xs text-blue-800">
                  {authMessage}
                </p>
              )}

              <input
                type="email"
                required
                placeholder="Email address"
                value={authEmail}
                onChange={(e) => setAuthEmail(e.target.value)}
                className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm"
              />
              <input
                type="password"
                required
                minLength={6}
                placeholder="Password (min 6 chars)"
                value={authPassword}
                onChange={(e) => setAuthPassword(e.target.value)}
                className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm"
              />
              <button
                type="submit"
                disabled={authLoading}
                className="inline-flex items-center gap-1.5 rounded-xl bg-blue-600 px-4 py-2 text-xs font-semibold text-white hover:bg-blue-700"
              >
                <LogIn className="h-3.5 w-3.5" />
                <span>
                  {authLoading
                    ? 'Processing...'
                    : authMode === 'signin'
                      ? 'Sign In'
                      : 'Sign Up'}
                </span>
              </button>
            </form>
          )}

          {(mode === 'demo' || mode === 'local-sqlite') && (
            <div className="border-t border-slate-100 pt-4">
              <p className="text-xs font-semibold text-slate-700">
                {mode === 'local-sqlite' ? 'SQLite Database Reset' : 'Demo Dataset Controls'}
              </p>
              <p className="mt-0.5 text-xs text-slate-500">
                Reset local storage back to the initial Sharma Kirana & General Store dataset.
              </p>
              {!confirmReset ? (
                <button
                  type="button"
                  onClick={() => setConfirmReset(true)}
                  className="mt-3 inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-100"
                >
                  <RotateCcw className="h-3.5 w-3.5" />
                  <span>Reset Demo Data</span>
                </button>
              ) : (
                <div className="mt-3 flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => {
                      onResetDemo();
                      setConfirmReset(false);
                    }}
                    className="rounded-xl bg-rose-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-rose-700"
                  >
                    Confirm Reset
                  </button>
                  <button
                    type="button"
                    onClick={() => setConfirmReset(false)}
                    className="rounded-xl border border-slate-200 px-3 py-2 text-xs font-semibold text-slate-600"
                  >
                    Cancel
                  </button>
                </div>
              )}
            </div>
          )}
        </div>
      </div>

      <ModelManagerPanel onStatusUpdated={onRefreshHealth} onNotify={onNotify} />
    </div>
  );
}
