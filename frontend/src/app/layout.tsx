import type { Metadata } from 'next';
import { IBM_Plex_Sans, IBM_Plex_Mono } from 'next/font/google';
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

const ibmPlexSans = IBM_Plex_Sans({
  subsets: ['latin'],
  weight: ['400', '500', '600'],
  variable: '--font-ibm-plex-sans',
  display: 'swap',
});

const ibmPlexMono = IBM_Plex_Mono({
  subsets: ['latin'],
  weight: ['400', '500'],
  variable: '--font-ibm-plex-mono',
  display: 'swap',
});

export const metadata: Metadata = {
  title: { default: 'HireMe — Tech jobs from company career pages', template: '%s | HireMe' },
  description:
    'Direct-from-company-portal tech jobs, resume auditing, and interview preparation.',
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
      className={`${ibmPlexSans.variable} ${ibmPlexMono.variable} antialiased`}
    >
      <body
        suppressHydrationWarning
        className="min-h-screen flex flex-col bg-background text-foreground font-sans selection:bg-accent selection:text-accent-foreground"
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
