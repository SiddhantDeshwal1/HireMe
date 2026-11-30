import Link from 'next/link';
import { ArrowRight, Bookmark, ListFilter, ExternalLink } from 'lucide-react';

const steps = [
  {
    icon: ListFilter,
    title: 'Start with your criteria',
    description: 'Filter by role, location, experience, work arrangement, and salary. Change your search whenever you need to.',
  },
  {
    icon: Bookmark,
    title: 'Keep a shortlist',
    description: 'Save jobs you want to revisit. Read the requirements and compare the details before applying.',
  },
  {
    icon: ExternalLink,
    title: 'Apply on the company site',
    description: 'Follow the listing to the employer’s application page. Confirm when you have applied to keep a record in HireMe.',
  },
];

export default function LandingPage() {
  return (
    <div className="w-full">
      <section className="mx-auto grid w-full max-w-7xl gap-10 px-4 py-16 sm:px-6 sm:py-24 lg:grid-cols-[1.4fr_1fr] lg:items-end lg:gap-20 lg:px-8">
        <div>
          <p className="mb-5 text-sm font-medium text-muted-foreground">A place to find your next role</p>
          <h1 className="max-w-3xl text-4xl font-semibold leading-[1.12] tracking-tight text-foreground sm:text-5xl lg:text-6xl">
            Tech jobs from company career pages.
          </h1>
          <p className="mt-6 max-w-xl text-base leading-relaxed text-muted-foreground sm:text-lg">
            Search openings, keep a shortlist, and apply directly with the employer.
            Set your preferences when you want a more focused search.
          </p>
          <div className="mt-8 flex flex-wrap items-center gap-3">
            <Link href="/explore" className="inline-flex min-h-11 items-center justify-center gap-2 rounded-lg bg-primary px-5 py-3 text-sm font-medium text-primary-foreground transition-colors hover:bg-primary/90">
              Browse jobs <ArrowRight aria-hidden="true" className="size-4" />
            </Link>
            <Link href="/onboarding" className="inline-flex min-h-11 items-center justify-center rounded-lg border border-border bg-card px-5 py-3 text-sm font-medium text-foreground transition-colors hover:bg-secondary">
              Set job preferences
            </Link>
          </div>
        </div>
        <aside className="border-l-2 border-border pl-6 lg:mb-1">
          <h2 className="text-base font-semibold text-foreground">Know where you’re applying</h2>
          <p className="mt-3 text-sm leading-relaxed text-muted-foreground">
            HireMe collects listings from company career portals and links back to their application pages.
            Review the employer’s site for the latest availability and requirements.
          </p>
          <p className="mt-4 text-sm leading-relaxed text-muted-foreground">
            Found an expired opening? Report it from the job details.
          </p>
        </aside>
      </section>

      <section aria-labelledby="how-it-works" className="border-y border-border bg-card">
        <div className="mx-auto max-w-7xl px-4 py-12 sm:px-6 lg:px-8">
          <h2 id="how-it-works" className="text-2xl font-semibold tracking-tight">From search to application</h2>
          <div className="mt-8 grid gap-8 md:grid-cols-3 md:gap-10">
            {steps.map(({ icon: Icon, title, description }, index) => (
              <div key={title}>
                <div className="mb-4 flex items-center gap-3 text-muted-foreground">
                  <Icon aria-hidden="true" className="size-5" />
                  <span className="text-xs tabular-nums">0{index + 1}</span>
                </div>
                <h3 className="text-base font-semibold">{title}</h3>
                <p className="mt-2 text-sm leading-relaxed text-muted-foreground">{description}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      <section className="mx-auto flex max-w-7xl flex-col gap-5 px-4 py-12 sm:flex-row sm:items-center sm:justify-between sm:px-6 lg:px-8">
        <div>
          <h2 className="text-xl font-semibold tracking-tight">Already know what you’re looking for?</h2>
          <p className="mt-2 text-sm text-muted-foreground">Start searching. You can add a resume or adjust your preferences later.</p>
        </div>
        <Link href="/explore" className="inline-flex min-h-11 shrink-0 items-center gap-2 self-start rounded-lg px-2 text-sm font-medium text-primary underline-offset-4 hover:underline sm:self-auto">
          Find jobs <ArrowRight aria-hidden="true" className="size-4" />
        </Link>
      </section>
    </div>
  );
}
