'use client';

import React from 'react';
import Link from 'next/link';
import { motion } from 'framer-motion';
import {
  ArrowRight,
  ShieldCheck,
  Filter,
  Layers,
  Compass,
} from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';

export default function LandingPage() {
  return (
    <div className="flex flex-col items-center overflow-hidden">
      {/* Background radial glow */}
      <div className="absolute top-0 left-1/2 -translate-x-1/2 w-[1000px] h-[550px] bg-gradient-to-b from-violet-600/15 via-indigo-500/10 to-transparent blur-3xl pointer-events-none -z-10" />

      {/* Hero Section */}
      <section className="relative w-full max-w-6xl mx-auto px-4 pt-16 pb-20 sm:pt-24 sm:pb-28 text-center flex flex-col items-center">
        {/* Hero headline */}
        <motion.h1
          initial={{ opacity: 0, y: 16 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.6, delay: 0.1, ease: 'easeOut' }}
          className="text-4xl sm:text-6xl lg:text-7xl font-extrabold tracking-tight max-w-4xl text-foreground leading-[1.08]"
        >
          Verified tech jobs, <span className="bg-gradient-to-r from-violet-400 via-indigo-300 to-cyan-400 bg-clip-text text-transparent">direct</span> from top engineering teams.
        </motion.h1>

        {/* Hero subhead */}
        <motion.p
          initial={{ opacity: 0, y: 16 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.6, delay: 0.2, ease: 'easeOut' }}
          className="mt-6 text-base sm:text-xl text-muted-foreground max-w-2xl leading-relaxed"
        >
          Aggregated straight from official ATS career portals. Zero recruiter reposts, zero duplicate listings, and zero dead links.
        </motion.p>

        {/* CTAs */}
        <motion.div
          initial={{ opacity: 0, y: 16 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.6, delay: 0.3, ease: 'easeOut' }}
          className="mt-8 flex flex-col sm:flex-row items-center gap-4 w-full sm:w-auto"
        >
          <Link href="/onboarding" className="w-full sm:w-auto">
            <motion.div whileHover={{ scale: 1.04 }} whileTap={{ scale: 0.96 }}>
              <Button
                size="lg"
                className="w-full sm:w-auto h-12 px-7 bg-gradient-to-r from-violet-600 via-indigo-600 to-cyan-500 hover:from-violet-500 hover:to-cyan-400 text-white font-semibold text-sm shadow-xl shadow-violet-600/25 gap-2.5 rounded-xl"
              >
                <span>Take Onboarding Questionnaire</span>
                <ArrowRight className="w-4 h-4" />
              </Button>
            </motion.div>
          </Link>

          <Link href="/dashboard" className="w-full sm:w-auto">
            <motion.div whileHover={{ scale: 1.04 }} whileTap={{ scale: 0.96 }}>
              <Button
                variant="outline"
                size="lg"
                className="w-full sm:w-auto h-12 px-6 border-border/80 hover:bg-secondary/60 text-sm font-medium rounded-xl gap-2"
              >
                <Compass className="w-4 h-4 text-violet-400" />
                <span>Explore Live Feed</span>
              </Button>
            </motion.div>
          </Link>
        </motion.div>
      </section>

      {/* Feature Pillars Section */}
      <section className="w-full max-w-6xl mx-auto px-4 py-16 border-t border-border/40">
        <div className="text-center max-w-2xl mx-auto mb-12">
          <h2 className="text-2xl sm:text-3xl font-bold tracking-tight">
            Built for Engineers Who Value Their Time
          </h2>
          <p className="text-sm text-muted-foreground mt-2">
            Most job boards are incentivized to show you as much noise as possible. We are engineered to do the exact opposite.
          </p>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
          <Card className="p-6 bg-card/60 backdrop-blur border-border/60 hover:border-violet-500/40 transition-all rounded-xl group">
            <div className="w-10 h-10 rounded-xl bg-violet-500/10 text-violet-400 flex items-center justify-center mb-4 group-hover:scale-110 transition-transform">
              <Filter className="w-5 h-5" />
            </div>
            <h3 className="text-base font-semibold mb-2">Strict Onboarding Guardrail</h3>
            <p className="text-xs text-muted-foreground leading-relaxed">
              Define your target roles, tech stack, and salary floor upfront. Postings failing your threshold are de-prioritized before you ever see them.
            </p>
          </Card>

          <Card className="p-6 bg-card/60 backdrop-blur border-border/60 hover:border-violet-500/40 transition-all rounded-xl group">
            <div className="w-10 h-10 rounded-xl bg-cyan-500/10 text-cyan-400 flex items-center justify-center mb-4 group-hover:scale-110 transition-transform">
              <Layers className="w-5 h-5" />
            </div>
            <h3 className="text-base font-semibold mb-2">Cross-Platform Deduplication</h3>
            <p className="text-xs text-muted-foreground leading-relaxed">
              When Stripe or Linear post to LinkedIn, Indeed, and Greenhouse within 48h, we merge them into a single record with direct company ATS links.
            </p>
          </Card>

          <Card className="p-6 bg-card/60 backdrop-blur border-border/60 hover:border-violet-500/40 transition-all rounded-xl group">
            <div className="w-10 h-10 rounded-xl bg-emerald-500/10 text-emerald-400 flex items-center justify-center mb-4 group-hover:scale-110 transition-transform">
              <ShieldCheck className="w-5 h-5" />
            </div>
            <h3 className="text-base font-semibold mb-2">Dead Link Telemetry</h3>
            <p className="text-xs text-muted-foreground leading-relaxed">
              Found an expired listing or 404? Click &apos;Report Dead Link&apos; inside the details slide-out panel to instantly trigger automated de-indexing.
            </p>
          </Card>
        </div>
      </section>

      {/* Bottom CTA Banner */}
      <section className="w-full max-w-5xl mx-auto px-4 py-16 my-8 text-center">
        <div className="rounded-3xl glass-panel p-8 sm:p-12 relative overflow-hidden border border-violet-500/30 shadow-2xl">
          <div className="absolute inset-0 bg-gradient-to-r from-violet-600/10 via-indigo-600/10 to-cyan-600/10 pointer-events-none" />
          <h2 className="text-2xl sm:text-4xl font-extrabold tracking-tight mb-3">
            Ready to find your next engineering role?
          </h2>
          <p className="text-sm text-muted-foreground max-w-xl mx-auto mb-6">
            Take 60 seconds to lock in your salary floor, desired stack, and seniority.
            We will do the rest.
          </p>
          <Link href="/onboarding">
            <motion.div whileHover={{ scale: 1.05 }} whileTap={{ scale: 0.95 }} className="inline-block">
              <Button size="lg" className="h-12 px-8 bg-gradient-to-r from-violet-600 to-indigo-600 text-white font-semibold rounded-xl shadow-lg shadow-violet-600/30 text-sm gap-2">
                Start Questionnaire Now
                <ArrowRight className="w-4 h-4" />
              </Button>
            </motion.div>
          </Link>
        </div>
      </section>
    </div>
  );
}
