import { cn } from '@/lib/utils';

/** Shared wordmark; keep the product name readable at every header size. */
export function BrandLogo({ className }: { className?: string }) {
  return (
    <span translate="no" className={cn('inline-flex items-baseline text-xl font-bold tracking-[-0.045em] text-foreground', className)}>
      Hire<span className="text-primary">Me</span><span aria-hidden="true" className="ml-0.5 text-primary">.</span>
    </span>
  );
}
