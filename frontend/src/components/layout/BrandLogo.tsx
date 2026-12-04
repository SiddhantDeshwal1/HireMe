import { cn } from '@/lib/utils';

/** Shared wordmark with the 2px vertical dossier rule signature. */
export function BrandLogo({ className }: { className?: string }) {
  return (
    <span
      translate="no"
      className={cn('inline-flex items-center gap-2 text-[17px] font-semibold leading-none tracking-[-0.015em] text-foreground', className)}
    >
      <span aria-hidden="true" className="h-4 w-0.5 rounded-none bg-primary" />
      <span>HireMe</span>
    </span>
  );
}
