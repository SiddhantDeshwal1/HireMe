'use client';

import React, { useCallback, useId, useMemo, useState } from 'react';
import {
  Play,
  Send,
  RefreshCw,
  Lightbulb,
  Terminal,
  CheckCircle2,
  XCircle,
  Code2,
  Sliders,
  FileCode,
  Clock,
  HardDrive,
  ChevronDown,
  AlertTriangle,
  Loader2,
} from 'lucide-react';
import { toast } from 'sonner';
import { Button } from '@/components/ui/button';
import {
  CodeExecutionResult,
  DSAProblem,
  DSATestCase,
} from '@/types/interview';
import {
  asNumber,
  asOptionalString,
  isRecord,
  requestQuestionHint,
  runCodeExecution,
} from '@/lib/interviewApi';

interface InterviewCodingWorkspaceProps {
  interviewId: string;
  problem?: DSAProblem | null;
  onSubmitSolution?: (result: {
    code: string;
    language: string;
    timeComplexity: string;
    spaceComplexity: string;
    approachNotes: string;
    executionResult: CodeExecutionResult;
  }) => void;
  onRequestHint?: () => void | Promise<void>;
  currentHintLevel?: number;
  revealedHints?: string[];
  isRequestingHint?: boolean;
  hintError?: string | null;
  isPaused?: boolean;
  className?: string;
}

type SupportedLanguage = 'python' | 'javascript' | 'typescript' | 'go' | 'java' | 'cpp';

const LANGUAGE_LABELS: Record<SupportedLanguage, string> = {
  python: 'Python 3',
  javascript: 'JavaScript (ES6)',
  typescript: 'TypeScript',
  go: 'Go 1.22',
  java: 'Java 17',
  cpp: 'C++ 20',
};

const DEFAULT_PROBLEM: DSAProblem = {
  id: 'dsa_twosum2',
  title: 'Two Sum II - Input Array Is Sorted',
  difficulty: 'Medium',
  description:
    'Given a 1-indexed array of integers `numbers` that is already sorted in non-decreasing order, find two numbers such that they add up to a specific `target` number.\n\nReturn the indices of the two numbers, `index1` and `index2`, added by one as an integer array `[index1, index2]` of length 2.\n\nThe tests are generated such that there is exactly one solution. You may not use the same element twice. Your solution must use only constant extra space.',
  examples: [
    {
      input: 'numbers = [2, 7, 11, 15], target = 9',
      output: '[1, 2]',
      explanation: 'The sum of 2 and 7 is 9. Therefore index1 = 1, index2 = 2. We return [1, 2].',
    },
    {
      input: 'numbers = [2, 3, 4], target = 6',
      output: '[1, 3]',
      explanation: 'The sum of 2 and 4 is 6. Therefore index1 = 1, index2 = 3. We return [1, 3].',
    },
    {
      input: 'numbers = [-1, 0], target = -1',
      output: '[1, 2]',
      explanation: 'The sum of -1 and 0 is -1. Therefore index1 = 1, index2 = 2. We return [1, 2].',
    },
  ],
  constraints: [
    '2 <= numbers.length <= 3 * 10^4',
    '-1000 <= numbers[i] <= 1000',
    'numbers is sorted in non-decreasing order.',
    '-1000 <= target <= 1000',
    'Exactly one valid solution exists.',
  ],
  hints: [],
  edge_cases: [
    'Negative numbers and zero values',
    'Minimum array length (2 elements)',
    'Duplicate values summing to target',
  ],
  starter_code: {
    python: `class Solution:\n    def twoSum(self, numbers: list[int], target: int) -> list[int]:\n        # Write your solution here\n        pass\n`,
    javascript: `/**\n * @param {number[]} numbers\n * @param {number} target\n * @return {number[]}\n */\nvar twoSum = function(numbers, target) {\n  // Write your solution here\n};\n`,
    typescript: `function twoSum(numbers: number[], target: number): number[] {\n  // Write your solution here\n  return [];\n}\n`,
    go: `package main\n\nfunc twoSum(numbers []int, target int) []int {\n    // Write your solution here\n    return []int{}\n}\n`,
    java: `class Solution {\n    public int[] twoSum(int[] numbers, int target) {\n        // Write your solution here\n        return new int[]{};\n    }\n}\n`,
    cpp: `#include <vector>\nusing namespace std;\n\nclass Solution {\npublic:\n    vector<int> twoSum(vector<int>& numbers, int target) {\n        // Write your solution here\n        return {};\n    }\n};\n`,
  },
  test_cases: [
    {
      input: 'numbers = [2,7,11,15], target = 9',
      expected_output: '[1, 2]',
      is_hidden: false,
      description: 'Standard positive numbers pair',
    },
    {
      input: 'numbers = [2,3,4], target = 6',
      expected_output: '[1, 3]',
      is_hidden: false,
      description: 'First and third numbers sum to target',
    },
    {
      input: 'numbers = [-1,0], target = -1',
      expected_output: '[1, 2]',
      is_hidden: false,
      description: 'Negative and zero boundary case',
    },
  ],
};

const COMMON_COMPLEXITIES = [
  'O(1)',
  'O(log n)',
  'O(n)',
  'O(n log n)',
  'O(n^2)',
  'O(2^n)',
];

export function InterviewCodingWorkspace({
  interviewId,
  problem = DEFAULT_PROBLEM,
  onSubmitSolution,
  onRequestHint,
  currentHintLevel = 0,
  revealedHints = [],
  isRequestingHint = false,
  hintError = null,
  isPaused = false,
  className = '',
}: InterviewCodingWorkspaceProps) {
  const activeProblem = problem || DEFAULT_PROBLEM;
  const initialLang: SupportedLanguage = 'python';

  const visibleTestCases = useMemo(
    () => activeProblem.test_cases.filter((t) => !t.is_hidden),
    [activeProblem.test_cases]
  );

  const [language, setLanguage] = useState<SupportedLanguage>(initialLang);
  const [code, setCode] = useState<string>(
    activeProblem.starter_code?.[initialLang] || `// Write your solution here\n`
  );
  const [localHintLevel, setLocalHintLevel] = useState(currentHintLevel);
  const [localHints, setLocalHints] = useState<string[]>([]);
  const [localHintLoading, setLocalHintLoading] = useState(false);
  const [localHintError, setLocalHintError] = useState<string | null>(null);
  const [timeComplexity, setTimeComplexity] = useState('O(n)');
  const [spaceComplexity, setSpaceComplexity] = useState('O(1)');
  const [approachNotes, setApproachNotes] = useState('');
  const [activeConsoleTab, setActiveConsoleTab] = useState<'tests' | 'custom' | 'terminal'>('tests');
  const [customInput, setCustomInput] = useState('numbers = [1, 2, 4, 7, 11], target = 15');
  const [isRunning, setIsRunning] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [executionResult, setExecutionResult] = useState<CodeExecutionResult | null>(null);

  const effectiveHintLevel = onRequestHint ? currentHintLevel : localHintLevel;
  const effectiveHints = onRequestHint ? revealedHints : localHints;
  const effectiveHintLoading = onRequestHint ? isRequestingHint : localHintLoading;
  const effectiveHintError = onRequestHint ? hintError : localHintError;
  const maxHintsCount = Math.max(activeProblem.hints.length, 3, effectiveHintLevel);

  const displayedHints = useMemo(() => {
    const count = Math.max(effectiveHintLevel, effectiveHints.length);
    const items: string[] = [];
    for (let i = 0; i < count; i++) {
      const text = effectiveHints[i] ?? activeProblem.hints[i] ?? '';
      if (text.trim()) {
        items.push(text);
      } else if (i < effectiveHintLevel) {
        items.push(`Hint level ${i + 1} revealed (tracked by evaluator).`);
      }
    }
    return items;
  }, [activeProblem.hints, effectiveHintLevel, effectiveHints]);

  // Generate unique IDs for form elements
  const langSelectId = useId();
  const timeComplexityId = useId();
  const spaceComplexityId = useId();
  const approachNotesId = useId();
  const customInputId = useId();

  // Handle language switch
  const handleLanguageChange = (newLang: SupportedLanguage) => {
    setLanguage(newLang);
    const starter = activeProblem.starter_code?.[newLang];
    if (starter) {
      setCode(starter);
    }
  };

  // Reset code to starter template
  const handleResetCode = () => {
    const starter = activeProblem.starter_code?.[language];
    if (starter) {
      setCode(starter);
    }
  };

  // Reveal next hint via server-authoritative endpoint
  const handleRevealHint = async () => {
    if (isPaused || effectiveHintLoading || effectiveHintLevel >= maxHintsCount) return;
    if (onRequestHint) {
      await onRequestHint();
      return;
    }

    setLocalHintLoading(true);
    setLocalHintError(null);
    try {
      const rawRes: unknown = await requestQuestionHint(interviewId);
      const rec = isRecord(rawRes) ? rawRes : {};
      const nextLevel = asNumber(rec.hint_level, localHintLevel + 1);
      const hintText = asOptionalString(rec.hint_text) ?? asOptionalString(rec.hint);
      setLocalHintLevel(nextLevel);
      if (hintText && hintText.trim()) {
        setLocalHints((prev) => {
          const next = [...prev];
          const idx = Math.max(0, nextLevel - 1);
          next[idx] = hintText.trim();
          return next;
        });
      }
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Failed to load hint from server.';
      setLocalHintError(msg);
      toast.error(msg);
    } finally {
      setLocalHintLoading(false);
    }
  };

  // Handle Tab key in editor
  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Tab') {
      e.preventDefault();
      const target = e.currentTarget;
      const start = target.selectionStart;
      const end = target.selectionEnd;
      const tabSpaces = '    '; // 4 spaces

      const updated = code.substring(0, start) + tabSpaces + code.substring(end);
      setCode(updated);

      // Restore cursor position after inserted spaces
      requestAnimationFrame(() => {
        target.selectionStart = target.selectionEnd = start + tabSpaces.length;
      });
    }
  };

  // Line numbers calculation
  const linesCount = useMemo(() => {
    return Math.max(1, code.split('\n').length);
  }, [code]);

  // Execute Code against visible test cases
  const handleRunCode = useCallback(async () => {
    if (isPaused) return;
    setIsRunning(true);
    setActiveConsoleTab('tests');
    try {
      const result = await runCodeExecution(interviewId, {
        problem_id: activeProblem.id,
        code,
        language,
        test_cases: visibleTestCases,
        is_submission: false,
        stated_time_complexity: timeComplexity,
        stated_space_complexity: spaceComplexity,
        approach_explanation: approachNotes || undefined,
      });
      setExecutionResult(result);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Failed to run code against test cases.');
    } finally {
      setIsRunning(false);
    }
  }, [
    isPaused,
    interviewId,
    activeProblem.id,
    visibleTestCases,
    code,
    language,
    timeComplexity,
    spaceComplexity,
    approachNotes,
  ]);

  // Run Custom Test
  const handleRunCustomTest = useCallback(async () => {
    if (isPaused) return;
    setIsRunning(true);
    setActiveConsoleTab('custom');
    try {
      const customTestCase: DSATestCase = {
        input: customInput,
        expected_output: 'Custom input execution',
        is_hidden: false,
      };
      const result = await runCodeExecution(interviewId, {
        problem_id: activeProblem.id,
        code,
        language,
        custom_input: customInput,
        test_cases: [customTestCase, ...visibleTestCases],
        is_submission: false,
        stated_time_complexity: timeComplexity,
        stated_space_complexity: spaceComplexity,
        approach_explanation: approachNotes || undefined,
      });
      setExecutionResult(result);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Failed to run custom input.');
    } finally {
      setIsRunning(false);
    }
  }, [
    isPaused,
    interviewId,
    activeProblem.id,
    visibleTestCases,
    code,
    language,
    customInput,
    timeComplexity,
    spaceComplexity,
    approachNotes,
  ]);

  // Submit Solution (server evaluates visible + hidden tests)
  const handleSubmitSolution = useCallback(async () => {
    if (isPaused) return;
    setIsSubmitting(true);
    setActiveConsoleTab('tests');
    try {
      const result = await runCodeExecution(interviewId, {
        problem_id: activeProblem.id,
        code,
        language,
        test_cases: visibleTestCases,
        is_submission: true,
        stated_time_complexity: timeComplexity,
        stated_space_complexity: spaceComplexity,
        approach_explanation: approachNotes || undefined,
      });
      setExecutionResult(result);

      onSubmitSolution?.({
        code,
        language,
        timeComplexity,
        spaceComplexity,
        approachNotes,
        executionResult: result,
      });
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Failed to submit code solution.');
    } finally {
      setIsSubmitting(false);
    }
  }, [
    isPaused,
    interviewId,
    activeProblem.id,
    code,
    language,
    visibleTestCases,
    timeComplexity,
    spaceComplexity,
    approachNotes,
    onSubmitSolution,
  ]);

  const difficultyBadgeColor =
    activeProblem.difficulty === 'Easy'
      ? 'bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border-emerald-500/20'
      : activeProblem.difficulty === 'Medium'
        ? 'bg-amber-500/10 text-amber-600 dark:text-amber-400 border-amber-500/20'
        : 'bg-rose-500/10 text-rose-600 dark:text-rose-400 border-rose-500/20';

  return (
    <div className={`flex flex-col lg:flex-row h-full w-full rounded-2xl border border-border bg-card shadow-sm overflow-hidden ${className}`}>
      {/* ================= LEFT PANE: Problem Statement, Specs, Hints, & Approach ================= */}
      <div className="w-full lg:w-1/2 flex flex-col border-b lg:border-b-0 lg:border-r border-border bg-muted/10 max-h-[65vh] lg:max-h-none overflow-y-auto">
        <div className="sticky top-0 z-10 flex items-center justify-between border-b border-border bg-card px-5 py-3">
          <div className="flex items-center gap-2.5">
            <Code2 className="h-4 w-4 text-primary" />
            <span className="font-semibold text-sm text-foreground">Algorithmic Problem Specification</span>
          </div>
          <span className={`rounded-full border px-2.5 py-0.5 text-xs font-semibold ${difficultyBadgeColor}`}>
            {activeProblem.difficulty}
          </span>
        </div>

        <div className="p-5 space-y-6">
          {/* Problem Title & Description */}
          <div className="space-y-2">
            <h3 className="text-lg font-bold tracking-tight text-foreground">{activeProblem.title}</h3>
            <p className="text-xs sm:text-sm text-muted-foreground whitespace-pre-line leading-relaxed">
              {activeProblem.description}
            </p>
          </div>

          {/* Examples */}
          <div className="space-y-3">
            <h4 className="text-xs font-bold uppercase tracking-wider text-muted-foreground">Examples</h4>
            <div className="space-y-3">
              {activeProblem.examples.map((example, idx) => (
                <div key={idx} className="rounded-xl border border-border bg-card p-3.5 space-y-2 text-xs">
                  <div className="flex items-start gap-2">
                    <span className="font-semibold text-foreground shrink-0">Example {idx + 1}:</span>
                  </div>
                  <div className="rounded-md bg-muted/60 p-2 font-mono text-xs space-y-1">
                    <div>
                      <span className="text-muted-foreground">Input: </span>
                      <span className="text-foreground">{example.input}</span>
                    </div>
                    <div>
                      <span className="text-muted-foreground">Output: </span>
                      <span className="text-primary font-semibold">{example.output}</span>
                    </div>
                  </div>
                  {example.explanation && (
                    <p className="text-xs text-muted-foreground italic">
                      <span className="font-medium not-italic text-foreground">Explanation: </span>
                      {example.explanation}
                    </p>
                  )}
                </div>
              ))}
            </div>
          </div>

          {/* Constraints */}
          <div className="space-y-2">
            <h4 className="text-xs font-bold uppercase tracking-wider text-muted-foreground">Constraints</h4>
            <ul className="list-disc list-inside space-y-1 text-xs text-muted-foreground">
              {activeProblem.constraints.map((constraint, idx) => (
                <li key={idx}>
                  <code className="rounded bg-muted px-1.5 py-0.5 font-mono text-xs text-foreground">
                    {constraint}
                  </code>
                </li>
              ))}
            </ul>
          </div>

          {/* Edge Cases */}
          {activeProblem.edge_cases && activeProblem.edge_cases.length > 0 && (
            <div className="space-y-2">
              <h4 className="text-xs font-bold uppercase tracking-wider text-muted-foreground flex items-center gap-1.5">
                <AlertTriangle className="h-3.5 w-3.5 text-amber-500" />
                Consider Edge Cases
              </h4>
              <ul className="space-y-1 text-xs text-muted-foreground">
                {activeProblem.edge_cases.map((edge, idx) => (
                  <li key={idx} className="flex items-start gap-2">
                    <span className="text-amber-500 font-bold">•</span>
                    <span>{edge}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}

          {/* Progressive Hints Section */}
          <div className="rounded-xl border border-border bg-card p-4 space-y-3">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <Lightbulb className="h-4 w-4 text-amber-500" />
                <span className="text-xs font-semibold text-foreground">Progressive Hints</span>
                <span className="text-xs text-muted-foreground font-mono">
                  ({effectiveHintLevel}/{maxHintsCount} revealed)
                </span>
              </div>
              {effectiveHintLevel < maxHintsCount && (
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => void handleRevealHint()}
                  disabled={isPaused || effectiveHintLoading || effectiveHintLevel >= maxHintsCount}
                  className="min-h-10 sm:min-h-0 sm:h-7 text-xs gap-1.5"
                >
                  {effectiveHintLoading ? (
                    <Loader2 className="h-3 w-3 animate-spin text-amber-500" />
                  ) : (
                    <Lightbulb className="h-3 w-3 text-amber-500" />
                  )}
                  <span>
                    {effectiveHintLoading
                      ? 'Requesting...'
                      : `Reveal Hint ${effectiveHintLevel + 1}`}
                  </span>
                </Button>
              )}
            </div>

            {effectiveHintError && (
              <div
                role="alert"
                className="rounded-lg border border-rose-500/30 bg-rose-500/10 p-2.5 text-xs text-rose-700 dark:text-rose-300"
              >
                {effectiveHintError}
              </div>
            )}

            {displayedHints.length === 0 ? (
              <p className="text-xs text-muted-foreground italic">
                Hints are available if you get stuck. Revealing hints is server-tracked for rubric calibration.
              </p>
            ) : (
              <div className="space-y-2 pt-1">
                {displayedHints.map((hint, idx) => (
                  <div key={idx} className="rounded-lg bg-amber-500/10 border border-amber-500/20 p-2.5 text-xs text-amber-950 dark:text-amber-200 space-y-1">
                    <span className="font-semibold text-xs uppercase tracking-wider text-amber-600 dark:text-amber-400">
                      Level {idx + 1} Hint:
                    </span>
                    <p className="whitespace-pre-line leading-relaxed font-sans">{hint}</p>
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Complexity Inputs & Approach Explanation */}
          <div className="rounded-xl border border-border bg-card p-4 space-y-4">
            <div className="flex items-center gap-2">
              <Sliders className="h-4 w-4 text-primary" />
              <h4 className="text-xs font-semibold uppercase tracking-wider text-foreground">
                Your Stated Complexity & Approach
              </h4>
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div className="space-y-1">
                <label htmlFor={timeComplexityId} className="flex items-center gap-1.5 text-xs font-medium text-muted-foreground">
                  <Clock className="h-3.5 w-3.5" />
                  Time Complexity
                </label>
                <div className="relative">
                  <select
                    id={timeComplexityId}
                    value={timeComplexity}
                    onChange={e => setTimeComplexity(e.target.value)}
                    className="w-full appearance-none rounded-lg border border-border bg-background px-3 py-1.5 text-xs font-mono font-medium text-foreground focus:border-primary focus:outline-hidden focus:ring-2 focus:ring-ring/40"
                  >
                    {COMMON_COMPLEXITIES.map(c => (
                      <option key={c} value={c}>
                        {c}
                      </option>
                    ))}
                  </select>
                  <ChevronDown className="pointer-events-none absolute right-2.5 top-2.5 h-3.5 w-3.5 text-muted-foreground" />
                </div>
              </div>

              <div className="space-y-1">
                <label htmlFor={spaceComplexityId} className="flex items-center gap-1.5 text-xs font-medium text-muted-foreground">
                  <HardDrive className="h-3.5 w-3.5" />
                  Space Complexity
                </label>
                <div className="relative">
                  <select
                    id={spaceComplexityId}
                    value={spaceComplexity}
                    onChange={e => setSpaceComplexity(e.target.value)}
                    className="w-full appearance-none rounded-lg border border-border bg-background px-3 py-1.5 text-xs font-mono font-medium text-foreground focus:border-primary focus:outline-hidden focus:ring-2 focus:ring-ring/40"
                  >
                    {COMMON_COMPLEXITIES.map(c => (
                      <option key={c} value={c}>
                        {c}
                      </option>
                    ))}
                  </select>
                  <ChevronDown className="pointer-events-none absolute right-2.5 top-2.5 h-3.5 w-3.5 text-muted-foreground" />
                </div>
              </div>
            </div>

            <div className="space-y-1.5">
              <label htmlFor={approachNotesId} className="text-xs font-medium text-muted-foreground">
                Approach Explanation (before/alongside code)
              </label>
              <textarea
                id={approachNotesId}
                value={approachNotes}
                onChange={e => setApproachNotes(e.target.value)}
                placeholder="Explain your algorithmic intuition, pointers/invariants, and trade-offs..."
                rows={3}
                className="w-full rounded-lg border border-border bg-background p-2.5 text-xs text-foreground placeholder:text-muted-foreground focus:border-primary focus:outline-hidden focus:ring-2 focus:ring-ring/40 resize-y"
              />
            </div>
          </div>
        </div>
      </div>

      {/* ================= RIGHT PANE: Code Editor & Execution Terminal ================= */}
      <div className="w-full lg:w-1/2 flex flex-col bg-card min-h-[540px] lg:h-auto overflow-hidden">
        {/* Editor Toolbar */}
        <div className="flex flex-wrap items-center justify-between border-b border-border bg-muted/30 px-4 py-2.5 gap-2">
          {/* Language Selector */}
          <div className="flex items-center gap-2">
            <FileCode className="h-4 w-4 text-primary" />
            <label htmlFor={langSelectId} className="sr-only">Select Programming Language</label>
            <select
              id={langSelectId}
              value={language}
              onChange={e => handleLanguageChange(e.target.value as SupportedLanguage)}
              className="min-h-10 sm:min-h-0 rounded-lg border border-border bg-card px-2.5 py-1 text-xs font-medium text-foreground focus:border-primary focus:outline-hidden focus:ring-2 focus:ring-ring/40"
            >
              {(Object.keys(LANGUAGE_LABELS) as SupportedLanguage[]).map(lang => (
                <option key={lang} value={lang}>
                  {LANGUAGE_LABELS[lang]}
                </option>
              ))}
            </select>
          </div>

          {/* Action buttons: Reset, Run, Submit */}
          <div className="flex items-center gap-2">
            <Button
              variant="ghost"
              size="sm"
              onClick={handleResetCode}
              className="min-h-10 sm:min-h-0 sm:h-8 px-2 text-xs text-muted-foreground hover:text-foreground gap-1"
              title="Reset code to original starter template"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              <span className="hidden sm:inline">Reset</span>
            </Button>

            <Button
              variant="outline"
              size="sm"
              onClick={handleRunCode}
              disabled={isPaused || isRunning || isSubmitting}
              className="min-h-10 sm:min-h-0 sm:h-8 gap-1.5 text-xs font-medium"
            >
              <Play className="h-3.5 w-3.5 text-emerald-500 fill-emerald-500" />
              <span>{isRunning ? 'Running...' : 'Run Code'}</span>
            </Button>

            <Button
              variant="default"
              size="sm"
              onClick={handleSubmitSolution}
              disabled={isPaused || isRunning || isSubmitting}
              className="min-h-10 sm:min-h-0 sm:h-8 gap-1.5 text-xs font-medium shadow-sm"
            >
              <Send className="h-3.5 w-3.5" />
              <span>{isSubmitting ? 'Evaluating...' : 'Submit Solution'}</span>
            </Button>
          </div>
        </div>

        {/* Code Editor Body with Line Numbers */}
        <div className="relative flex-1 flex overflow-hidden font-mono text-xs sm:text-sm bg-neutral-950 text-neutral-100">
          {/* Line Numbers Column */}
          <div
            aria-hidden="true"
            className="select-none py-3 px-3 text-right bg-neutral-900/80 border-r border-neutral-800 text-neutral-500 font-mono text-xs min-w-[3rem] leading-6"
          >
            {Array.from({ length: linesCount }, (_, i) => (
              <div key={i + 1}>{i + 1}</div>
            ))}
          </div>

          {/* Monospaced Code Textarea */}
          <textarea
            value={code}
            onChange={e => setCode(e.target.value)}
            onKeyDown={handleKeyDown}
            spellCheck={false}
            autoCapitalize="off"
            autoComplete="off"
            className="flex-1 w-full h-full resize-none border-0 bg-transparent py-3 px-4 font-mono text-xs sm:text-sm leading-6 text-neutral-100 focus-visible:outline-hidden focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring selection:bg-primary/30"
            aria-label="Code Editor"
          />
        </div>

        {/* ================= Console / Terminal Split Panel ================= */}
        <div className="h-64 border-t border-border flex flex-col bg-muted/20">
          {/* Console Tabs */}
          <div className="flex items-center justify-between border-b border-border bg-card px-4 py-2 text-xs">
            <div className="flex items-center gap-1">
              <button
                type="button"
                onClick={() => setActiveConsoleTab('tests')}
                className={`min-h-10 sm:min-h-0 flex items-center gap-1.5 rounded-md px-2.5 py-1 font-medium transition-colors ${
                  activeConsoleTab === 'tests'
                    ? 'bg-secondary text-secondary-foreground font-semibold'
                    : 'text-muted-foreground hover:text-foreground'
                }`}
              >
                <CheckCircle2 className="h-3.5 w-3.5 text-primary" />
                <span>Test Cases</span>
                {executionResult && (
                  <span
                    className={`ml-1 rounded px-1.5 py-0.2 text-xs font-bold ${
                      executionResult.passed_tests === executionResult.total_tests
                        ? 'bg-emerald-500/20 text-emerald-600 dark:text-emerald-400'
                        : 'bg-rose-500/20 text-rose-600 dark:text-rose-400'
                    }`}
                  >
                    {executionResult.passed_tests}/{executionResult.total_tests}
                  </span>
                )}
              </button>

              <button
                type="button"
                onClick={() => setActiveConsoleTab('custom')}
                className={`min-h-10 sm:min-h-0 flex items-center gap-1.5 rounded-md px-2.5 py-1 font-medium transition-colors ${
                  activeConsoleTab === 'custom'
                    ? 'bg-secondary text-secondary-foreground font-semibold'
                    : 'text-muted-foreground hover:text-foreground'
                }`}
              >
                <Sliders className="h-3.5 w-3.5 text-primary" />
                <span>Custom Runner</span>
              </button>

              <button
                type="button"
                onClick={() => setActiveConsoleTab('terminal')}
                className={`min-h-10 sm:min-h-0 flex items-center gap-1.5 rounded-md px-2.5 py-1 font-medium transition-colors ${
                  activeConsoleTab === 'terminal'
                    ? 'bg-secondary text-secondary-foreground font-semibold'
                    : 'text-muted-foreground hover:text-foreground'
                }`}
              >
                <Terminal className="h-3.5 w-3.5 text-primary" />
                <span>Output Terminal</span>
              </button>
            </div>

            {executionResult && (
              <div className="flex items-center gap-3 font-mono text-xs text-muted-foreground">
                <span>{executionResult.runtime_ms ?? executionResult.execution_time_ms ?? 0} ms</span>
                {(executionResult.memory_kb != null || executionResult.memory_usage_bytes != null) && (
                  <>
                    <span>•</span>
                    <span>
                      {executionResult.memory_kb ??
                        Math.round((executionResult.memory_usage_bytes ?? 0) / 1024)}{' '}
                      KB
                    </span>
                  </>
                )}
              </div>
            )}
          </div>

          {/* Console Tab Content */}
          <div className="flex-1 overflow-y-auto p-3 text-xs">
            {/* 1. Test Cases View */}
            {activeConsoleTab === 'tests' && (
              <div className="space-y-2">
                {!executionResult ? (
                  <div className="flex flex-col items-center justify-center h-full py-8 text-muted-foreground text-center space-y-1">
                    <Play className="h-6 w-6 text-muted-foreground/50 mb-1" />
                    <p className="font-medium">No tests executed yet</p>
                    <p className="text-xs">Click &ldquo;Run Code&rdquo; to test against test cases or &ldquo;Submit Solution&rdquo; to test against hidden assertions.</p>
                  </div>
                ) : (
                  <div className="space-y-2">
                    {((executionResult.hidden_total ?? 0) > 0 || executionResult.is_submission) && (
                      <div className="rounded-lg border border-border bg-card p-2.5 flex flex-wrap items-center justify-between gap-2 text-xs">
                        <span className="font-semibold text-foreground">
                          Test Execution Summary
                        </span>
                        <div className="flex items-center gap-3 font-mono">
                          {executionResult.visible_total !== undefined && (
                            <span className="text-muted-foreground">
                              Visible:{' '}
                              <strong className="text-foreground">
                                {executionResult.visible_passed ?? 0}/{executionResult.visible_total}
                              </strong>
                            </span>
                          )}
                          <span
                            className={
                              (executionResult.hidden_total ?? 0) > 0 &&
                              executionResult.hidden_passed === executionResult.hidden_total
                                ? 'text-emerald-600 dark:text-emerald-400 font-semibold'
                                : 'text-amber-600 dark:text-amber-400 font-semibold'
                            }
                          >
                            Hidden: {executionResult.hidden_passed ?? 0}/{executionResult.hidden_total ?? 0} passed
                          </span>
                        </div>
                      </div>
                    )}

                    {(executionResult.results ?? executionResult.test_results)
                      ?.filter((res) => !res.is_hidden)
                      .map((res, idx) => (
                      <div
                        key={res.test_case_id ?? res.test_index ?? idx}
                        className={`rounded-lg border p-2.5 space-y-1.5 ${
                          res.passed
                            ? 'border-emerald-500/20 bg-emerald-500/5'
                            : 'border-rose-500/20 bg-rose-500/5'
                        }`}
                      >
                        <div className="flex items-center justify-between">
                          <div className="flex items-center gap-1.5">
                            {res.passed ? (
                              <CheckCircle2 className="h-4 w-4 text-emerald-500" />
                            ) : (
                              <XCircle className="h-4 w-4 text-rose-500" />
                            )}
                            <span className="font-semibold text-foreground">
                              Sample Test {res.test_index ?? idx + 1}
                            </span>
                          </div>
                          <span
                            className={`text-xs font-bold uppercase ${
                              res.passed ? 'text-emerald-600 dark:text-emerald-400' : 'text-rose-600 dark:text-rose-400'
                            }`}
                          >
                            {res.passed ? 'Passed' : 'Failed'}
                          </span>
                        </div>

                        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-xs font-mono pt-1">
                          <div>
                            <span className="text-muted-foreground">Input: </span>
                            <span className="text-foreground">{res.input}</span>
                          </div>
                          <div>
                            <span className="text-muted-foreground">Expected: </span>
                            <span className="text-emerald-600 dark:text-emerald-400">
                              {res.expected ?? res.expected_output}
                            </span>
                          </div>
                          {!res.passed && (
                            <div className="col-span-full space-y-0.5">
                              <div>
                                <span className="text-muted-foreground">Actual: </span>
                                <span className="text-rose-600 dark:text-rose-400">
                                  {res.actual ?? res.actual_output}
                                </span>
                              </div>
                              {(res.error_message ?? res.error) && (
                                <div className="text-rose-600 dark:text-rose-400">
                                  {res.error_message ?? res.error}
                                </div>
                              )}
                            </div>
                          )}
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}

            {/* 2. Custom Test Runner View */}
            {activeConsoleTab === 'custom' && (
              <div className="space-y-3">
                <div className="space-y-1">
                  <label htmlFor={customInputId} className="text-xs font-semibold text-foreground">
                    Custom Input Payload:
                  </label>
                  <textarea
                    id={customInputId}
                    value={customInput}
                    onChange={e => setCustomInput(e.target.value)}
                    placeholder="numbers = [1, 2, 4, 7, 11], target = 15"
                    rows={2}
                    className="w-full rounded-md border border-border bg-background p-2 font-mono text-xs text-foreground focus:border-primary focus:outline-hidden focus:ring-2 focus:ring-ring/40"
                  />
                </div>
                <Button
                  size="sm"
                  onClick={handleRunCustomTest}
                  disabled={isPaused || isRunning || isSubmitting}
                  className="gap-1.5 text-xs min-h-10 sm:min-h-0 sm:h-7"
                >
                  <Play className="h-3 w-3 fill-current" />
                  <span>Run Custom Input</span>
                </Button>
              </div>
            )}

            {/* 3. Output Terminal View */}
            {activeConsoleTab === 'terminal' && (
              <div className="rounded-lg bg-neutral-950 p-3 font-mono text-xs text-neutral-300 min-h-[120px] whitespace-pre-wrap">
                {executionResult ? (
                  <>
                    {executionResult.stdout && <div>{executionResult.stdout}</div>}
                    {executionResult.stderr && (
                      <div className="text-rose-400 mt-1">{executionResult.stderr}</div>
                    )}
                    {executionResult.error && (
                      <div className="text-amber-400 mt-1">[Error] {executionResult.error}</div>
                    )}
                    <div className="text-neutral-500 mt-2">
                      Exit code: {executionResult.exit_code ?? (executionResult.passed_tests === executionResult.total_tests ? 0 : 1)} | Runtime: {executionResult.runtime_ms ?? executionResult.execution_time_ms ?? 0}ms
                    </div>
                  </>
                ) : (
                  <div className="text-neutral-500">
                    Terminal ready. Run code or submit solution to view stdout/stderr streams.
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
