'use client';

import { JobPosting } from '@/types/job';
import { Sheet, SheetContent, SheetHeader, SheetTitle } from '@/components/ui/sheet';
import { JobDetailPanel } from '@/components/explore/JobDetailPanel';

interface JobDetailsSheetProps {
  job: JobPosting | null;
  isOpen: boolean;
  onClose: () => void;
}

// Retain the legacy entry point while sharing reporting, saving, and detail content.
export function JobDetailsSheet({ job, isOpen, onClose }: JobDetailsSheetProps) {
  return (
    <Sheet open={isOpen} onOpenChange={open => { if (!open) onClose(); }}>
      <SheetContent className="flex w-full flex-col gap-0 p-0 sm:max-w-2xl">
        <SheetHeader className="sr-only">
          <SheetTitle>{job?.title || 'Job details'}</SheetTitle>
        </SheetHeader>
        <JobDetailPanel key={job?.id} job={job} isLoading={false} />
      </SheetContent>
    </Sheet>
  );
}
