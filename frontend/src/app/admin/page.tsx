'use client';

import React, { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import { Activity, ExternalLink, Pause, Play, Plus, RefreshCw, Search, ShieldAlert } from 'lucide-react';
import { usePreferences } from '@/context/PreferencesContext';
import { AdminScraperStatus } from '@/types/job';
import { addAdminCareerLink, fetchAdminScraperStatus, triggerAdminScrape } from '@/lib/api';
import { Button } from '@/components/ui/button';
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { CompanyLogo } from '@/components/ui/CompanyLogo';
import { toast } from 'sonner';

function formatTimestamp(value?: string | null) {
  if (!value) return 'Not available';
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? 'Not available' : new Intl.DateTimeFormat(undefined, { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit', second: '2-digit' }).format(date);
}

function ScraperMonitor() {
  const [statusData, setStatusData] = useState<AdminScraperStatus | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [statusError, setStatusError] = useState('');
  const [lastReceived, setLastReceived] = useState<string | null>(null);
  const [isTriggering, setIsTriggering] = useState(false);
  const [isPolling, setIsPolling] = useState(true);
  const [showAddModal, setShowAddModal] = useState(false);
  const [newCareerUrl, setNewCareerUrl] = useState('');
  const [isAddingLink, setIsAddingLink] = useState(false);
  const [addError, setAddError] = useState('');
  const [logFilterLevel, setLogFilterLevel] = useState<'all' | 'new_jobs' | 'sync'>('all');
  const [portalSearch, setPortalSearch] = useState('');

  const loadStatus = useCallback(async () => {
    try {
      const data = await fetchAdminScraperStatus();
      setStatusData(data);
      setLastReceived(new Date().toISOString());
      setStatusError('');
    } catch {
      setStatusError('The scraper service could not be reached. Check the connection and retry.');
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    let alive = true;
    async function poll() {
      try {
        const data = await fetchAdminScraperStatus();
        if (alive) {
          setStatusData(data);
          setLastReceived(new Date().toISOString());
          setStatusError('');
        }
      } catch {
        if (alive) setStatusError('The scraper service could not be reached. Check the connection and retry.');
      } finally {
        if (alive) setIsLoading(false);
      }
    }
    if (isPolling) void poll();
    const interval = setInterval(() => {
      if (isPolling && document.visibilityState === 'visible') void poll();
    }, 3000);
    return () => { alive = false; clearInterval(interval); };
  }, [isPolling]);

  async function handleTriggerScrape() {
    if (isTriggering || statusData?.isScrapingNow) return;
    setIsTriggering(true);
    try {
      const result = await triggerAdminScrape();
      if (!result.success) throw new Error('Scrape not started');
      toast.success(result.message || 'Scrape requested');
      await loadStatus();
    } catch {
      toast.error('The scrape could not be started. Check the service and try again.');
    } finally {
      setIsTriggering(false);
    }
  }

  async function handleAddLinkSubmit(event: React.FormEvent) {
    event.preventDefault();
    if (!newCareerUrl.trim() || isAddingLink) return;
    setIsAddingLink(true);
    setAddError('');
    try {
      const result = await addAdminCareerLink(newCareerUrl.trim());
      const isActive = result.status === 'active' || result.status === 'already_active';
      toast.success(result.status === 'already_active' ? 'Career portal already tracked' : isActive ? 'Career portal activated' : 'Career portal queued', {
        description: isActive ? 'The portal is in the tracking rotation.' : 'The portal needs a scraper adapter before it can be tracked.',
      });
      setNewCareerUrl('');
      setShowAddModal(false);
      await loadStatus();
    } catch {
      setAddError('The career portal could not be added. Check the URL and try again.');
    } finally {
      setIsAddingLink(false);
    }
  }

  const sites = (statusData?.activeSites || []).filter(site => `${site.company} ${site.url}`.toLowerCase().includes(portalSearch.trim().toLowerCase()));
  const logs = (statusData?.recentLogs || []).filter(log => {
    if (logFilterLevel === 'new_jobs') return log.level === 'SUCCESS' && (log.message.includes('+') || /new/i.test(log.message));
    if (logFilterLevel === 'sync') return log.level === 'SYNC' || log.level === 'INFO';
    return true;
  });
  const engineState = !statusData ? 'Unknown' : statusData.isScrapingNow || isTriggering ? 'Running' : 'Idle';

  return (
    <div className="mx-auto w-full max-w-7xl space-y-6 px-4 py-8 sm:px-6 lg:px-8">
      <div className="flex flex-col justify-between gap-5 border-b border-border pb-6 sm:flex-row sm:items-center">
        <div><p className="mb-2 text-xs font-medium uppercase tracking-wide text-muted-foreground">Administration</p><h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">Scraper monitor</h1><p className="mt-2 text-sm text-muted-foreground">Portal activity, indexed jobs, and recent ingestion logs.</p></div>
        <div className="flex flex-wrap gap-2">
          <Button variant="outline" onClick={() => { setAddError(''); setShowAddModal(true); }}><Plus aria-hidden="true" className="size-4" />Add career portal</Button>
          <Button onClick={handleTriggerScrape} disabled={isLoading || !statusData || isTriggering || statusData.isScrapingNow}><RefreshCw aria-hidden="true" className={`size-4 ${isTriggering ? 'animate-spin' : ''}`} />{isTriggering ? 'Starting…' : statusData?.isScrapingNow ? 'Scrape running' : 'Run scrape'}</Button>
        </div>
      </div>

      {statusError && <div className="flex flex-col justify-between gap-3 rounded-lg border border-amber-500/40 bg-card p-4 sm:flex-row sm:items-center"><div><p role="alert" className="text-sm font-medium">{statusError}</p>{statusData && <p className="mt-1 text-xs text-muted-foreground">Showing the last received data from {formatTimestamp(lastReceived)}.</p>}</div><Button variant="outline" onClick={loadStatus}>Retry connection</Button></div>}
      {isLoading && <p role="status" className="text-sm text-muted-foreground">Loading scraper status…</p>}

      <dl className="grid grid-cols-2 gap-px overflow-hidden rounded-lg border border-border bg-border lg:grid-cols-4">
        {[
          ['Engine', engineState],
          ['Tracked portals', statusData ? new Intl.NumberFormat().format(statusData.activeSitesCount) : '—'],
          ['Indexed jobs', statusData ? new Intl.NumberFormat().format(statusData.totalScrapedAllTime) : '—'],
          ['New in last cycle', statusData ? new Intl.NumberFormat().format(statusData.lastCycleNewJobs ?? 0) : '—'],
        ].map(([label, value]) => <div key={label} className="bg-card p-5"><dt className="text-sm text-muted-foreground">{label}</dt><dd className="mt-2 text-2xl font-semibold tabular-nums">{value}</dd></div>)}
      </dl>
      <div className="flex flex-wrap gap-x-6 gap-y-2 text-xs text-muted-foreground"><p>Last sync: <time dateTime={statusData?.lastSync || undefined}>{formatTimestamp(statusData?.lastSync)}</time></p><p>Next scheduled sync: <time dateTime={statusData?.nextSync || undefined}>{formatTimestamp(statusData?.nextSync)}</time></p><p>Updates: {isPolling ? 'every 3 seconds while visible' : 'paused'}</p></div>

      <div className="grid items-start gap-6 xl:grid-cols-[1.2fr_1fr]">
        <section aria-labelledby="portals-heading" className="min-w-0 rounded-lg border border-border bg-card">
          <div className="space-y-4 border-b border-border p-5"><h2 id="portals-heading" className="text-lg font-semibold">Tracked portals</h2><div><label htmlFor="portal-search" className="sr-only">Search tracked portals</label><div className="relative"><Search aria-hidden="true" className="absolute left-3 top-3 size-4 text-muted-foreground" /><input id="portal-search" type="search" name="portal-search" placeholder="Company or portal URL…" value={portalSearch} onChange={event => setPortalSearch(event.target.value)} className="h-10 w-full rounded-lg border border-input bg-background pl-9 pr-3 text-sm" /></div></div></div>
          <ul className="divide-y divide-border">
            {sites.map(site => <li key={site.url} className="space-y-3 p-5"><div className="flex items-start gap-3"><CompanyLogo name={site.company} domain={site.url} size="sm" /><div className="min-w-0 flex-1"><div className="flex flex-wrap items-center justify-between gap-2"><h3 className="text-sm font-semibold">{site.company}</h3><span className="rounded-md bg-secondary px-2 py-1 text-xs capitalize text-secondary-foreground">{site.status || 'Unknown'}</span></div><a href={site.url} target="_blank" rel="noopener noreferrer" className="mt-1 inline-flex min-h-8 max-w-full items-center gap-1.5 break-all text-xs text-muted-foreground hover:text-foreground"><span>{site.url}</span><ExternalLink aria-hidden="true" className="size-3 shrink-0" /><span className="sr-only"> (opens in a new tab)</span></a></div></div><div className="flex flex-wrap items-center justify-between gap-2 text-xs"><p className="tabular-nums text-muted-foreground">{site.totalInDb} indexed · {site.lastNewJobs} new · {site.durationMs} ms</p><Link href={`/explore?company=${encodeURIComponent(site.company)}`} className="inline-flex min-h-8 items-center rounded-md px-2 font-medium text-primary hover:underline">View jobs</Link></div><p className="text-xs text-muted-foreground">Last scraped: {formatTimestamp(site.lastScrapedAt)}</p></li>)}
          </ul>
          {!sites.length && !isLoading && <p className="p-6 text-sm text-muted-foreground">{statusError && !statusData ? 'Portal data is unavailable.' : portalSearch ? 'No portals match your search.' : 'No tracked portals.'}</p>}
        </section>

        <section aria-labelledby="activity-heading" className="min-w-0 rounded-lg border border-border bg-card">
          <div className="space-y-4 border-b border-border p-5"><div className="flex flex-wrap items-center justify-between gap-2"><h2 id="activity-heading" className="inline-flex items-center gap-2 text-lg font-semibold"><Activity aria-hidden="true" className="size-4 text-muted-foreground" />Activity</h2><Button variant="outline" size="sm" aria-pressed={!isPolling} onClick={() => setIsPolling(value => !value)}>{isPolling ? <Pause aria-hidden="true" className="size-3.5" /> : <Play aria-hidden="true" className="size-3.5" />}{isPolling ? 'Pause updates' : 'Resume updates'}</Button></div><div><label htmlFor="log-filter" className="sr-only">Filter activity</label><select id="log-filter" value={logFilterLevel} onChange={event => setLogFilterLevel(event.target.value as typeof logFilterLevel)} className="h-10 w-full rounded-lg border border-input bg-background px-3 text-sm text-foreground"><option value="all">All events</option><option value="new_jobs">New jobs</option><option value="sync">Sync status</option></select></div></div>
          <ol tabIndex={0} aria-label="Recent scraper activity" className="max-h-[36rem] divide-y divide-border overflow-y-auto overscroll-contain">
            {logs.map((log, index) => <li key={`${log.timestamp}:${index}`} className="space-y-2 p-4"><div className="flex flex-wrap items-center justify-between gap-2 text-xs"><span className={`rounded-md px-2 py-1 font-medium ${log.level === 'ERROR' || log.level === 'WARNING' ? 'bg-destructive/10 text-destructive' : 'bg-secondary text-secondary-foreground'}`}>{log.level}{log.company ? ` · ${log.company}` : ''}</span><time dateTime={log.timestamp} className="tabular-nums text-muted-foreground">{formatTimestamp(log.timestamp)}</time></div><p className="break-words text-sm leading-relaxed">{log.message}</p></li>)}
          </ol>
          {!logs.length && !isLoading && <p className="p-6 text-sm text-muted-foreground">{statusError && !statusData ? 'Activity data is unavailable.' : 'No events match this filter.'}</p>}
        </section>
      </div>

      <Dialog open={showAddModal} onOpenChange={open => { if (!isAddingLink) setShowAddModal(open); }}>
        <DialogContent>
          <DialogHeader><DialogTitle>Add a career portal</DialogTitle><DialogDescription>Known portals can start tracking directly. Other portals are queued until a scraper adapter is available.</DialogDescription></DialogHeader>
          <form onSubmit={handleAddLinkSubmit} className="space-y-4"><div><label htmlFor="career-url" className="mb-2 block text-sm font-medium">Career page URL</label><input id="career-url" name="career-url" type="url" required placeholder="https://careers.company.com…" value={newCareerUrl} onChange={event => setNewCareerUrl(event.target.value)} className="h-11 w-full rounded-lg border border-input bg-background px-3 text-sm" /></div>{addError && <p role="alert" className="text-sm text-destructive">{addError}</p>}<DialogFooter><Button type="button" variant="outline" disabled={isAddingLink} onClick={() => setShowAddModal(false)}>Cancel</Button><Button type="submit" disabled={isAddingLink}>{isAddingLink ? 'Adding…' : 'Add portal'}</Button></DialogFooter></form>
        </DialogContent>
      </Dialog>
    </div>
  );
}

export default function AdminScraperDashboard() {
  const { currentUser, isHydrated, openAuthModal } = usePreferences();
  if (!isHydrated) return <div role="status" className="mx-auto w-full max-w-7xl p-8 text-sm text-muted-foreground">Loading account…</div>;
  if (currentUser?.role !== 'admin') return <div className="mx-auto flex w-full max-w-lg flex-1 items-center px-4 py-16"><div className="w-full rounded-lg border border-border bg-card p-6"><ShieldAlert aria-hidden="true" className="mb-4 size-6 text-muted-foreground" /><h1 className="text-xl font-semibold">Admin access required</h1><p className="mt-2 text-sm leading-relaxed text-muted-foreground">Sign in with an administrator account to view scraper activity and manage career portals.</p><div className="mt-5 flex flex-wrap gap-3">{!currentUser && <Button onClick={openAuthModal}>Sign in</Button>}<Link href="/explore" className="inline-flex min-h-10 items-center rounded-lg border border-border px-4 text-sm font-medium hover:bg-secondary">Browse jobs</Link></div></div></div>;
  return <ScraperMonitor key={currentUser.username} />;
}
