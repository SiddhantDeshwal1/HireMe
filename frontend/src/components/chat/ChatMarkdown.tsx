'use client';

import React from 'react';

type MarkdownBlock =
  | { type: 'code'; lang: string; code: string }
  | { type: 'table'; headers: string[]; rows: string[][] }
  | { type: 'heading'; level: 1 | 2 | 3 | 4; text: string }
  | { type: 'ul'; items: { text: string; indented: boolean }[] }
  | { type: 'ol'; start: number; items: string[] }
  | { type: 'blockquote'; lines: string[] }
  | { type: 'hr' }
  | { type: 'paragraph'; lines: string[] };

const INLINE_TOKEN_REGEX =
  /`([^`\n]+)`|\[([^\]]+)\]\(([^)\s]+)\)|\*\*\*([^\n]+?)\*\*\*|\*\*([^\n]+?)\*\*|\*([^\s*](?:[^*\n]*[^\s*])?)\*/g;

function isSafeHref(rawUrl: string): boolean {
  const trimmed = rawUrl.trim();
  if (trimmed.startsWith('https://') || trimmed.startsWith('http://')) {
    return true;
  }
  if (trimmed.startsWith('/') && !trimmed.startsWith('//')) {
    return true;
  }
  return false;
}

function renderInline(text: string, keyPrefix: string): React.ReactNode {
  if (!text) return null;

  const nodes: React.ReactNode[] = [];
  let lastIndex = 0;
  let tokenIndex = 0;

  const regex = new RegExp(INLINE_TOKEN_REGEX.source, 'g');
  let match: RegExpExecArray | null = regex.exec(text);

  while (match !== null) {
    if (match.index > lastIndex) {
      nodes.push(text.slice(lastIndex, match.index));
    }

    const tokenKey = `${keyPrefix}-t${tokenIndex}`;
    tokenIndex += 1;

    const inlineCode = match[1];
    const linkLabel = match[2];
    const linkUrl = match[3];
    const boldItalicText = match[4];
    const boldText = match[5];
    const italicText = match[6];

    if (inlineCode !== undefined) {
      nodes.push(
        <code
          key={tokenKey}
          className="px-1.5 py-0.5 rounded bg-muted border border-border/80 font-mono text-[11.5px] text-foreground break-words"
        >
          {inlineCode}
        </code>
      );
    } else if (linkLabel !== undefined && linkUrl !== undefined) {
      const cleanUrl = linkUrl.trim();
      if (isSafeHref(cleanUrl)) {
        nodes.push(
          <a
            key={tokenKey}
            href={cleanUrl}
            target="_blank"
            rel="noopener noreferrer"
            className="font-medium underline underline-offset-2 text-navy-600 dark:text-navy-300 hover:opacity-80 transition-opacity break-all"
          >
            {renderInline(linkLabel, `${tokenKey}-lbl`)}
          </a>
        );
      } else {
        nodes.push(renderInline(linkLabel, `${tokenKey}-txt`));
      }
    } else if (boldItalicText !== undefined) {
      nodes.push(
        <strong key={tokenKey} className="font-semibold italic">
          {renderInline(boldItalicText, `${tokenKey}-bi`)}
        </strong>
      );
    } else if (boldText !== undefined) {
      nodes.push(
        <strong key={tokenKey} className="font-semibold">
          {renderInline(boldText, `${tokenKey}-b`)}
        </strong>
      );
    } else if (italicText !== undefined) {
      nodes.push(
        <em key={tokenKey} className="italic">
          {renderInline(italicText, `${tokenKey}-i`)}
        </em>
      );
    }

    lastIndex = match.index + match[0].length;
    match = regex.exec(text);
  }

  if (lastIndex === 0) {
    return text;
  }

  if (lastIndex < text.length) {
    nodes.push(text.slice(lastIndex));
  }

  return nodes;
}

function parsePipeCells(line: string): string[] {
  let trimmed = line.trim();
  if (trimmed.startsWith('|')) {
    trimmed = trimmed.slice(1);
  }
  if (trimmed.endsWith('|')) {
    trimmed = trimmed.slice(0, -1);
  }
  return trimmed.split('|').map((cell) => cell.trim());
}

function isTableSeparator(line: string): boolean {
  const trimmed = line.trim();
  if (!trimmed.includes('|') || !trimmed.includes('-')) {
    return false;
  }
  const cells = parsePipeCells(trimmed);
  if (cells.length === 0) {
    return false;
  }
  return cells.every((cell) => /^:?-+:?$/.test(cell));
}

function parseBlocks(markdown: string): MarkdownBlock[] {
  const normalized = markdown.replace(/\r\n/g, '\n');
  const lines = normalized.split('\n');
  const blocks: MarkdownBlock[] = [];
  let i = 0;

  while (i < lines.length) {
    const rawLine = lines[i];
    const trimmed = rawLine.trim();

    if (trimmed === '') {
      i += 1;
      continue;
    }

    // 1. Fenced code block (```lang ... ```)
    const fenceMatch = /^```([a-zA-Z0-9_+-]*)\s*$/.exec(trimmed);
    if (fenceMatch) {
      const lang = fenceMatch[1] || '';
      const codeLines: string[] = [];
      i += 1;
      while (i < lines.length && !/^```\s*$/.test(lines[i].trim())) {
        codeLines.push(lines[i]);
        i += 1;
      }
      if (i < lines.length) {
        i += 1; // consume closing fence
      }
      blocks.push({
        type: 'code',
        lang,
        code: codeLines.join('\n'),
      });
      continue;
    }

    // 2. Markdown pipe table
    if (
      trimmed.includes('|') &&
      i + 1 < lines.length &&
      isTableSeparator(lines[i + 1])
    ) {
      const headers = parsePipeCells(rawLine);
      if (headers.length > 0) {
        i += 2; // advance past header and separator
        const rows: string[][] = [];
        while (i < lines.length) {
          const rowLine = lines[i].trim();
          if (
            rowLine === '' ||
            !rowLine.includes('|') ||
            rowLine.startsWith('```') ||
            /^#{1,6}\s+/.test(rowLine)
          ) {
            break;
          }
          if (!isTableSeparator(rowLine)) {
            const rawCells = parsePipeCells(rowLine);
            const normalizedRow = headers.map((_, colIdx) => rawCells[colIdx] ?? '');
            rows.push(normalizedRow);
          }
          i += 1;
        }
        blocks.push({ type: 'table', headers, rows });
        continue;
      }
    }

    // 3. Horizontal rule
    if (/^(?:---|___|\*\*\*)\s*$/.test(trimmed)) {
      blocks.push({ type: 'hr' });
      i += 1;
      continue;
    }

    // 4. Headings (#, ##, ###, ####)
    const headingMatch = /^(#{1,6})\s+(.+?)\s*#*$/.exec(trimmed);
    if (headingMatch) {
      const rawLevel = headingMatch[1].length;
      const level = (rawLevel > 4 ? 4 : rawLevel) as 1 | 2 | 3 | 4;
      blocks.push({
        type: 'heading',
        level,
        text: headingMatch[2],
      });
      i += 1;
      continue;
    }

    // 5. Blockquote
    if (/^>\s?/.test(trimmed)) {
      const quoteLines: string[] = [];
      while (i < lines.length && /^>\s?/.test(lines[i].trim())) {
        quoteLines.push(lines[i].trim().replace(/^>\s?/, ''));
        i += 1;
      }
      blocks.push({ type: 'blockquote', lines: quoteLines });
      continue;
    }

    // 6. Unordered list (- , * , • )
    const ulMatch = /^(\s*)[-*•]\s+(.+)$/.exec(rawLine);
    if (ulMatch) {
      const items: { text: string; indented: boolean }[] = [];
      while (i < lines.length) {
        const itemMatch = /^(\s*)[-*•]\s+(.+)$/.exec(lines[i]);
        if (!itemMatch) break;
        items.push({
          text: itemMatch[2].trim(),
          indented: itemMatch[1].length >= 2,
        });
        i += 1;
      }
      blocks.push({ type: 'ul', items });
      continue;
    }

    // 7. Ordered list (1. )
    const olMatch = /^\s*(\d+)[.)]\s+(.+)$/.exec(rawLine);
    if (olMatch) {
      const start = Number.parseInt(olMatch[1], 10) || 1;
      const items: string[] = [];
      while (i < lines.length) {
        const itemMatch = /^\s*\d+[.)]\s+(.+)$/.exec(lines[i]);
        if (!itemMatch) break;
        items.push(itemMatch[1].trim());
        i += 1;
      }
      blocks.push({ type: 'ol', start, items });
      continue;
    }

    // 8. Paragraph
    const paragraphLines: string[] = [];
    while (i < lines.length) {
      const pRaw = lines[i];
      const pTrim = pRaw.trim();
      if (
        pTrim === '' ||
        /^```/.test(pTrim) ||
        /^(?:---|___|\*\*\*)\s*$/.test(pTrim) ||
        /^#{1,6}\s+/.test(pTrim) ||
        /^>\s?/.test(pTrim) ||
        /^\s*[-*•]\s+/.test(pRaw) ||
        /^\s*\d+[.)]\s+/.test(pRaw) ||
        (pTrim.includes('|') && i + 1 < lines.length && isTableSeparator(lines[i + 1]))
      ) {
        break;
      }
      paragraphLines.push(pTrim);
      i += 1;
    }
    if (paragraphLines.length > 0) {
      blocks.push({ type: 'paragraph', lines: paragraphLines });
    } else {
      i += 1;
    }
  }

  return blocks;
}

export function ChatMarkdown({ content }: { content: string }) {
  if (!content) return null;

  const blocks = parseBlocks(content);

  return (
    <div className="space-y-2 break-words text-sm leading-relaxed">
      {blocks.map((block, idx) => {
        const blockKey = `blk-${idx}`;

        switch (block.type) {
          case 'code':
            return (
              <div key={blockKey} className="my-2">
                {block.lang ? (
                  <div className="mb-1 text-[10px] font-mono uppercase tracking-wider text-muted-foreground select-none">
                    {block.lang}
                  </div>
                ) : null}
                <pre className="bg-muted/80 border border-border rounded-lg p-2.5 text-xs font-mono overflow-x-auto text-foreground">
                  <code>{block.code}</code>
                </pre>
              </div>
            );

          case 'table':
            return (
              <div
                key={blockKey}
                className="overflow-x-auto rounded-lg border border-border my-2"
              >
                <table className="w-full text-xs text-left border-collapse">
                  <thead className="bg-muted/70 font-semibold border-b border-border">
                    <tr>
                      {block.headers.map((header, hIdx) => (
                        <th
                          key={`${blockKey}-th-${hIdx}`}
                          className="px-2.5 py-1.5 font-semibold text-foreground whitespace-nowrap"
                        >
                          {renderInline(header, `${blockKey}-th-${hIdx}`)}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border/70 bg-background/40">
                    {block.rows.map((row, rIdx) => (
                      <tr
                        key={`${blockKey}-tr-${rIdx}`}
                        className="hover:bg-muted/30 transition-colors"
                      >
                        {row.map((cell, cIdx) => (
                          <td
                            key={`${blockKey}-td-${rIdx}-${cIdx}`}
                            className="px-2.5 py-1.5 text-foreground/90 align-top"
                          >
                            {renderInline(cell, `${blockKey}-td-${rIdx}-${cIdx}`)}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            );

          case 'heading':
            return (
              <h3
                key={blockKey}
                className="font-semibold text-sm mt-2 mb-1 first:mt-0 text-foreground"
              >
                {renderInline(block.text, blockKey)}
              </h3>
            );

          case 'ul':
            return (
              <ul key={blockKey} className="list-disc space-y-1 pl-4">
                {block.items.map((item, itemIdx) => (
                  <li
                    key={`${blockKey}-li-${itemIdx}`}
                    className={item.indented ? 'ml-3 leading-relaxed' : 'leading-relaxed'}
                  >
                    {renderInline(item.text, `${blockKey}-li-${itemIdx}`)}
                  </li>
                ))}
              </ul>
            );

          case 'ol':
            return (
              <ol
                key={blockKey}
                start={block.start}
                className="list-decimal space-y-1 pl-4"
              >
                {block.items.map((item, itemIdx) => (
                  <li key={`${blockKey}-oli-${itemIdx}`} className="leading-relaxed">
                    {renderInline(item, `${blockKey}-oli-${itemIdx}`)}
                  </li>
                ))}
              </ol>
            );

          case 'blockquote':
            return (
              <blockquote
                key={blockKey}
                className="border-l-2 border-navy-600/60 dark:border-navy-400/60 pl-2.5 py-0.5 text-muted-foreground italic"
              >
                {block.lines.map((line, lIdx) => (
                  <React.Fragment key={`${blockKey}-q-${lIdx}`}>
                    {lIdx > 0 ? <br /> : null}
                    {renderInline(line, `${blockKey}-q-${lIdx}`)}
                  </React.Fragment>
                ))}
              </blockquote>
            );

          case 'hr':
            return <hr key={blockKey} className="my-2 border-border" />;

          case 'paragraph':
            return (
              <p key={blockKey} className="leading-relaxed">
                {block.lines.map((line, lIdx) => (
                  <React.Fragment key={`${blockKey}-p-${lIdx}`}>
                    {lIdx > 0 ? <br /> : null}
                    {renderInline(line, `${blockKey}-p-${lIdx}`)}
                  </React.Fragment>
                ))}
              </p>
            );
        }
      })}
    </div>
  );
}
