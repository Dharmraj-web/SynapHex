import { Children, cloneElement, isValidElement, type ReactNode } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'

interface MarkdownRendererProps {
  content: string
  className?: string
  onCitationClick?: (citationNumber: number) => void
}

function injectCitationButtons(
  children: ReactNode,
  onCitationClick?: (citationNumber: number) => void,
): ReactNode {
  if (!onCitationClick) return children

  return Children.map(children, (child) => {
    if (typeof child === 'string') {
      const parts = child.split(/(\[\d+\])/g)
      if (parts.length === 1) return child
      return parts.map((part, idx) => {
        const match = /^\[(\d+)\]$/.exec(part)
        if (!match) return part
        const num = Number(match[1])
        return (
          <button
            key={`cit-${num}-${idx}`}
            type="button"
            onClick={() => onCitationClick(num)}
            aria-label={`Inspect citation ${num}`}
            className="mx-0.5 inline-flex items-center rounded-full bg-[#EDE9FE] px-1.5 py-0.5 font-mono text-[11px] font-bold text-[#5B21B6] shadow-[inset_1px_1px_2px_rgba(255,255,255,0.9)] transition-colors hover:bg-[#5B21B6] hover:text-white cursor-pointer"
          >
            [{num}]
          </button>
        )
      })
    }

    if (isValidElement<{ children?: ReactNode }>(child) && child.props.children) {
      return cloneElement(child, {
        children: injectCitationButtons(child.props.children, onCitationClick),
      })
    }

    return child
  })
}

export function MarkdownRenderer({
  content,
  className = '',
  onCitationClick,
}: MarkdownRendererProps) {
  return (
    <div className={`space-y-2.5 text-sm leading-relaxed ${className}`}>
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          h1: ({ children }) => (
            <h3 className="mt-3 text-base font-extrabold text-[#111827]">{children}</h3>
          ),
          h2: ({ children }) => (
            <h4 className="mt-2.5 text-sm font-extrabold text-[#111827]">{children}</h4>
          ),
          h3: ({ children }) => (
            <h5 className="mt-2 text-xs font-extrabold uppercase tracking-wide text-[#5B21B6]">
              {children}
            </h5>
          ),
          p: ({ children }) => (
            <p className="leading-relaxed">
              {injectCitationButtons(children, onCitationClick)}
            </p>
          ),
          ul: ({ children }) => (
            <ul className="ml-4 list-disc space-y-1">{children}</ul>
          ),
          ol: ({ children }) => (
            <ol className="ml-4 list-decimal space-y-1">{children}</ol>
          ),
          li: ({ children }) => (
            <li className="leading-relaxed">
              {injectCitationButtons(children, onCitationClick)}
            </li>
          ),
          strong: ({ children }) => (
            <strong className="font-bold">{children}</strong>
          ),
          blockquote: ({ children }) => (
            <blockquote className="rounded-2xl border-l-4 border-[#5B21B6] bg-[#F3F0FF]/65 px-4 py-2 text-xs italic text-[#4B5563]">
              {children}
            </blockquote>
          ),
          code: ({ children }) => (
            <code className="rounded-md bg-[#F3F0FF] px-1.5 py-0.5 font-mono text-[11px] font-semibold text-[#5B21B6]">
              {children}
            </code>
          ),
          table: ({ children }) => (
            <div className="my-3 overflow-x-auto rounded-2xl border border-[#EDE9FE]">
              <table className="w-full border-collapse text-left text-xs">
                {children}
              </table>
            </div>
          ),
          th: ({ children }) => (
            <th className="bg-[#F3F0FF] px-3 py-2 font-bold text-[#111827]">
              {children}
            </th>
          ),
          td: ({ children }) => (
            <td className="border-t border-[#EDE9FE] px-3 py-2">
              {injectCitationButtons(children, onCitationClick)}
            </td>
          ),
        }}
      >
        {content}
      </ReactMarkdown>
    </div>
  )
}
