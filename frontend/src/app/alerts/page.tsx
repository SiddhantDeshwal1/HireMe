'use client';

import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import {
  Bell,
  Building2,
  CheckCircle2,
  Clock,
  Mail,
  MessageSquare,
  Plus,
  Search,
  Send,
  Trash2,
} from 'lucide-react';
import { usePreferences } from '@/context/PreferencesContext';
import { Button } from '@/components/ui/button';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import {
  type AlertChannel,
  type AlertContactSettings,
  type AlertDestination,
  type AlertProviderStatus,
  type CompanyWatch,
  type SavedSearch,
  confirmDestination,
  createAlertSearch,
  createAlertWatch,
  deleteAlertSearch,
  deleteAlertWatch,
  deleteDestination,
  fetchAlertSettings,
  requestDestinationVerification,
  saveAlertContactSettings,
  sendTestAlertEmail,
} from '@/lib/alerts';

const inputClass =
  'min-h-11 w-full rounded-lg border border-input bg-background px-3 text-sm text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring';

function DestinationCard({
  channel,
  title,
  icon,
  placeholder,
  helperText,
  savedValue,
  destination,
  busy,
  providerConfigured = true,
  unconfiguredHint,
  onSaveContact,
  onSendCode,
  onConfirmCode,
  onDeleteDestination,
  onSendTestEmail,
}: {
  channel: 'email' | 'telegram';
  title: string;
  icon: React.ReactNode;
  placeholder: string;
  helperText: string;
  savedValue: string;
  destination: AlertDestination | undefined;
  busy: boolean;
  providerConfigured?: boolean;
  unconfiguredHint?: string;
  onSaveContact: (value: string, sendCode: boolean) => Promise<void>;
  onSendCode: (value: string) => Promise<void>;
  onConfirmCode: (code: string) => Promise<boolean>;
  onDeleteDestination: () => Promise<unknown>;
  onSendTestEmail?: () => Promise<unknown>;
}) {
  const [draftValue, setDraftValue] = useState('');
  const [code, setCode] = useState('');
  const [codeRequested, setCodeRequested] = useState(false);

  const configuredValue = destination?.destination || savedValue;
  const hasConfiguredValue = Boolean(configuredValue.trim());
  const isVerified = Boolean(destination?.verified);
  const showCodeBox = hasConfiguredValue && !isVerified && (Boolean(destination) || codeRequested);

  return (
    <article className="flex flex-col justify-between rounded-xl border border-border bg-card p-5 space-y-4">
      <div className="space-y-3">
        <div className="flex items-start justify-between gap-2">
          <div className="flex items-center gap-2.5">
            <div className="flex size-9 shrink-0 items-center justify-center rounded-lg border border-primary/20 bg-primary/10 text-primary">
              {icon}
            </div>
            <div>
              <h3 className="text-base font-semibold text-foreground">{title}</h3>
              <p className="text-xs text-muted-foreground">{helperText}</p>
            </div>
          </div>

          {hasConfiguredValue && (
            isVerified ? (
              <span className="inline-flex shrink-0 items-center gap-1 rounded-full bg-emerald-500/10 px-2.5 py-0.5 text-xs font-medium text-emerald-700 dark:text-emerald-400">
                <CheckCircle2 className="size-3.5" />
                Verified
              </span>
            ) : (
              <span className="inline-flex shrink-0 items-center gap-1 rounded-full bg-amber-500/10 px-2.5 py-0.5 text-xs font-medium text-amber-700 dark:text-amber-400">
                <Clock className="size-3.5" />
                Unverified
              </span>
            )
          )}
        </div>

        {!providerConfigured && unconfiguredHint && (
          <p className="rounded-lg border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-xs text-amber-800 dark:text-amber-300">
            {unconfiguredHint}
          </p>
        )}

        {hasConfiguredValue ? (
          <div className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border bg-muted/40 px-3.5 py-2.5 text-sm">
              <span className="truncate font-medium text-foreground">{configuredValue}</span>
              <Link
                href="/profile"
                className="shrink-0 text-xs font-medium text-primary hover:underline underline-offset-4"
              >
                Edit in Settings
              </Link>
            </div>

            {!isVerified && (
              <div className="space-y-2.5">
                <div className="flex flex-wrap items-center gap-2">
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    disabled={busy}
                    onClick={async () => {
                      await onSendCode(configuredValue);
                      setCodeRequested(true);
                    }}
                    className="gap-1.5 text-xs"
                  >
                    <Send className="size-3.5" />
                    {destination ? 'Resend verification code' : 'Send verification code'}
                  </Button>
                </div>

                {showCodeBox && (
                  <form
                    onSubmit={async (e) => {
                      e.preventDefault();
                      if (!code.trim()) return;
                      const ok = await onConfirmCode(code.trim());
                      if (ok) {
                        setCode('');
                        setCodeRequested(false);
                      }
                    }}
                    className="flex flex-wrap gap-2"
                  >
                    <input
                      aria-label={`${title} verification code`}
                      className={`${inputClass} min-h-10 max-w-48 flex-1`}
                      value={code}
                      onChange={(e) => setCode(e.target.value)}
                      placeholder="Enter verification code"
                    />
                    <Button type="submit" size="sm" disabled={busy || !code.trim()}>
                      Verify
                    </Button>
                  </form>
                )}
              </div>
            )}
          </div>
        ) : (
          <form
            onSubmit={async (e) => {
              e.preventDefault();
              if (!draftValue.trim()) return;
              await onSaveContact(draftValue.trim(), true);
              setCodeRequested(true);
            }}
            className="space-y-2.5"
          >
            <label htmlFor={`alert-setup-${channel}`} className="block text-xs font-medium text-foreground">
              {channel === 'email' ? 'Email address' : 'Telegram chat ID'}
            </label>
            <input
              id={`alert-setup-${channel}`}
              type={channel === 'email' ? 'email' : 'text'}
              className={inputClass}
              value={draftValue}
              onChange={(e) => setDraftValue(e.target.value)}
              placeholder={placeholder}
            />
            <div className="flex flex-wrap gap-2">
              <Button
                type="button"
                variant="outline"
                size="sm"
                disabled={busy || !draftValue.trim()}
                onClick={() => void onSaveContact(draftValue.trim(), false)}
              >
                Save to Settings
              </Button>
              <Button type="submit" size="sm" disabled={busy || !draftValue.trim()} className="gap-1.5">
                <Send className="size-3.5" />
                Save &amp; send code
              </Button>
            </div>
          </form>
        )}
      </div>

      {destination && (
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border/70 pt-3">
          {isVerified && providerConfigured && onSendTestEmail ? (
            <Button
              type="button"
              size="sm"
              variant="outline"
              disabled={busy}
              onClick={() => void onSendTestEmail()}
              className="gap-1.5 text-xs"
            >
              <Send className="size-3.5" aria-hidden="true" />
              Send test email
            </Button>
          ) : (
            <span />
          )}
          <button
            type="button"
            disabled={busy}
            onClick={() => void onDeleteDestination()}
            className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-xs text-destructive hover:bg-secondary"
          >
            <Trash2 className="size-3.5" aria-hidden="true" />
            Remove verification
          </button>
        </div>
      )}
    </article>
  );
}

export default function AlertsPage() {
  const { currentUser, isHydrated, openAuthModal } = usePreferences();
  const [searches, setSearches] = useState<SavedSearch[]>([]);
  const [watches, setWatches] = useState<CompanyWatch[]>([]);
  const [destinations, setDestinations] = useState<AlertDestination[]>([]);
  const [settings, setSettings] = useState<AlertContactSettings>({});
  const [providerStatus, setProviderStatus] = useState<AlertProviderStatus>({
    emailConfigured: true,
    telegramConfigured: true,
  });
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const [errorMessage, setErrorMessage] = useState('');

  // Create New Alert Modal state
  const [isCreateOpen, setIsCreateOpen] = useState(false);
  const [alertKind, setAlertKind] = useState<'search' | 'watch'>('search');
  const [name, setName] = useState('');
  const [title, setTitle] = useState('');
  const [location, setLocation] = useState('');
  const [company, setCompany] = useState('');
  const [setup, setSetup] = useState('');
  const [channel, setChannel] = useState<AlertChannel>('email');
  const [watchName, setWatchName] = useState('');
  const [modalError, setModalError] = useState('');

  const reload = useCallback(async () => {
    if (!currentUser) return;
    try {
      const data = await fetchAlertSettings();
      setSearches(data.searches);
      setWatches(data.watches);
      setDestinations(data.destinations);
      setSettings(data.settings ?? {});
      setProviderStatus(data.providerStatus);
    } catch (error) {
      setErrorMessage(error instanceof Error ? error.message : 'Could not load alert settings.');
    } finally {
      setLoading(false);
    }
  }, [currentUser]);

  useEffect(() => {
    void reload();
  }, [reload]);

  async function act(action: () => Promise<unknown>, success: string) {
    setBusy(true);
    setMessage('');
    setErrorMessage('');
    try {
      await action();
      await reload();
      setMessage(success);
      return true;
    } catch (error) {
      setErrorMessage(error instanceof Error ? error.message : 'Could not save alert settings.');
      return false;
    } finally {
      setBusy(false);
    }
  }

  if (!isHydrated || (loading && currentUser)) {
    return <div className="mx-auto w-full max-w-5xl p-6 text-sm text-muted-foreground">Loading alerts…</div>;
  }

  if (!currentUser) {
    return (
      <div className="mx-auto flex w-full max-w-3xl flex-1 flex-col items-start justify-center gap-4 px-6 py-16">
        <Bell className="size-8 text-primary" aria-hidden="true" />
        <h1 className="text-3xl font-semibold">Job alerts</h1>
        <p className="text-muted-foreground">
          Sign in to save role searches, watch companies, and verify where alerts should be sent.
        </p>
        <Button onClick={openAuthModal}>Sign in</Button>
      </div>
    );
  }

  const emailDest = destinations.find((item) => item.channel === 'email');
  const telegramDest = destinations.find((item) => item.channel === 'telegram');
  const verified = (kind: AlertChannel) =>
    kind === 'none' || destinations.some((item) => item.channel === kind && item.verified);

  const totalAlertsCount = searches.length + watches.length;

  function openCreateDialog(kind: 'search' | 'watch' = 'search') {
    setAlertKind(kind);
    setModalError('');
    // Default to a verified channel if available
    if (emailDest?.verified) setChannel('email');
    else if (telegramDest?.verified) setChannel('telegram');
    else setChannel('none');
    setIsCreateOpen(true);
  }

  async function handleCreateSubmit(event: React.FormEvent) {
    event.preventDefault();
    setModalError('');

    if (alertKind === 'watch') {
      if (!watchName.trim()) {
        setModalError('Enter a company name to watch.');
        return;
      }
      const ok = await act(() => createAlertWatch(watchName.trim()), `Watching ${watchName.trim()} for new roles.`);
      if (ok) {
        setWatchName('');
        setIsCreateOpen(false);
      }
      return;
    }

    const search_query = Object.fromEntries(
      Object.entries({ title, location, company, work_setup: setup })
        .filter(([, value]) => value.trim())
        .map(([key, value]) => [key, value.trim()]),
    );
    if (!Object.keys(search_query).length) {
      setModalError('Add at least one role title, location, company, or work arrangement filter.');
      return;
    }

    const alertTitle = name.trim() || title.trim() || company.trim() || 'My alert';
    const ok = await act(
      () => createAlertSearch({ name: alertTitle, search_query, alert_channel: channel }),
      `Alert "${alertTitle}" created.`,
    );
    if (ok) {
      setName('');
      setTitle('');
      setLocation('');
      setCompany('');
      setSetup('');
      setIsCreateOpen(false);
    }
  }

  return (
    <div className="mx-auto w-full max-w-5xl space-y-8 px-4 py-10 sm:px-6">
      {/* Header */}
      <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <div className="mb-2 flex items-center gap-2 text-primary">
            <Bell className="size-5" aria-hidden="true" />
            <span className="text-sm font-semibold uppercase tracking-wider">Job alerts</span>
          </div>
          <h1 className="text-3xl font-semibold tracking-tight">Hear about the roles you want</h1>
          <p className="mt-2 max-w-2xl text-sm text-muted-foreground">
            Manage where alerts reach you and monitor role searches or target companies in one place.
          </p>
        </div>

        <Button onClick={() => openCreateDialog('search')} className="gap-2 shrink-0">
          <Plus className="size-4" aria-hidden="true" />
          Create new alert
        </Button>
      </div>

      {message && (
        <p role="status" className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-4 py-3 text-sm text-emerald-700 dark:text-emerald-300">
          {message}
        </p>
      )}
      {errorMessage && (
        <p role="alert" className="rounded-lg border border-destructive/30 bg-destructive/10 px-4 py-3 text-sm text-destructive">
          {errorMessage}
        </p>
      )}

      {/* Section 1: Where should we reach you? */}
      <section className="space-y-4" aria-labelledby="reach-you-heading">
        <div>
          <h2 id="reach-you-heading" className="text-xl font-semibold tracking-tight">
            Where should we reach you?
          </h2>
          <p className="mt-1 text-sm text-muted-foreground">
            Your Settings contact details sync automatically. Verify a channel once before routing alerts to it.
          </p>
        </div>

        <div className="grid gap-4 md:grid-cols-2">
          <DestinationCard
            channel="email"
            title="Email"
            icon={<Mail className="size-4" aria-hidden="true" />}
            placeholder="you@example.com"
            helperText="Instant digest & role matches via configured mail server"
            savedValue={settings.email || ''}
            destination={emailDest}
            busy={busy}
            providerConfigured={providerStatus.emailConfigured}
            unconfiguredHint="SMTP is not configured yet. Add ALERT_SMTP_HOST, ALERT_SMTP_FROM, ALERT_SMTP_USERNAME, and ALERT_SMTP_PASSWORD (e.g. Gmail App Password) to your root .env file, then restart."
            onSaveContact={async (value, sendCode) => {
              if (sendCode) {
                await act(async () => {
                  await saveAlertContactSettings({ email: value });
                  await requestDestinationVerification('email', value);
                }, 'Email saved to Settings and verification code sent.');
              } else {
                await act(
                  () => saveAlertContactSettings({ email: value }),
                  'Email saved to Settings.',
                );
              }
            }}
            onSendCode={async (value) => {
              await act(
                () => requestDestinationVerification('email', value),
                'Verification code sent to your email. Enter it below.',
              );
            }}
            onConfirmCode={(code) =>
              act(() => confirmDestination('email', code), 'Email destination verified.')
            }
            onDeleteDestination={() =>
              act(() => deleteDestination('email'), 'Email verification removed.')
            }
            onSendTestEmail={() =>
              act(() => sendTestAlertEmail(), 'Test email delivered! Check your inbox.')
            }
          />

          <DestinationCard
            channel="telegram"
            title="Telegram"
            icon={<MessageSquare className="size-4" aria-hidden="true" />}
            placeholder="123456789"
            helperText="Start the HireMe bot first, then enter your numeric chat ID"
            savedValue={settings.telegramChatId || ''}
            destination={telegramDest}
            busy={busy}
            onSaveContact={async (value, sendCode) => {
              if (sendCode) {
                await act(async () => {
                  await saveAlertContactSettings({ telegramChatId: value });
                  await requestDestinationVerification('telegram', value);
                }, 'Telegram chat ID saved to Settings and verification code sent.');
              } else {
                await act(
                  () => saveAlertContactSettings({ telegramChatId: value }),
                  'Telegram chat ID saved to Settings.',
                );
              }
            }}
            onSendCode={async (value) => {
              await act(
                () => requestDestinationVerification('telegram', value),
                'Verification code sent to Telegram. Enter it below.',
              );
            }}
            onConfirmCode={(code) =>
              act(() => confirmDestination('telegram', code), 'Telegram destination verified.')
            }
            onDeleteDestination={() =>
              act(() => deleteDestination('telegram'), 'Telegram verification removed.')
            }
          />
        </div>
      </section>

      {/* Section 2: Active Alerts */}
      <section className="rounded-xl border border-border bg-card p-5 sm:p-6 space-y-6" aria-labelledby="active-alerts-heading">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border pb-4">
          <div>
            <h2 id="active-alerts-heading" className="text-xl font-semibold tracking-tight">
              Active alerts ({totalAlertsCount})
            </h2>
            <p className="mt-1 text-sm text-muted-foreground">
              Saved role search alerts and company watches currently monitored for your account.
            </p>
          </div>
          <Button variant="outline" size="sm" onClick={() => openCreateDialog('search')} className="gap-1.5">
            <Plus className="size-4" aria-hidden="true" />
            Create new alert
          </Button>
        </div>

        {totalAlertsCount === 0 ? (
          <div className="rounded-xl border border-dashed border-border bg-muted/20 p-8 text-center space-y-3">
            <Bell className="mx-auto size-8 text-muted-foreground" aria-hidden="true" />
            <div className="space-y-1">
              <p className="text-sm font-medium text-foreground">No active alerts yet</p>
              <p className="text-xs text-muted-foreground">
                Create a role search alert or watch a specific company to be notified when matching jobs go live.
              </p>
            </div>
            <Button onClick={() => openCreateDialog('search')} className="gap-2">
              <Plus className="size-4" aria-hidden="true" />
              Create new alert
            </Button>
          </div>
        ) : (
          <div className="space-y-6">
            {/* Role Search Alerts */}
            <div className="space-y-3">
              <div className="flex items-center justify-between">
                <h3 className="flex items-center gap-2 text-sm font-semibold text-foreground">
                  <Search className="size-4 text-primary" aria-hidden="true" />
                  Role search alerts ({searches.length})
                </h3>
              </div>

              {searches.length === 0 ? (
                <p className="rounded-lg border border-dashed border-border px-4 py-3 text-xs text-muted-foreground">
                  No role search alerts yet.{' '}
                  <button
                    type="button"
                    onClick={() => openCreateDialog('search')}
                    className="font-medium text-primary underline underline-offset-4"
                  >
                    Create one
                  </button>
                </p>
              ) : (
                <ul className="space-y-2.5">
                  {searches.map((item) => {
                    const filters = Object.entries(item.search_query)
                      .filter(([key]) => !['candidate_timezone', 'timezone'].includes(key))
                      .map(([key, value]) => `${key.replaceAll('_', ' ')}: ${value}`)
                      .join(' · ');

                    return (
                      <li
                        key={item.id}
                        className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-border bg-background/60 px-4 py-3"
                      >
                        <div className="space-y-1">
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="font-medium text-foreground">{item.name}</span>
                            <span
                              className={`rounded-full px-2 py-0.5 text-xs font-medium capitalize ${
                                item.alert_channel === 'none'
                                  ? 'bg-muted text-muted-foreground'
                                  : verified(item.alert_channel)
                                    ? 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-400'
                                    : 'bg-amber-500/10 text-amber-700 dark:text-amber-400'
                              }`}
                            >
                              {item.alert_channel === 'none'
                                ? 'Saved only'
                                : `${item.alert_channel}${verified(item.alert_channel) ? '' : ' · verification needed'}`}
                            </span>
                          </div>
                          <p className="text-xs text-muted-foreground">{filters || 'No filters'}</p>
                        </div>

                        <button
                          type="button"
                          aria-label={`Delete ${item.name}`}
                          disabled={busy}
                          onClick={() => void act(() => deleteAlertSearch(item.id), 'Role search alert removed.')}
                          className="inline-flex min-h-9 items-center gap-1 rounded-md px-2.5 text-xs font-medium text-destructive hover:bg-secondary"
                        >
                          <Trash2 className="size-3.5" aria-hidden="true" />
                          Remove
                        </button>
                      </li>
                    );
                  })}
                </ul>
              )}
            </div>

            {/* Company Watches */}
            <div className="space-y-3 border-t border-border pt-5">
              <div className="flex items-center justify-between">
                <h3 className="flex items-center gap-2 text-sm font-semibold text-foreground">
                  <Building2 className="size-4 text-primary" aria-hidden="true" />
                  Company watches ({watches.length})
                </h3>
              </div>

              {watches.length === 0 ? (
                <p className="rounded-lg border border-dashed border-border px-4 py-3 text-xs text-muted-foreground">
                  No company watches yet.{' '}
                  <button
                    type="button"
                    onClick={() => openCreateDialog('watch')}
                    className="font-medium text-primary underline underline-offset-4"
                  >
                    Watch a company
                  </button>
                </p>
              ) : (
                <ul className="space-y-2.5">
                  {watches.map((item) => (
                    <li
                      key={item.id}
                      className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-border bg-background/60 px-4 py-3 text-sm"
                    >
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-medium text-foreground">{item.company_name}</span>
                        {item.company_domain && (
                          <span className="text-xs text-muted-foreground">({item.company_domain})</span>
                        )}
                        <span className="rounded-full bg-primary/10 px-2 py-0.5 text-xs font-medium text-primary">
                          Email first, then Telegram
                        </span>
                      </div>

                      <button
                        type="button"
                        aria-label={`Stop watching ${item.company_name}`}
                        disabled={busy}
                        onClick={() => void act(() => deleteAlertWatch(item.id), 'Company watch removed.')}
                        className="inline-flex min-h-9 items-center gap-1 rounded-md px-2.5 text-xs font-medium text-destructive hover:bg-secondary"
                      >
                        <Trash2 className="size-3.5" aria-hidden="true" />
                        Remove
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>
        )}
      </section>

      {/* Section 3: Create New Alert Popup Dialog */}
      <Dialog open={isCreateOpen} onOpenChange={setIsCreateOpen}>
        <DialogContent className="sm:max-w-lg">
          <DialogHeader>
            <DialogTitle>Create new alert</DialogTitle>
            <DialogDescription>
              Choose a role search filter or watch a target company for newly discovered openings.
            </DialogDescription>
          </DialogHeader>

          {/* Kind Toggle */}
          <div className="grid grid-cols-2 gap-1 rounded-lg border border-border bg-muted/40 p-1 text-xs">
            <button
              type="button"
              onClick={() => {
                setAlertKind('search');
                setModalError('');
              }}
              className={`flex items-center justify-center gap-1.5 rounded-md px-3 py-2 font-medium transition-colors ${
                alertKind === 'search'
                  ? 'bg-background text-foreground shadow-xs'
                  : 'text-muted-foreground hover:text-foreground'
              }`}
            >
              <Search className="size-3.5" />
              Role Search Alert
            </button>
            <button
              type="button"
              onClick={() => {
                setAlertKind('watch');
                setModalError('');
              }}
              className={`flex items-center justify-center gap-1.5 rounded-md px-3 py-2 font-medium transition-colors ${
                alertKind === 'watch'
                  ? 'bg-background text-foreground shadow-xs'
                  : 'text-muted-foreground hover:text-foreground'
              }`}
            >
              <Building2 className="size-3.5" />
              Company Watch
            </button>
          </div>

          <form id="create-alert-form" onSubmit={handleCreateSubmit} className="space-y-4">
            {alertKind === 'search' ? (
              <>
                <div className="grid gap-3 sm:grid-cols-2">
                  <label className="text-xs font-medium">
                    Alert name
                    <input
                      className={`${inputClass} mt-1`}
                      value={name}
                      onChange={(e) => setName(e.target.value)}
                      placeholder="Remote backend roles"
                    />
                  </label>
                  <label className="text-xs font-medium">
                    Role title
                    <input
                      className={`${inputClass} mt-1`}
                      value={title}
                      onChange={(e) => setTitle(e.target.value)}
                      placeholder="Backend Engineer"
                    />
                  </label>
                  <label className="text-xs font-medium">
                    Location
                    <input
                      className={`${inputClass} mt-1`}
                      value={location}
                      onChange={(e) => setLocation(e.target.value)}
                      placeholder="India, London, or Remote"
                    />
                  </label>
                  <label className="text-xs font-medium">
                    Company
                    <input
                      className={`${inputClass} mt-1`}
                      value={company}
                      onChange={(e) => setCompany(e.target.value)}
                      placeholder="Optional company"
                    />
                  </label>
                  <label className="text-xs font-medium">
                    Work arrangement
                    <select
                      className={`${inputClass} mt-1`}
                      value={setup}
                      onChange={(e) => setSetup(e.target.value)}
                    >
                      <option value="">Any</option>
                      <option value="remote">Remote</option>
                      <option value="hybrid">Hybrid</option>
                      <option value="on-site">On-site</option>
                    </select>
                  </label>
                  <label className="text-xs font-medium">
                    Delivery channel
                    <select
                      className={`${inputClass} mt-1`}
                      value={channel}
                      onChange={(e) => setChannel(e.target.value as AlertChannel)}
                    >
                      <option value="email">Email</option>
                      <option value="telegram">Telegram</option>
                      <option value="none">Save without sending</option>
                    </select>
                  </label>
                </div>
                {channel !== 'none' && !verified(channel) && (
                  <p className="rounded-lg border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-xs text-amber-700 dark:text-amber-300">
                    Your {channel} destination is not verified yet. You can still save this alert now and verify {channel} above to activate delivery.
                  </p>
                )}
              </>
            ) : (
              <div className="space-y-3">
                <label className="block text-xs font-medium">
                  Company name
                  <input
                    className={`${inputClass} mt-1`}
                    value={watchName}
                    onChange={(e) => setWatchName(e.target.value)}
                    placeholder="e.g. Stripe, Linear, Anthropic"
                    required
                  />
                </label>
                <p className="text-xs text-muted-foreground">
                  New roles from watched companies send to your verified email first, then Telegram.
                </p>
              </div>
            )}

            {modalError && (
              <p role="alert" className="text-xs text-destructive">
                {modalError}
              </p>
            )}
          </form>

          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => setIsCreateOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" form="create-alert-form" disabled={busy} className="gap-1.5">
              <Plus className="size-4" aria-hidden="true" />
              {busy ? 'Saving…' : alertKind === 'watch' ? 'Watch company' : 'Create alert'}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
