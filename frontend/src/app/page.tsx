import Link from 'next/link';
import { ArrowRight, Bookmark, Check, ExternalLink, FileText, ListFilter } from 'lucide-react';

const steps = [
  {
    icon: ListFilter,
    title: 'Filter by real requirements',
    description: 'Narrow listings by role, location, experience range, work arrangement, and disclosed salary.',
  },
  {
    icon: Bookmark,
    title: 'Shortlist and audit fit',
    description: 'Save openings in My Career and compare your resume against the listing before applying.',
  },
  {
    icon: ExternalLink,
    title: 'Apply on the company site',
    description: 'Open the employer portal directly, log your submission, and prepare for interviews in one place.',
  },
];

const previewMatchedSkills = ['Go', 'Distributed Systems', 'PostgreSQL', 'Kubernetes', 'Kafka', 'gRPC'];

export default function LandingPage() {
  return (
    <div className="w-full">
      <section className="mx-auto grid w-full max-w-7xl gap-12 px-4 py-14 sm:px-6 sm:py-20 lg:grid-cols-[1.05fr_1fr] lg:items-center lg:gap-16 lg:px-8">
        <div>
          <p className="mb-4 font-mono text-xs text-muted-foreground">
            Direct ATS ingestion · Company career portals
          </p>
          <h1 className="max-w-xl text-4xl font-medium leading-[1.06] tracking-[-0.025em] text-foreground sm:text-5xl lg:text-[3.25rem]">
            Tech jobs straight from company career pages
          </h1>
          <p className="mt-5 max-w-lg text-base leading-relaxed text-muted-foreground sm:text-lg">
            Search verified openings, audit your resume against real requirements, and track applications without recruiter clutter.
          </p>
          <div className="mt-8 flex flex-wrap items-center gap-3">
            <Link
              href="/explore"
              className="inline-flex min-h-11 items-center justify-center gap-2 rounded-lg bg-primary px-5 py-2.5 text-sm font-medium text-primary-foreground transition-colors hover:bg-primary/90"
            >
              Browse jobs <ArrowRight aria-hidden="true" strokeWidth={1.5} className="size-4" />
            </Link>
            <Link
              href="/onboarding"
              className="inline-flex min-h-11 items-center justify-center rounded-lg border border-border bg-card px-5 py-2.5 text-sm font-medium text-foreground transition-colors hover:bg-secondary"
            >
              Set preferences
            </Link>
          </div>
        </div>

        {/* Product Moment: Job & Fit Dossier Preview */}
        <div
          aria-label="Example job dossier preview"
          className="rounded-xl border border-border bg-card p-5 shadow-[0_8px_24px_rgba(0,0,0,0.05)] dark:shadow-none sm:p-6"
        >
          <div className="border-l-2 border-primary pl-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-sm font-medium text-foreground">Stripe</span>
              <span className="font-mono text-xs text-muted-foreground">Greenhouse · Direct ATS</span>
            </div>
            <h2 className="mt-1.5 text-xl font-medium tracking-[-0.015em] text-foreground">
              Staff Infrastructure Engineer
            </h2>
            <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 font-mono text-xs tabular-nums text-muted-foreground">
              <span>$210k – $265k / yr</span>
              <span aria-hidden="true">·</span>
              <span>San Francisco · Hybrid</span>
              <span aria-hidden="true">·</span>
              <span>Posted 2d ago</span>
            </div>
          </div>

          <div className="mt-5 rounded-lg border border-border bg-background p-4">
            <div className="flex items-center justify-between gap-2">
              <span className="text-xs font-medium text-foreground">Preference &amp; resume fit</span>
              <span className="font-mono text-sm font-medium tabular-nums text-primary">88% match</span>
            </div>
            <div className="mt-2.5 h-1.5 w-full overflow-hidden rounded-full bg-secondary">
              <div className="h-full w-[88%] rounded-full bg-primary" />
            </div>
            <div className="mt-3.5 flex flex-wrap gap-1.5">
              {previewMatchedSkills.map((skill) => (
                <span
                  key={skill}
                  className="inline-flex items-center gap-1 rounded-md border border-border bg-card px-2 py-1 text-xs text-foreground"
                >
                  <Check aria-hidden="true" strokeWidth={1.5} className="size-3 text-primary" />
                  <span>{skill}</span>
                </span>
              ))}
              <span className="inline-flex items-center rounded-md border border-dashed border-border px-2 py-1 text-xs text-muted-foreground">
                + Terraform
              </span>
            </div>
          </div>

          <div className="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-border pt-4 text-xs">
            <span className="inline-flex items-center gap-2 text-muted-foreground">
              <FileText aria-hidden="true" strokeWidth={1.5} className="size-4" />
              <span className="font-mono tabular-nums">My Career · Preparing · Resume v3</span>
            </span>
            <Link
              href="/explore"
              className="inline-flex items-center gap-1 font-medium text-primary hover:underline underline-offset-4"
            >
              <span>Inspect live listings</span>
              <ArrowRight aria-hidden="true" strokeWidth={1.5} className="size-3.5" />
            </Link>
          </div>
        </div>
      </section>

      <section aria-labelledby="how-it-works" className="border-y border-border bg-card">
        <div className="mx-auto max-w-7xl px-4 py-14 sm:px-6 lg:px-8">
          <h2 id="how-it-works" className="text-2xl font-medium tracking-[-0.015em] text-foreground">
            From search to application
          </h2>
          <div className="mt-8 grid gap-8 md:grid-cols-3 md:gap-10">
            {steps.map(({ icon: Icon, title, description }, index) => (
              <div key={title} className="border-l border-border pl-4">
                <div className="mb-3 flex items-center gap-2.5 text-muted-foreground">
                  <Icon aria-hidden="true" strokeWidth={1.5} className="size-4" />
                  <span className="font-mono text-xs tabular-nums">0{index + 1}</span>
                </div>
                <h3 className="text-base font-medium text-foreground">{title}</h3>
                <p className="mt-2 text-sm leading-relaxed text-muted-foreground">{description}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      <section className="mx-auto flex max-w-7xl flex-col gap-5 px-4 py-12 sm:flex-row sm:items-center sm:justify-between sm:px-6 lg:px-8">
        <div>
          <h2 className="text-xl font-medium tracking-[-0.01em] text-foreground">
            Ready to review today’s openings
          </h2>
          <p className="mt-1.5 text-sm text-muted-foreground">
            Start with the live feed and adjust filters or upload a resume whenever needed
          </p>
        </div>
        <Link
          href="/explore"
          className="inline-flex min-h-11 shrink-0 items-center gap-2 self-start rounded-lg px-2 text-sm font-medium text-primary underline-offset-4 hover:underline sm:self-auto"
        >
          Find jobs <ArrowRight aria-hidden="true" strokeWidth={1.5} className="size-4" />
        </Link>
      </section>
    </div>
  );
}
