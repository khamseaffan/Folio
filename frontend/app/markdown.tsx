import { Children, isValidElement, type ReactNode } from "react";
import type { Components } from "react-markdown";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

const LINKABLE = /^(https?:|mailto:)/i;

const PLUGINS = [remarkGfm];

const COMPONENTS: Components = {
  a({ href, children }) {
    if (typeof href !== "string" || !LINKABLE.test(href)) return <span>{children}</span>;
    return (
      <a href={href} target="_blank" rel="noopener noreferrer">
        {children}
      </a>
    );
  },
  // A remote image would make the browser fetch from a site the model chose, so show a link.
  img({ src, alt }) {
    const label = alt !== undefined && alt !== "" ? alt : typeof src === "string" ? src : "";
    if (typeof src !== "string" || !LINKABLE.test(src)) return <span>{label}</span>;
    return (
      <a href={src} target="_blank" rel="noopener noreferrer">
        {label}
      </a>
    );
  },
  table({ children }) {
    return (
      <div className="md-table">
        <table>{children}</table>
      </div>
    );
  },
};

// A citation is a bracketed source number, like [3]. In a report it becomes a link to the source.
const CITATION = /\[(\d{1,2})\]/g;

function withCitations(children: ReactNode): ReactNode {
  return Children.map(children, (child) => {
    if (typeof child !== "string" || !child.includes("[")) return child;
    const parts: ReactNode[] = [];
    let last = 0;
    for (const match of child.matchAll(CITATION)) {
      const at = match.index ?? 0;
      if (at > last) parts.push(child.slice(last, at));
      parts.push(
        <sup key={at} className="cite">
          <a href={`#source-${match[1]}`} aria-label={`Source ${match[1]}`}>
            {match[1]}
          </a>
        </sup>,
      );
      last = at + match[0].length;
    }
    if (parts.length === 0) return child;
    if (last < child.length) parts.push(child.slice(last));
    return parts;
  });
}

// In a report, bold is for words. A paragraph that is bold from end to end is a note, so it is
// shown as a quiet lede instead of a shout.
const READING: Components = {
  ...COMPONENTS,
  p({ children }) {
    const kids = Children.toArray(children);
    const onlyBold = kids.length === 1 && isValidElement(kids[0]) && kids[0].type === "strong";
    return <p className={onlyBold ? "md-lede" : undefined}>{withCitations(children)}</p>;
  },
  li({ children }) {
    return <li>{withCitations(children)}</li>;
  },
  td({ children }) {
    return <td>{withCitations(children)}</td>;
  },
  em({ children }) {
    return <em>{withCitations(children)}</em>;
  },
};

export function Markdown({ text, reading = false }: { text: string; reading?: boolean }) {
  return (
    <div className="markdown">
      <ReactMarkdown remarkPlugins={PLUGINS} components={reading ? READING : COMPONENTS}>
        {text}
      </ReactMarkdown>
    </div>
  );
}
