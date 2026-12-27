import { Fragment } from 'react';
import {
  parseSafeMarkdown,
  type InlineToken,
} from '../presentation/safeMarkdown';

interface SafeMessageContentProps {
  text: string;
  onTitleClick?: (title: string) => void;
}

function renderInline(
  tokens: InlineToken[],
  onTitleClick?: (title: string) => void,
) {
  return tokens.map((tok, idx) => {
    switch (tok.type) {
      case 'bold':
        return <strong key={idx}>{tok.value}</strong>;
      case 'italic':
        return <em key={idx}>{tok.value}</em>;
      case 'code':
        return (
          <code key={idx} className="msg-inline-code">
            {tok.value}
          </code>
        );
      case 'title':
        return onTitleClick ? (
          <button
            key={idx}
            type="button"
            className="msg-title-link"
            onClick={() => onTitleClick(tok.value)}
          >
            《{tok.value}》
          </button>
        ) : (
          <span key={idx}>《{tok.value}》</span>
        );
      case 'text':
      default:
        return (
          <Fragment key={idx}>
            {tok.value.split('\n').map((line, lIdx) => (
              <Fragment key={lIdx}>
                {lIdx > 0 && <br />}
                {line}
              </Fragment>
            ))}
          </Fragment>
        );
    }
  });
}

/**
 * XSS-safe Markdown & clickable-title message renderer.
 * Zero dangerouslySetInnerHTML; strictly renders whitelisted React nodes.
 */
export function SafeMessageContent({
  text,
  onTitleClick,
}: SafeMessageContentProps) {
  const blocks = parseSafeMarkdown(text);

  if (blocks.length === 0) {
    return <span>{text}</span>;
  }

  return (
    <div className="msg-md">
      {blocks.map((block, bIdx) => {
        if (block.type === 'ul') {
          return (
            <ul key={bIdx} className="msg-md-list">
              {block.items.map((itemTokens, iIdx) => (
                <li key={iIdx}>{renderInline(itemTokens, onTitleClick)}</li>
              ))}
            </ul>
          );
        }
        if (block.type === 'ol') {
          return (
            <ol key={bIdx} className="msg-md-list msg-md-list--ordered">
              {block.items.map((itemTokens, iIdx) => (
                <li key={iIdx}>{renderInline(itemTokens, onTitleClick)}</li>
              ))}
            </ol>
          );
        }
        return (
          <p key={bIdx} className="msg-md-p">
            {renderInline(block.tokens, onTitleClick)}
          </p>
        );
      })}
    </div>
  );
}
