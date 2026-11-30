'use client';

import { useEffect, useRef } from 'react';

// Inner list scroll positions are separate from the document scroll Next restores.
export function useListScroll(key: string, ready: boolean) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!ready || !ref.current) return;
    try {
      ref.current.scrollTop = Number(sessionStorage.getItem(`hireme:list:${key}`)) || 0;
    } catch { /* Storage is optional. */ }
  }, [key, ready]);
  const rememberScroll = () => {
    if (!ref.current) return;
    try { sessionStorage.setItem(`hireme:list:${key}`, String(ref.current.scrollTop)); } catch { /* Storage is optional. */ }
  };
  return { ref, rememberScroll };
}
