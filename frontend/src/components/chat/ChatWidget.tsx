'use client';

import React, { useEffect, useRef, useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import {
  ArrowUp,
  ArrowUpRight,
  Briefcase,
  ChevronDown,
  Compass,
  MessageSquareText,
  RotateCcw,
  Square,
} from 'lucide-react';
import { useChat } from '@/context/ChatContext';
import { ChatMessageItem } from '@/types/job';
import { ChatMarkdown } from '@/components/chat/ChatMarkdown';

function MessageBubble({ msg }: { msg: ChatMessageItem }) {
  if (msg.role === 'user') {
    return (
      <div className="flex justify-end">
        <div className="max-w-[85%] bg-primary text-primary-foreground px-3.5 py-2.5 rounded-2xl rounded-br-sm text-sm leading-relaxed whitespace-pre-wrap break-words shadow-xs">
          {msg.content}
        </div>
      </div>
    );
  }

  const bubbleTone = msg.isError
    ? 'bg-destructive/10 border-destructive/30 text-foreground'
    : 'bg-secondary/75 border-border text-foreground';

  return (
    <div className="flex justify-start">
      <div
        className={`max-w-[92%] border px-3.5 py-2.5 rounded-2xl rounded-bl-sm text-sm leading-relaxed overflow-hidden ${bubbleTone}`}
      >
        {msg.isStreaming && !msg.content ? (
          <div
            className="flex items-center gap-1.5 py-1 px-0.5"
            aria-label="Generating response"
          >
            <span
              className="w-1.5 h-1.5 rounded-full bg-muted-foreground/75 animate-pulse"
              style={{ animationDelay: '0ms' }}
            />
            <span
              className="w-1.5 h-1.5 rounded-full bg-muted-foreground/75 animate-pulse"
              style={{ animationDelay: '160ms' }}
            />
            <span
              className="w-1.5 h-1.5 rounded-full bg-muted-foreground/75 animate-pulse"
              style={{ animationDelay: '320ms' }}
            />
          </div>
        ) : (
          <ChatMarkdown content={msg.content} />
        )}
      </div>
    </div>
  );
}

export function ChatWidget() {
  const {
    isOpen,
    setIsOpen,
    toggleChat,
    activeJob,
    includeActiveJob,
    setIncludeActiveJob,
    messages,
    isStreaming,
    chatStatus,
    sendMessage,
    stopStreaming,
    clearMessages,
  } = useChat();

  const [inputValue, setInputValue] = useState('');
  const scrollRef = useRef<HTMLDivElement>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  const lastMessageContent = messages[messages.length - 1]?.content ?? '';

  // Close panel on Escape key
  useEffect(() => {
    if (!isOpen) return;
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setIsOpen(false);
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [isOpen, setIsOpen]);

  // Auto-scroll viewport as messages or streaming tokens arrive
  useEffect(() => {
    if (!isOpen) return;
    const container = scrollRef.current;
    if (!container) return;
    container.scrollTo({
      top: container.scrollHeight,
      behavior: isStreaming ? 'auto' : 'smooth',
    });
  }, [isOpen, messages.length, lastMessageContent, isStreaming]);

  // Focus composer on desktop when opened
  useEffect(() => {
    if (!isOpen) return;
    if (
      typeof window !== 'undefined' &&
      window.matchMedia('(min-width: 640px)').matches
    ) {
      textareaRef.current?.focus();
    }
  }, [isOpen]);

  const adjustTextareaHeight = (el: HTMLTextAreaElement | null) => {
    if (!el) return;
    el.style.height = 'auto';
    el.style.height = `${Math.min(el.scrollHeight, 120)}px`;
  };

  const handleInputChange = (event: React.ChangeEvent<HTMLTextAreaElement>) => {
    setInputValue(event.target.value);
    adjustTextareaHeight(event.target);
  };

  const handleSubmit = () => {
    const trimmed = inputValue.trim();
    if (!trimmed || isStreaming) return;
    setInputValue('');
    if (textareaRef.current) {
      textareaRef.current.style.height = 'auto';
    }
    void sendMessage(trimmed);
  };

  const handleKeyDown = (event: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (
      event.key === 'Enter' &&
      !event.shiftKey &&
      !event.nativeEvent.isComposing
    ) {
      event.preventDefault();
      handleSubmit();
    }
  };

  const handleStarterPrompt = (prompt: string) => {
    if (isStreaming) return;
    void sendMessage(prompt);
  };

  const starterPrompts =
    activeJob && includeActiveJob
      ? [
          `Break down total compensation for this ${activeJob.company.name} role`,
          `Evaluate my skill fit & gaps for ${activeJob.title}`,
          `What does the interview loop at ${activeJob.company.name} look like?`,
          `How should I negotiate an offer for this role?`,
        ]
      : [
          'Compare L4/L5 SWE compensation at Google vs Amazon',
          'How do RSU vesting schedules differ across Big Tech?',
          'What backend skills carry the highest pay leverage right now?',
          'Give me a script to negotiate a competing tech offer',
        ];

  const isConfigured = Boolean(chatStatus?.configured);

  return (
    <>
      {/* Collapsed Floating Button */}
      <AnimatePresence>
        {!isOpen && (
          <motion.div
            key="copilot-launcher"
            initial={{ opacity: 0, scale: 0.85 }}
            animate={{ opacity: 1, scale: 1 }}
            exit={{ opacity: 0, scale: 0.85 }}
            transition={{ duration: 0.16 }}
            className="fixed bottom-6 right-6 z-50 group flex items-center"
          >
            <span className="hidden sm:inline-flex pointer-events-none mr-3 px-3 py-1.5 rounded-lg bg-card text-foreground text-xs font-medium border border-border shadow-md whitespace-nowrap opacity-0 translate-x-1 group-hover:opacity-100 group-hover:translate-x-0 transition-[opacity,transform] duration-150">
              Ask Copilot
            </span>

            <motion.button
              type="button"
              onClick={toggleChat}
              whileHover={{ scale: 1.05 }}
              whileTap={{ scale: 0.94 }}
              aria-label="Open HireMe Copilot"
              className="relative w-14 h-14 rounded-full bg-primary hover:bg-primary/90 text-primary-foreground shadow-lg border border-border/20 flex items-center justify-center cursor-pointer transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background"
            >
              <MessageSquareText className="w-6 h-6" />
              {activeJob && (
                <span
                  title={`Role context ready: ${activeJob.title}`}
                  className="absolute top-0 right-0 w-3.5 h-3.5 rounded-full bg-emerald-500 ring-2 ring-background"
                />
              )}
            </motion.button>
          </motion.div>
        )}
      </AnimatePresence>

      {/* Expanded Side Panel */}
      <AnimatePresence>
        {isOpen && (
          <motion.aside
            key="copilot-panel"
            role="dialog"
            aria-label="HireMe Copilot"
            initial={{ opacity: 0, y: 16, scale: 0.96 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: 16, scale: 0.96 }}
            transition={{ type: 'spring', stiffness: 380, damping: 30 }}
            style={{ transformOrigin: 'bottom right' }}
            className="fixed bottom-4 right-4 sm:bottom-6 sm:right-6 z-50 w-[calc(100vw-2rem)] sm:w-[415px] h-[min(600px,calc(100vh-5rem))] rounded-2xl bg-card/95 shadow-2xl border border-border flex flex-col overflow-hidden"
          >
            {/* Header */}
            <div className="px-4 py-3 border-b border-border bg-card/80 flex items-center justify-between gap-3 shrink-0">
              <div className="flex items-center gap-2.5 min-w-0">
                <div className="w-8 h-8 rounded-lg bg-primary text-primary-foreground flex items-center justify-center shrink-0 shadow-xs">
                  <Compass className="w-4 h-4" />
                </div>
                <div className="min-w-0">
                  <h2 className="text-sm font-semibold text-foreground leading-tight truncate">
                    HireMe Copilot
                  </h2>
                  <div className="flex items-center gap-1.5 mt-0.5">
                    <span
                      className={`w-1.5 h-1.5 rounded-full shrink-0 ${
                        isConfigured ? 'bg-emerald-500' : 'bg-amber-500'
                      }`}
                    />
                    <span className="text-xs text-muted-foreground truncate">
                      {isConfigured ? 'NVIDIA NIM Ready' : 'API Key Pending'}
                    </span>
                  </div>
                </div>
              </div>

              <div className="flex items-center gap-1 shrink-0">
                {messages.length > 0 && (
                  <button
                    type="button"
                    onClick={clearMessages}
                    title="Reset conversation"
                    aria-label="Reset conversation"
                    className="w-10 h-10 rounded-lg flex items-center justify-center text-muted-foreground hover:text-foreground hover:bg-secondary/80 transition-colors cursor-pointer"
                  >
                    <RotateCcw className="w-4 h-4" />
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => setIsOpen(false)}
                  title="Minimize chat"
                  aria-label="Minimize chat"
                  className="w-10 h-10 rounded-lg flex items-center justify-center text-muted-foreground hover:text-foreground hover:bg-secondary/80 transition-colors cursor-pointer"
                >
                  <ChevronDown className="w-4 h-4" />
                </button>
              </div>
            </div>

            {/* Active Job Context Bar */}
            {activeJob && (
              <div className="px-3.5 py-2 bg-secondary/60 border-b border-border flex items-center justify-between gap-2 text-xs shrink-0">
                <div className="flex items-center gap-2 min-w-0">
                  <Briefcase
                    className={`w-3.5 h-3.5 shrink-0 ${
                      includeActiveJob
                        ? 'text-primary'
                        : 'text-muted-foreground'
                    }`}
                  />
                  {includeActiveJob ? (
                    <span className="truncate font-medium text-foreground">
                      {activeJob.title} · {activeJob.company.name}
                    </span>
                  ) : (
                    <span className="truncate text-muted-foreground">
                      Job context detached
                    </span>
                  )}
                </div>

                <button
                  type="button"
                  onClick={() => setIncludeActiveJob(!includeActiveJob)}
                  className={`shrink-0 px-2.5 py-0.5 rounded-full text-xs font-medium border transition-colors cursor-pointer ${
                    includeActiveJob
                      ? 'bg-primary text-primary-foreground border-primary hover:bg-primary/90'
                      : 'bg-background text-muted-foreground border-border hover:text-foreground hover:bg-secondary'
                  }`}
                >
                  {includeActiveJob ? 'Context On' : 'Attach Role'}
                </button>
              </div>
            )}

            {/* Unconfigured Key Setup Notice */}
            {chatStatus && !chatStatus.configured && (
              <div className="mx-3.5 mt-3 p-3 rounded-xl bg-amber-500/10 border border-amber-500/25 text-xs text-foreground/90 leading-relaxed shrink-0">
                NVIDIA NIM key not configured yet. Add{' '}
                <code className="px-1 py-0.5 rounded bg-amber-500/15 font-mono text-xs text-foreground">
                  NVIDIA_API_KEY=nvapi-...
                </code>{' '}
                in{' '}
                <code className="px-1 py-0.5 rounded bg-amber-500/15 font-mono text-xs text-foreground">
                  .env
                </code>{' '}
                to activate live model responses.
              </div>
            )}

            {/* Message Viewport */}
            <div
              ref={scrollRef}
              className="flex-1 overflow-y-auto panel-scroll-container px-3.5 py-3.5 space-y-3"
            >
              {messages.length === 0 ? (
                <div className="h-full flex flex-col justify-center py-2">
                  <div className="mb-3.5 px-0.5">
                    <h3 className="text-sm font-semibold text-foreground tracking-tight">
                      Role, Company &amp; Compensation Intelligence
                    </h3>
                    <p className="mt-1 text-xs text-muted-foreground leading-relaxed">
                      {activeJob && includeActiveJob
                        ? `Tailored analysis grounded in ${activeJob.company.name}'s ${activeJob.title} listing and your profile.`
                        : 'Benchmarking compensation bands, RSU structures, skill leverage, and negotiation strategy.'}
                    </p>
                  </div>

                  <div className="space-y-2">
                    {starterPrompts.map((prompt) => (
                      <button
                        key={prompt}
                        type="button"
                        disabled={isStreaming}
                        onClick={() => handleStarterPrompt(prompt)}
                        className="w-full text-left px-3 py-2.5 rounded-xl bg-secondary/55 hover:bg-secondary border border-border hover:border-primary/40 text-xs text-foreground transition-colors flex items-center justify-between gap-2.5 cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed group"
                      >
                        <span className="leading-snug">{prompt}</span>
                        <ArrowUpRight className="w-3.5 h-3.5 text-muted-foreground group-hover:text-foreground shrink-0 transition-colors" />
                      </button>
                    ))}
                  </div>
                </div>
              ) : (
                messages.map((msg) => <MessageBubble key={msg.id} msg={msg} />)
              )}
            </div>

            {/* Composer Footer */}
            <div className="p-3 border-t border-border bg-card/90 shrink-0">
              <div className="flex items-end gap-2 rounded-xl bg-background border border-input focus-within:border-ring px-3 py-2 transition-colors">
                <textarea
                  ref={textareaRef}
                  rows={1}
                  maxLength={2000}
                  value={inputValue}
                  onChange={handleInputChange}
                  onKeyDown={handleKeyDown}
                  placeholder={
                    activeJob && includeActiveJob
                      ? `Ask about ${activeJob.company.name} or this role...`
                      : 'Ask about compensation, roles, or negotiation...'
                  }
                  aria-label="Message HireMe Copilot"
                  className="flex-1 max-h-[120px] resize-none bg-transparent text-sm text-foreground placeholder:text-muted-foreground focus:outline-none leading-relaxed py-0.5"
                />

                {isStreaming ? (
                  <button
                    type="button"
                    onClick={stopStreaming}
                    title="Stop generating"
                    aria-label="Stop generating"
                    className="w-10 h-10 rounded-lg bg-secondary hover:bg-destructive/15 text-foreground hover:text-destructive border border-border flex items-center justify-center shrink-0 transition-colors cursor-pointer"
                  >
                    <Square className="w-3.5 h-3.5 fill-current" />
                  </button>
                ) : (
                  <button
                    type="button"
                    onClick={handleSubmit}
                    disabled={!inputValue.trim()}
                    title="Send message"
                    aria-label="Send message"
                    className="w-10 h-10 rounded-lg bg-primary hover:bg-primary/90 text-primary-foreground disabled:opacity-40 disabled:cursor-not-allowed flex items-center justify-center shrink-0 transition-colors cursor-pointer"
                  >
                    <ArrowUp className="w-4 h-4" />
                  </button>
                )}
              </div>

              <p className="mt-1.5 text-center text-xs text-muted-foreground select-none">
                Market estimates &amp; ATS insights · Verify official listing terms
              </p>
            </div>
          </motion.aside>
        )}
      </AnimatePresence>
    </>
  );
}
