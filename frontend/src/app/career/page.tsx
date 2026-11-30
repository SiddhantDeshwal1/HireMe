'use client';

import { useEffect, useState } from 'react';
import Link from 'next/link';
import { usePreferences } from '@/context/PreferencesContext';
import { Button } from '@/components/ui/button';
import { CareerFact, CareerProfile, fetchCareerProfile, saveCareerProfile } from '@/lib/career';

const inputClass = 'mt-1 min-h-11 w-full rounded-md border border-input bg-background px-3 py-2 text-sm';
const emptyProfile: CareerProfile = { facts: [], constraints: { country: null, requiresSponsorship: null, maxExperience: null } };

function CareerEditor() {
  const [profile, setProfile] = useState<CareerProfile>(emptyProfile);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState('');
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  const [retry, setRetry] = useState(0);
  const [saving, setSaving] = useState(false);
  const [dirty, setDirty] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    async function load() {
      setLoading(true); setLoadError('');
      try { const data = await fetchCareerProfile(controller.signal); if (!controller.signal.aborted) setProfile(data); }
      catch (reason) { if (!controller.signal.aborted) setLoadError(reason instanceof Error ? reason.message : 'Could not load your career profile.'); }
      finally { if (!controller.signal.aborted) setLoading(false); }
    }
    void load(); return () => controller.abort();
  }, [retry]);
  useEffect(() => {
    if (!dirty) return;
    const preventLoss = (event: BeforeUnloadEvent) => { event.preventDefault(); event.returnValue = ''; };
    window.addEventListener('beforeunload', preventLoss);
    return () => window.removeEventListener('beforeunload', preventLoss);
  }, [dirty]);

  function update(next: CareerProfile) { setProfile(next); setDirty(true); setMessage(''); }
  function editFact(id: string, patch: Partial<CareerFact>) {
    update({ ...profile, facts: profile.facts.map(fact => fact.id === id ? { ...fact, ...patch } : fact) });
  }
  async function save(event: React.FormEvent) {
    event.preventDefault(); setSaving(true); setError(''); setMessage('');
    try { const saved = await saveCareerProfile(profile); setProfile(saved); setDirty(false); setMessage('Career profile saved. Job assessments will use these details.'); }
    catch (reason) { setError(reason instanceof Error ? reason.message : 'Could not save. Your edits are still here.'); }
    finally { setSaving(false); }
  }
  if (loading) return <p role="status">Loading your career profile…</p>;
  if (loadError) return <div role="alert"><p>{loadError}</p><Button variant="outline" className="mt-3" onClick={() => setRetry(value => value + 1)}>Try again</Button></div>;
  return <form onSubmit={save} className="space-y-8">
    <fieldset disabled={saving} className="space-y-8 disabled:opacity-70">
      <section className="rounded-xl border border-border bg-card p-5 sm:p-6" aria-labelledby="constraints-title">
        <h2 id="constraints-title" className="text-lg font-semibold">Where and how you can work</h2>
        <p className="mt-2 text-sm text-muted-foreground">Leave unanswered details blank. We will show them as unknown.</p>
        <div className="mt-5 grid gap-4 sm:grid-cols-3">
          <label className="text-sm font-medium">Country you will work from<input className={inputClass} maxLength={100} autoComplete="country-name" value={profile.constraints.country || ''} placeholder="For example, India" onChange={event => update({ ...profile, constraints: { ...profile.constraints, country: event.target.value || null } })} /></label>
          <label className="text-sm font-medium">Need employer sponsorship?<select className={inputClass} value={profile.constraints.requiresSponsorship === null ? '' : String(profile.constraints.requiresSponsorship)} onChange={event => update({ ...profile, constraints: { ...profile.constraints, requiresSponsorship: event.target.value === '' ? null : event.target.value === 'true' } })}><option value="">Not specified</option><option value="true">Yes</option><option value="false">No</option></select></label>
          <label className="text-sm font-medium">Maximum required experience (years)<input className={inputClass} type="number" min="0" max="60" step="0.5" value={profile.constraints.maxExperience ?? ''} placeholder="Not specified" onChange={event => update({ ...profile, constraints: { ...profile.constraints, maxExperience: event.target.value === '' ? null : Number(event.target.value) } })} /></label>
        </div>
      </section>
      <section aria-labelledby="facts-title" className="space-y-4">
        <div><h2 id="facts-title" className="text-lg font-semibold">Your full experience library</h2><p className="mt-2 max-w-3xl text-sm leading-relaxed text-muted-foreground">Keep skills and experience here even when they do not fit on your current resume. Confirm only details you can accurately describe. You can select relevant evidence for each job later.</p></div>
        {!profile.facts.length && <p className="rounded-lg border border-dashed border-border p-6 text-sm text-muted-foreground">No career facts yet. Add a project, skill, work experience, or education below.</p>}
        {profile.facts.map((fact, index) => <fieldset key={fact.id} className="space-y-4 rounded-xl border border-border bg-card p-5">
          <legend className="px-2 text-sm font-semibold">Fact {index + 1}</legend>
          <div className="grid gap-4 sm:grid-cols-[10rem_1fr]">
            <label className="text-sm font-medium">Type<select className={inputClass} value={fact.kind} onChange={event => editFact(fact.id, { kind: event.target.value as CareerFact['kind'] })}><option value="skill">Skill</option><option value="project">Project</option><option value="experience">Experience</option><option value="education">Education</option><option value="certification">Certification</option></select></label>
            <label className="text-sm font-medium">Title<input required maxLength={200} className={inputClass} value={fact.title} onChange={event => editFact(fact.id, { title: event.target.value, confirmed: false })} placeholder="For example, Inventory management project" /></label>
          </div>
          {(fact.kind === 'experience' || fact.kind === 'certification') && (
            <div className="grid gap-4 sm:grid-cols-2">
              <label className="text-sm font-medium">Company or Organization<input maxLength={200} className={inputClass} value={fact.companyName || fact.company_name || ''} onChange={event => editFact(fact.id, { companyName: event.target.value, company_name: event.target.value, confirmed: false })} placeholder="For example, Acme Corp or AWS" /></label>
              <label className="text-sm font-medium">Role or Credential Title<input maxLength={200} className={inputClass} value={fact.roleTitle || fact.role_title || ''} onChange={event => editFact(fact.id, { roleTitle: event.target.value, role_title: event.target.value, confirmed: false })} placeholder="For example, Senior Engineer" /></label>
            </div>
          )}
          <label className="block text-sm font-medium">What you did<textarea rows={3} maxLength={5000} className={inputClass} value={fact.description} onChange={event => editFact(fact.id, { description: event.target.value, confirmed: false })} placeholder="Describe your contribution and the tools you actually used." /></label>
          <label className="block text-sm font-medium">Related skills, separated by commas<input className={inputClass} value={fact.skills.join(',')} onChange={event => editFact(fact.id, { skills: event.target.value.split(','), confirmed: false })} placeholder="Python, PostgreSQL, Docker" /></label>
          <div className="flex flex-wrap items-center justify-between gap-3"><label className="flex min-h-11 items-center gap-2 text-sm"><input type="checkbox" checked={fact.confirmed} onChange={event => editFact(fact.id, { confirmed: event.target.checked })} className="size-4" />I confirm this accurately describes my experience</label><Button type="button" variant="ghost" onClick={() => { if (window.confirm(`Remove ${fact.title || 'this fact'}? Save your profile to apply the removal.`)) update({ ...profile, facts: profile.facts.filter(item => item.id !== fact.id) }); }}>Remove fact</Button></div>
        </fieldset>)}
        <Button type="button" variant="outline" disabled={profile.facts.length >= 200} onClick={() => update({ ...profile, facts: [...profile.facts, { id: crypto.randomUUID(), kind: 'project', title: '', description: '', skills: [], confirmed: false }] })}>Add career fact</Button>
      </section>
      {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
      {message && <p role="status" className="text-sm">{message}</p>}
      <div className="flex flex-wrap items-center gap-4 border-t border-border pt-5"><Button type="submit" disabled={!dirty || saving}>{saving ? 'Saving…' : 'Save career profile'}</Button><p className="text-sm text-muted-foreground">{dirty ? 'You have unsaved changes.' : 'Your confirmed facts help identify relevant experience omitted from your resume.'}</p></div>
    </fieldset>
  </form>;
}

export default function CareerPage() {
  const { currentUser, isHydrated, openAuthModal } = usePreferences();
  return <main className="mx-auto max-w-5xl space-y-7 px-4 py-8 sm:px-6"><header><h1 className="text-3xl font-semibold tracking-tight">Career profile</h1><p className="mt-3 max-w-3xl text-muted-foreground">Your full experience, beyond a one-page resume. Keep it accurate, then bring the relevant parts forward for each opportunity.</p><Link href="/profile" className="mt-3 inline-block text-sm text-primary underline">Manage contact details and uploaded resume</Link></header>{!isHydrated ? <p role="status">Restoring your account…</p> : currentUser ? <CareerEditor key={currentUser.username} /> : <section className="rounded-xl border border-border bg-card p-6"><h2 className="text-lg font-semibold">Sign in to build your career profile</h2><p className="my-3 text-sm text-muted-foreground">Your facts are private to your account.</p><Button onClick={openAuthModal}>Sign in</Button></section>}</main>;
}
