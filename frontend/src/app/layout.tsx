import type { Metadata } from 'next';
import localFont from 'next/font/local';
import { Geist_Mono } from 'next/font/google';
import './globals.css';
import { ThemeProvider } from '@/components/providers/ThemeProvider';
import { Navbar } from '@/components/layout/Navbar';
import { Footer } from '@/components/layout/Footer';
import { PreferencesProvider } from '@/context/PreferencesContext';
import { ChatProvider } from '@/context/ChatContext';
import { SmoothScroll } from '@/components/providers/SmoothScroll';
import { TooltipProvider } from '@/components/ui/tooltip';
import { Toaster } from '@/components/ui/sonner';
import { LoginModal } from '@/components/auth/LoginModal';
import { AppliedConfirmModal } from '@/components/dashboard/AppliedConfirmModal';
import { ChatWidget } from '@/components/chat/ChatWidget';

const sfProRounded = localFont({
  src: [
    {
      path: './fonts/SF-Pro-Rounded-Regular.otf',
      weight: '400',
      style: 'normal',
    },
    {
      path: './fonts/SF-Pro-Rounded-Medium.otf',
      weight: '500',
      style: 'normal',
    },
    {
      path: './fonts/SF-Pro-Rounded-Semibold.otf',
      weight: '600',
      style: 'normal',
    },
    {
      path: './fonts/SF-Pro-Rounded-Bold.otf',
      weight: '700',
      style: 'normal',
    },
  ],
  variable: '--font-sans',
  display: 'swap',
  fallback: [
    'SF Pro Rounded',
    'SF Pro',
    'SF Pro Text',
    'system-ui',
    '-apple-system',
    'sans-serif',
  ],
});

const geistMono = Geist_Mono({
  variable: '--font-mono',
  subsets: ['latin'],
});

export const metadata: Metadata = {
  title: 'HireMe | Multi-Board Tech Job Aggregator',
  description:
    'Curated tech job aggregator powered by automated direct ATS crawlers and candidate matching.',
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
      className={`${sfProRounded.variable} ${geistMono.variable} antialiased`}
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
          <SmoothScroll>
            <PreferencesProvider>
              <ChatProvider>
                <TooltipProvider>
                  <div className="relative flex flex-col min-h-screen">
                    <Navbar />
                    <main className="flex-1 flex flex-col min-h-0">{children}</main>
                    <Footer />
                  </div>
                  <LoginModal />
                  <AppliedConfirmModal />
                  <ChatWidget />
                  <Toaster richColors position="bottom-left" />
                </TooltipProvider>
              </ChatProvider>
            </PreferencesProvider>
          </SmoothScroll>
        </ThemeProvider>
      </body>
    </html>
  );
}
