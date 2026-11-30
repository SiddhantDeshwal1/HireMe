'use client';

import { useCallback, useEffect, useState } from 'react';
import { Bell, Building2, Mail, Plus, Trash2 } from 'lucide-react';
import { usePreferences } from '@/context/PreferencesContext';
import {
  AlertChannel, AlertDestination, CompanyWatch, SavedSearch,
  confirmDestination, createAlertSearch, createAlertWatch, deleteAlertSearch,
  deleteAlertWatch, deleteDestination, fetchAlertSettings, requestDestinationVerification,
} from '@/lib/alerts';

const inputClass = 'min-h-11 w-full rounded-lg border border-input bg-card px-3 text-sm text-foreground outline-none focus-visible:ring-2 focus-visible:ring-ring';
const buttonClass = 'inline-flex min-h-11 items-center justify-center gap-2 rounded-lg bg-primary px-4 text-sm font-medium text-primary-foreground disabled:opacity-50';

export default function AlertsPage() {
  const { currentUser, isHydrated, openAuthModal } = usePreferences();
  const [searches, setSearches] = useState<SavedSearch[]>([]);
  const [watches, setWatches] = useState<CompanyWatch[]>([]);
  const [destinations, setDestinations] = useState<AlertDestination[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const [name, setName] = useState('');
  const [title, setTitle] = useState('');
  const [location, setLocation] = useState('');
  const [company, setCompany] = useState('');
  const [setup, setSetup] = useState('');
  const [channel, setChannel] = useState<AlertChannel>('none');
  const [watchName, setWatchName] = useState('');
  const [destinationChannel, setDestinationChannel] = useState<'email' | 'telegram'>('email');
  const [destinationValue, setDestinationValue] = useState('');
  const [verificationCode, setVerificationCode] = useState('');

  const reload = useCallback(async () => {
    if (!currentUser) return;
    try {
      const data = await fetchAlertSettings();
      setSearches(data.searches);
      setWatches(data.watches);
      setDestinations(data.destinations);
    } catch (error) {
      setMessage(error instanceof Error ? error.message : 'Could not load alert settings.');
    } finally { setLoading(false); }
  }, [currentUser]);

  useEffect(() => { void reload(); }, [reload]);

  async function act(action: () => Promise<unknown>, success: string) {
    setBusy(true);
    setMessage('');
    try {
      await action();
      await reload();
      setMessage(success);
      return true;
    } catch (error) {
      setMessage(error instanceof Error ? error.message : 'Could not save alert settings.');
      return false;
    } finally { setBusy(false); }
  }

  if (!isHydrated || (loading && currentUser)) return <div className="mx-auto w-full max-w-5xl p-6 text-sm text-muted-foreground">Loading alerts…</div>;
  if (!currentUser) return (
    <div className="mx-auto flex w-full max-w-3xl flex-1 flex-col items-start justify-center gap-4 px-6 py-16">
      <Bell className="size-8 text-primary" aria-hidden="true" />
      <h1 className="text-3xl font-semibold">Job alerts</h1>
      <p className="text-muted-foreground">Sign in to save role searches, watch companies, and verify where alerts should be sent.</p>
      <button className={buttonClass} onClick={openAuthModal}>Sign in</button>
    </div>
  );

  const verified = (kind: AlertChannel) => kind === 'none' || destinations.some(item => item.channel === kind && item.verified);
  return (
    <div className="mx-auto w-full max-w-5xl space-y-8 px-4 py-10 sm:px-6">
      <div>
        <div className="mb-2 flex items-center gap-2 text-primary"><Bell className="size-5" aria-hidden="true" /><span className="text-sm font-semibold uppercase tracking-wider">Job alerts</span></div>
        <h1 className="text-3xl font-semibold tracking-tight">Hear about the roles you want</h1>
        <p className="mt-2 max-w-2xl text-sm text-muted-foreground">Set a role, location, company, or work arrangement. A destination must be verified before we send alerts. We only report delivery after the provider accepts it.</p>
      </div>

      {message && <p role="status" className="rounded-lg border border-border bg-secondary px-4 py-3 text-sm">{message}</p>}

      <section className="rounded-xl border border-border bg-card p-5 sm:p-6" aria-labelledby="destination-heading">
        <div className="mb-5 flex items-center gap-2"><Mail className="size-5 text-primary" aria-hidden="true" /><h2 id="destination-heading" className="text-xl font-semibold">Delivery destinations</h2></div>
        <p className="mb-5 text-sm text-muted-foreground">Email needs a configured mail server. Telegram needs a configured bot; start the bot, then enter your numeric chat ID. A code sent to that destination proves you can receive alerts there.</p>
        <div className="grid gap-3 sm:grid-cols-[10rem_1fr_auto]">
          <label className="text-sm font-medium">Channel
            <select className={`${inputClass} mt-1`} value={destinationChannel} onChange={event => setDestinationChannel(event.target.value as 'email' | 'telegram')}><option value="email">Email</option><option value="telegram">Telegram</option></select>
          </label>
          <label className="text-sm font-medium">{destinationChannel === 'email' ? 'Email address' : 'Telegram chat ID'}
            <input className={`${inputClass} mt-1`} type={destinationChannel === 'email' ? 'email' : 'text'} value={destinationValue} onChange={event => setDestinationValue(event.target.value)} placeholder={destinationChannel === 'email' ? 'you@example.com' : '123456789'} />
          </label>
          <button className={`${buttonClass} self-end`} disabled={busy || !destinationValue.trim()} onClick={() => void act(() => requestDestinationVerification(destinationChannel, destinationValue), 'Verification code sent. Enter it below.')}>Send code</button>
        </div>
        <div className="mt-3 flex flex-wrap gap-3">
          <input aria-label="Verification code" className={`${inputClass} max-w-xs`} value={verificationCode} onChange={event => setVerificationCode(event.target.value)} placeholder="Verification code" />
          <button className={buttonClass} disabled={busy || !verificationCode.trim()} onClick={() => void act(() => confirmDestination(destinationChannel, verificationCode), 'Destination verified.')}>Verify</button>
        </div>
        <ul className="mt-5 space-y-2">
          {destinations.map(item => <li key={item.channel} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border px-3 py-2 text-sm">
            <span><strong className="capitalize">{item.channel}</strong> · {item.destination} · <span className={item.verified ? 'text-emerald-600' : 'text-amber-600'}>{item.verified ? 'Verified' : 'Awaiting code'}</span></span>
            <button className="inline-flex min-h-10 items-center gap-1 rounded-md px-2 text-destructive hover:bg-secondary" disabled={busy} onClick={() => void act(() => deleteDestination(item.channel), 'Destination removed.')}><Trash2 className="size-4" aria-hidden="true" />Remove</button>
          </li>)}
        </ul>
      </section>

      <section className="rounded-xl border border-border bg-card p-5 sm:p-6" aria-labelledby="search-heading">
        <h2 id="search-heading" className="mb-2 text-xl font-semibold">Saved role searches</h2>
        <p className="mb-5 text-sm text-muted-foreground">At least one filter is required. Jobs without a personalized score can still match your role and location filters.</p>
        <form className="space-y-4" onSubmit={async event => {
          event.preventDefault();
          const search_query = Object.fromEntries(Object.entries({ title, location, company, work_setup: setup }).filter(([, value]) => value.trim()).map(([key, value]) => [key, value.trim()]));
          if (!Object.keys(search_query).length) { setMessage('Add at least one role, location, company, or setup filter.'); return; }
          const ok = await act(() => createAlertSearch({ name: name.trim() || title.trim() || company.trim() || 'My alert', search_query, alert_channel: channel }), 'Saved search created.');
          if (ok) { setName(''); setTitle(''); setLocation(''); setCompany(''); setSetup(''); }
        }}>
          <div className="grid gap-3 sm:grid-cols-2">
            <label className="text-sm font-medium">Alert name<input className={`${inputClass} mt-1`} value={name} onChange={event => setName(event.target.value)} placeholder="Remote design roles" /></label>
            <label className="text-sm font-medium">Role title<input className={`${inputClass} mt-1`} value={title} onChange={event => setTitle(event.target.value)} placeholder="Product Designer" /></label>
            <label className="text-sm font-medium">Location<input className={`${inputClass} mt-1`} value={location} onChange={event => setLocation(event.target.value)} placeholder="India, London, or Remote" /></label>
            <label className="text-sm font-medium">Company<input className={`${inputClass} mt-1`} value={company} onChange={event => setCompany(event.target.value)} placeholder="Company name" /></label>
            <label className="text-sm font-medium">Work arrangement<select className={`${inputClass} mt-1`} value={setup} onChange={event => setSetup(event.target.value)}><option value="">Any</option><option value="remote">Remote</option><option value="hybrid">Hybrid</option><option value="on-site">On-site</option></select></label>
            <label className="text-sm font-medium">Send through<select className={`${inputClass} mt-1`} value={channel} onChange={event => setChannel(event.target.value as AlertChannel)}><option value="none">Save without sending</option><option value="email">Email</option><option value="telegram">Telegram</option></select></label>
          </div>
          {channel !== 'none' && !verified(channel) && <p className="text-sm text-amber-700">Verify your {channel} destination above before this alert can send.</p>}
          <button className={buttonClass} disabled={busy} type="submit"><Plus className="size-4" aria-hidden="true" />Save search</button>
        </form>
        <ul className="mt-6 space-y-2">{searches.map(item => <li key={item.id} className="flex flex-wrap items-start justify-between gap-3 rounded-lg border border-border px-4 py-3">
          <div><h3 className="font-medium">{item.name}</h3><p className="mt-1 text-sm text-muted-foreground">{Object.entries(item.search_query).filter(([key]) => !['candidate_timezone', 'timezone'].includes(key)).map(([key, value]) => `${key.replaceAll('_', ' ')}: ${value}`).join(' · ') || 'No matching filters'} · {item.alert_channel === 'none' ? 'No delivery' : `${item.alert_channel}${verified(item.alert_channel) ? '' : ' (verification needed)'}`}</p></div>
          <button aria-label={`Delete ${item.name}`} className="inline-flex min-h-10 items-center gap-1 rounded-md px-2 text-destructive hover:bg-secondary" disabled={busy} onClick={() => void act(() => deleteAlertSearch(item.id), 'Saved search removed.')}><Trash2 className="size-4" aria-hidden="true" />Remove</button>
        </li>)}</ul>
      </section>

      <section className="rounded-xl border border-border bg-card p-5 sm:p-6" aria-labelledby="watch-heading">
        <div className="mb-2 flex items-center gap-2"><Building2 className="size-5 text-primary" aria-hidden="true" /><h2 id="watch-heading" className="text-xl font-semibold">Company watches</h2></div>
        <p className="mb-4 text-sm text-muted-foreground">New roles from watched companies use your verified email first, then Telegram.</p>
        <form className="flex flex-wrap gap-3" onSubmit={async event => { event.preventDefault(); if (await act(() => createAlertWatch(watchName.trim()), 'Company watch added.')) setWatchName(''); }}>
          <input aria-label="Company to watch" className={`${inputClass} max-w-sm`} value={watchName} onChange={event => setWatchName(event.target.value)} placeholder="Company name" required />
          <button className={buttonClass} disabled={busy || !watchName.trim()} type="submit"><Plus className="size-4" aria-hidden="true" />Watch company</button>
        </form>
        <ul className="mt-5 space-y-2">{watches.map(item => <li key={item.id} className="flex items-center justify-between gap-3 rounded-lg border border-border px-4 py-2 text-sm"><span>{item.company_name}</span><button aria-label={`Stop watching ${item.company_name}`} className="inline-flex min-h-10 items-center gap-1 rounded-md px-2 text-destructive hover:bg-secondary" disabled={busy} onClick={() => void act(() => deleteAlertWatch(item.id), 'Company watch removed.')}><Trash2 className="size-4" aria-hidden="true" />Remove</button></li>)}</ul>
      </section>
    </div>
  );
}
