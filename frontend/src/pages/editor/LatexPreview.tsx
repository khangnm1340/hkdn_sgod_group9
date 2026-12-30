import katex from 'katex';
import 'katex/dist/katex.min.css';
import { useMemo, type ReactNode } from 'react';

interface LatexPreviewProps {
  text: string;
}

const LATEX_COMMAND_RE =
  /\\(?:frac|dfrac|tfrac|int|iint|iiint|oint|sum|prod|sqrt|mathrm|mathbf|mathsf|mathcal|mathbb|boldsymbol|pmb|text|operatorname|sin|cos|tan|cot|sec|csc|arctan|arcsin|arccos|log|ln|exp|lim|det|alpha|beta|gamma|delta|epsilon|theta|lambda|mu|pi|sigma|omega|phi|psi|infty|pm|mp|neq|leq|geq|approx|equiv|cdot|cdots|ldots|times|div|binom|left|right|begin|end|quad|qquad|textstyle|displaystyle|tilde|hat|bar|vec|prime|partial|nabla|to|rightarrow|Rightarrow|forall|exists|in|notin|subset|cup|cap|ast)/;

const LATEX_SCRIPT_RE = /[_^]\{[^}]+\}/;
const MATH_DELIM_RE = /\$\$[\s\S]+?\$\$|\$[^$\n]+?\$/;

function renderKatexHtml(expr: string, displayMode: boolean): string {
  try {
    return katex.renderToString(expr.trim(), {
      displayMode,
      throwOnError: false,
      strict: 'ignore',
    });
  } catch {
    return '';
  }
}

function renderMixedMath(source: string, keyPrefix: string): ReactNode[] {
  const nodes: ReactNode[] = [];
  const regex = /\$\$([\s\S]+?)\$\$|\$([^$\n]+?)\$/g;
  let lastIndex = 0;
  let match: RegExpExecArray | null;
  let partIdx = 0;

  while ((match = regex.exec(source)) !== null) {
    if (match.index > lastIndex) {
      nodes.push(
        <span key={`${keyPrefix}-t-${partIdx++}`}>
          {source.slice(lastIndex, match.index)}
        </span>,
      );
    }
    const isDisplay = match[1] !== undefined;
    const expr = (match[1] ?? match[2] ?? '').trim();
    const html = renderKatexHtml(expr, isDisplay);
    nodes.push(
      <span
        key={`${keyPrefix}-m-${partIdx++}`}
        className={isDisplay ? 'editor-latex-preview__block-math' : 'editor-latex-preview__inline-math'}
        dangerouslySetInnerHTML={{ __html: html }}
      />,
    );
    lastIndex = regex.lastIndex;
  }

  if (lastIndex < source.length) {
    nodes.push(
      <span key={`${keyPrefix}-t-${partIdx++}`}>{source.slice(lastIndex)}</span>,
    );
  }
  return nodes;
}

interface ParsedTable {
  headers: string[];
  rows: string[][];
}

function parseMarkdownTable(text: string): ParsedTable | null {
  const lines = text
    .split('\n')
    .map((line) => line.trim())
    .filter((line) => line.length > 0);

  if (lines.length < 3) return null;
  if (!lines[0].includes('|') || !lines[1].includes('|')) return null;
  if (!/^\|?[\s:-]+(?:\|[\s:-]+)+\|?$/.test(lines[1])) return null;

  const splitRow = (line: string): string[] => {
    const trimmed = line.replace(/^\|/, '').replace(/\|$/, '');
    return trimmed.split('|').map((cell) => cell.trim());
  };

  const headers = splitRow(lines[0]);
  const rows = lines.slice(2).filter((line) => line.includes('|')).map(splitRow);
  if (headers.length === 0 || rows.length === 0) return null;

  return { headers, rows };
}

function detectPreviewKind(text: string): 'empty' | 'plain' | 'table' | 'mixed' | 'formula' {
  const trimmed = text.trim();
  if (!trimmed) return 'empty';
  if (parseMarkdownTable(trimmed) !== null) return 'table';
  if (MATH_DELIM_RE.test(trimmed)) return 'mixed';
  if (LATEX_COMMAND_RE.test(trimmed) || LATEX_SCRIPT_RE.test(trimmed)) {
    return 'formula';
  }
  return 'plain';
}

export function LatexPreview({ text }: LatexPreviewProps) {
  const preview = useMemo(() => {
    const trimmed = text.trim();
    const kind = detectPreviewKind(trimmed);

    if (kind === 'empty') {
      return { kind } as const;
    }

    if (kind === 'table') {
      const table = parseMarkdownTable(trimmed);
      if (table) {
        return { kind, table } as const;
      }
      return { kind: 'plain', source: trimmed } as const;
    }

    if (kind === 'formula') {
      return {
        kind,
        html: renderKatexHtml(trimmed, true),
      } as const;
    }

    if (kind === 'mixed') {
      return {
        kind,
        source: trimmed,
      } as const;
    }

    return {
      kind: 'plain',
      source: trimmed,
    } as const;
  }, [text]);

  const badgeLabel =
    preview.kind === 'table'
      ? 'Table + LaTeX Preview'
      : 'LaTeX Preview';

  return (
    <div className="editor-latex-preview" aria-label="LaTeX preview">
      <div className="editor-latex-preview__header">
        <span className="editor-coord-field__label">{badgeLabel}</span>
      </div>
      <div className="editor-latex-preview__body">
        {preview.kind === 'empty' ? (
          <div className="editor-latex-preview__empty">
            Nhập nội dung hoặc mã LaTeX để xem trước...
          </div>
        ) : preview.kind === 'plain' ? (
          <div className="editor-latex-preview__mixed">{preview.source}</div>
        ) : preview.kind === 'formula' ? (
          <div
            className="editor-latex-preview__formula"
            dangerouslySetInnerHTML={{ __html: preview.html }}
          />
        ) : preview.kind === 'mixed' ? (
          <div className="editor-latex-preview__mixed">
            {renderMixedMath(preview.source, 'mixed')}
          </div>
        ) : (
          <table className="editor-latex-preview__table">
            <thead>
              <tr>
                {preview.table.headers.map((header, colIdx) => (
                  <th key={`h-${colIdx}`}>
                    {MATH_DELIM_RE.test(header)
                      ? renderMixedMath(header, `h-${colIdx}`)
                      : header}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {preview.table.rows.map((row, rowIdx) => (
                <tr key={`r-${rowIdx}`}>
                  {row.map((cell, colIdx) => (
                    <td key={`c-${rowIdx}-${colIdx}`}>
                      {MATH_DELIM_RE.test(cell)
                        ? renderMixedMath(cell, `c-${rowIdx}-${colIdx}`)
                        : LATEX_COMMAND_RE.test(cell) || LATEX_SCRIPT_RE.test(cell)
                          ? (
                            <span
                              dangerouslySetInnerHTML={{
                                __html: renderKatexHtml(cell, false),
                              }}
                            />
                          )
                          : cell}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}
