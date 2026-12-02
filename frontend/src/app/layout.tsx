import type { Metadata } from 'next';
import './globals.css';
import { ThemeProvider } from '@/components/providers/ThemeProvider';
import { Navbar } from '@/components/layout/Navbar';
import { OnboardingGate } from '@/components/layout/OnboardingGate';
import { Footer } from '@/components/layout/Footer';
import { PreferencesProvider } from '@/context/PreferencesContext';
import { ChatProvider } from '@/context/ChatContext';
import { TooltipProvider } from '@/components/ui/tooltip';
import { Toaster } from '@/components/ui/sonner';
import { LoginModal } from '@/components/auth/LoginModal';
import { AppliedConfirmModal } from '@/components/layout/AppliedConfirmModal';
import { LazyChatWidget } from '@/components/chat/LazyChatWidget';

export const metadata: Metadata = {
  title: { default: 'HireMe — Tech jobs from company career pages', template: '%s | HireMe' },
  description:
    'Browse tech jobs, filter by your preferences, save roles, and track your applications.',
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html
      lang="en"
      suppressHydrationWarning
      className="antialiased"
    >
      <body
        suppressHydrationWarning
        className="min-h-screen flex flex-col bg-background text-foreground font-sans selection:bg-navy-500/20 selection:text-navy-700"
      >
        <ThemeProvider
          attribute="class"
          defaultTheme="system"
          enableSystem
          disableTransitionOnChange
        >
          <PreferencesProvider>
            <ChatProvider>
              <TooltipProvider>
                <div className="relative flex flex-col min-h-screen">
                  <a href="#main-content" className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-2 focus:z-[100] focus:rounded-md focus:bg-background focus:px-4 focus:py-2 focus:text-foreground focus:shadow-md">Skip to content</a>
                  <OnboardingGate />
                  <Navbar />
                  <main id="main-content" tabIndex={-1} className="flex-1 flex flex-col min-h-0 scroll-mt-16">{children}</main>
                  <Footer />
                </div>
                <LoginModal />
                <AppliedConfirmModal />
                <LazyChatWidget />
                <Toaster richColors position="bottom-left" />
              </TooltipProvider>
            </ChatProvider>
          </PreferencesProvider>
        </ThemeProvider>
      </body>
    </html>
  );
}
