'use client';

import React, { useState, useEffect } from 'react';
import { useTheme } from 'next-themes';
import { Sun, Moon } from 'lucide-react';
import { Button } from '@/components/ui/button';
import {
  Tooltip,
  TooltipTrigger,
  TooltipContent,
} from '@/components/ui/tooltip';

export function ThemeToggle() {
  const { theme, setTheme, resolvedTheme } = useTheme();
  const [mounted, setMounted] = useState(false);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setMounted(true);
  }, []);

  if (!mounted) {
    return (
      <Button
        variant="ghost"
        size="icon"
        className="w-10 h-10 rounded-xl text-muted-foreground hover:text-foreground hover:bg-secondary/60 transition-colors"
        aria-label="Toggle theme"
      >
        <span className="w-5 h-5" />
      </Button>
    );
  }

  const isDark = (resolvedTheme || theme) === 'dark';
  const label = isDark ? 'Switch to Light Mode' : 'Switch to Dark Mode';

  return (
    <Tooltip>
      <TooltipTrigger
        render={
          <Button
            variant="ghost"
            size="icon"
            className="w-10 h-10 rounded-xl text-muted-foreground hover:text-foreground hover:bg-secondary/60 transition-colors"
            onClick={() => setTheme(isDark ? 'light' : 'dark')}
            aria-label={label}
          >
            {isDark ? (
              <Sun className="w-5 h-5" />
            ) : (
              <Moon className="w-5 h-5" />
            )}
          </Button>
        }
      />
      <TooltipContent>
        {label}
      </TooltipContent>
    </Tooltip>
  );
}

export default ThemeToggle;
