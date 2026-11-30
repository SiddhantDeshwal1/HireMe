'use client';

import React, { useRef, useState } from 'react';
import { useRouter } from 'next/navigation';
import { Loader2 } from 'lucide-react';
import { usePreferences } from '@/context/PreferencesContext';
import { authenticateAccount } from '@/lib/auth';
import { Button } from '@/components/ui/button';
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog';

export function LoginModal() {
  const router = useRouter();
  const { isAuthModalOpen, login, closeAuthModal } = usePreferences();
  const [mode, setMode] = useState<'login' | 'register'>('login');
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [isLoading, setIsLoading] = useState(false);
  const errorRef = useRef<HTMLParagraphElement>(null);

  const handleSubmit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (isLoading) return;
    setError('');
    setIsLoading(true);
    try {
      const user = await authenticateAccount(mode, username, password);
      login(user);
      setPassword('');
      router.push(mode === 'register' ? '/onboarding' : '/explore');
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not sign in. Please try again.');
      requestAnimationFrame(() => errorRef.current?.focus());
    } finally {
      setIsLoading(false);
    }
  };

  return (
    <Dialog open={isAuthModalOpen} onOpenChange={(open) => {
      if (!open && !isLoading) {
        closeAuthModal();
        setError('');
        setPassword('');
      }
    }}>
      <DialogContent className="max-h-[calc(100dvh-2rem)] overflow-y-auto p-6 sm:max-w-md" showCloseButton={!isLoading}>
        <DialogHeader>
          <DialogTitle className="text-xl font-semibold">{mode === 'login' ? 'Sign in to HireMe' : 'Create an account'}</DialogTitle>
          <DialogDescription>Save your preferences and keep track of your applications.</DialogDescription>
        </DialogHeader>
        <form onSubmit={handleSubmit} className="space-y-4" aria-busy={isLoading}>
          <div className="space-y-1.5">
            <label htmlFor="auth-username" className="text-sm font-medium">Username</label>
            <input id="auth-username" name="username" autoComplete="username" autoCapitalize="none" spellCheck={false}
              value={username} onChange={(event) => setUsername(event.target.value)} required minLength={2} maxLength={50}
              className="h-11 w-full rounded-lg border border-input bg-background px-3 text-sm" disabled={isLoading} />
          </div>
          <div className="space-y-1.5">
            <label htmlFor="auth-password" className="text-sm font-medium">Password</label>
            <input id="auth-password" name="password" type="password" autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
              value={password} onChange={(event) => setPassword(event.target.value)} required minLength={mode === 'register' ? 4 : undefined}
              maxLength={100} className="h-11 w-full rounded-lg border border-input bg-background px-3 text-sm" disabled={isLoading}
              aria-describedby={error ? 'auth-error' : undefined} aria-invalid={Boolean(error)} />
          </div>
          {error && <p id="auth-error" ref={errorRef} tabIndex={-1} role="alert" className="rounded-lg border border-destructive/30 bg-destructive/5 p-3 text-sm text-destructive">{error}</p>}
          <Button type="submit" className="h-11 w-full" disabled={isLoading}>
            {isLoading && <Loader2 className="size-4 animate-spin" aria-hidden="true" />}
            {isLoading ? (mode === 'login' ? 'Signing in…' : 'Creating account…') : (mode === 'login' ? 'Sign in' : 'Create account')}
          </Button>
        </form>
        <p className="text-center text-sm text-muted-foreground">
          {mode === 'login' ? 'New to HireMe? ' : 'Already have an account? '}
          <button type="button" disabled={isLoading} onClick={() => {
            setMode(mode === 'login' ? 'register' : 'login');
            setError('');
            setPassword('');
          }} className="font-medium text-foreground underline underline-offset-4 disabled:opacity-50">
            {mode === 'login' ? 'Create an account' : 'Sign in'}
          </button>
        </p>
      </DialogContent>
    </Dialog>
  );
}
