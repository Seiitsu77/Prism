/**
 * Zero-dependency, XSS-safe Markdown block & inline parser for Prism Assistant.
 * - Never uses dangerouslySetInnerHTML.
 * - Never allows arbitrary HTML, scripts, or unsafe link schemes (javascript:, data:).
 * - Supports paragraphs, bold (**text**), italic (*text*), inline code (`code`),
 *   unordered (- / *), ordered (1.) lists, and clickable media title mentions (《Title》).
 */

export type InlineToken =
  | { type: 'text'; value: string }
  | { type: 'bold'; value: string }
  | { type: 'italic'; value: string }
  | { type: 'code'; value: string }
  | { type: 'title'; value: string };

export type MarkdownBlock =
  | { type: 'paragraph'; tokens: InlineToken[] }
  | { type: 'ul'; items: InlineToken[][] }
  | { type: 'ol'; items: InlineToken[][] };

const INLINE_PATTERN =
  /(`[^`\n]+`|\*\*[^*\n]+\*\*|\*[^*\n]+\*|《[^《》\n]{1,80}》)/g;

export function parseInlineTokens(text: string): InlineToken[] {
  const tokens: InlineToken[] = [];
  let lastIndex = 0;
  INLINE_PATTERN.lastIndex = 0;
  let match: RegExpExecArray | null = INLINE_PATTERN.exec(text);

  while (match !== null) {
    if (match.index > lastIndex) {
      tokens.push({ type: 'text', value: text.slice(lastIndex, match.index) });
    }
    const raw = match[0];
    if (raw.startsWith('`') && raw.endsWith('`')) {
      tokens.push({ type: 'code', value: raw.slice(1, -1) });
    } else if (raw.startsWith('**') && raw.endsWith('**')) {
      tokens.push({ type: 'bold', value: raw.slice(2, -2) });
    } else if (raw.startsWith('*') && raw.endsWith('*')) {
      tokens.push({ type: 'italic', value: raw.slice(1, -1) });
    } else if (raw.startsWith('《') && raw.endsWith('》')) {
      tokens.push({ type: 'title', value: raw.slice(1, -1).trim() });
    } else {
      tokens.push({ type: 'text', value: raw });
    }
    lastIndex = match.index + raw.length;
    match = INLINE_PATTERN.exec(text);
  }

  if (lastIndex < text.length) {
    tokens.push({ type: 'text', value: text.slice(lastIndex) });
  }
  return tokens;
}

export function parseSafeMarkdown(source: string): MarkdownBlock[] {
  const lines = source.replace(/\r\n/g, '\n').split('\n');
  const blocks: MarkdownBlock[] = [];
  let paragraphLines: string[] = [];
  let ulItems: string[] = [];
  let olItems: string[] = [];

  const flushParagraph = () => {
    if (paragraphLines.length === 0) return;
    blocks.push({
      type: 'paragraph',
      tokens: parseInlineTokens(paragraphLines.join('\n')),
    });
    paragraphLines = [];
  };

  const flushUl = () => {
    if (ulItems.length === 0) return;
    blocks.push({
      type: 'ul',
      items: ulItems.map((item) => parseInlineTokens(item)),
    });
    ulItems = [];
  };

  const flushOl = () => {
    if (olItems.length === 0) return;
    blocks.push({
      type: 'ol',
      items: olItems.map((item) => parseInlineTokens(item)),
    });
    olItems = [];
  };

  for (const rawLine of lines) {
    const trimmed = rawLine.trim();
    if (!trimmed) {
      flushParagraph();
      flushUl();
      flushOl();
      continue;
    }

    const ulMatch = /^[-*]\s+(.+)$/.exec(trimmed);
    if (ulMatch) {
      flushParagraph();
      flushOl();
      ulItems.push(ulMatch[1]);
      continue;
    }

    const olMatch = /^\d+\.\s+(.+)$/.exec(trimmed);
    if (olMatch) {
      flushParagraph();
      flushUl();
      olItems.push(olMatch[1]);
      continue;
    }

    flushUl();
    flushOl();
    paragraphLines.push(trimmed);
  }

  flushParagraph();
  flushUl();
  flushOl();
  return blocks;
}
