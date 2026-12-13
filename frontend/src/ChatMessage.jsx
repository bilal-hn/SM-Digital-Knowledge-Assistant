import { useEffect, useRef } from 'react'
import { ChevronRight, FileText, X } from 'lucide-react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'

function sourceLabel(source) {
  return `${source.document_name}, ${source.location}`
}

export function sourceKey(source) {
  return `${source.document_id}:${source.chunk_id ?? source.location}`
}

function transformCitations(answer, sources) {
  const citationMap = new Map(sources.map((source, index) => [source.citation, index]))
  return answer.replace(/\[(\d+)\](?!\()/g, (reference, number) => {
    const index = citationMap.get(Number(number))
    return index === undefined ? reference : `[${number}](#cite:${index})`
  })
}

function Answer({ answer, sources, onSelectSource }) {
  return (
    <div className="answer">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        disallowedElements={['img']}
        components={{
          a: ({ href, children }) => {
            const match = /^#cite:(\d+)$/.exec(href ?? '')
            const source = match && sources[Number(match[1])]
            if (!source) return <span>{children}</span>
            return (
              <button
                className="citation"
                data-source-key={sourceKey(source)}
                type="button"
                aria-label={`Citation ${children.join('')}, ${sourceLabel(source)}`}
                onClick={() => onSelectSource(source)}
              >
                {children}
              </button>
            )
          },
        }}
      >
        {transformCitations(answer, sources)}
      </ReactMarkdown>
    </div>
  )
}

const responseLabels = {
  search: 'Search results',
  chat: 'Answer',
  extract: 'Technical details',
}

export default function ChatMessage({ result, onSelectSource }) {
  const { question, answer, sources, action } = result
  return (
    <article className="chat-message">
      <div className="question-wrap"><span>You</span><p className="question">{question}</p></div>
      <div className="response">
        <h3>{responseLabels[action] || "Answer"}</h3>
        {answer && <Answer answer={answer} sources={sources} onSelectSource={onSelectSource} />}
        {sources.length > 0 && !answer ? (
          <ul className="source-list" aria-label="Sources">
            {sources.map(source => (
              <li key={source.chunk_id}>
                <button className="source-button" data-source-key={sourceKey(source)} type="button" onClick={() => onSelectSource(source)}>
                  <FileText size={17} aria-hidden="true" />
                  <span>
                    <strong>{source.document_name}</strong>
                    <small>{source.location}</small>
                  </span>
                  <ChevronRight size={16} aria-hidden="true" />
                </button>
              </li>
            ))}
          </ul>
        ) : (
          !answer && <p className="sm-text-muted">No passages matched. Try different words or choose all documents.</p>
        )}
      </div>
    </article>
  )
}

export function SourceExcerpt({ source, onClose }) {
  const dialogRef = useRef(null)

  useEffect(() => {
    const dialog = dialogRef.current
    if (!dialog.open) dialog.showModal()
  }, [])

  return (
    <dialog ref={dialogRef} aria-labelledby="source-title" className="source-dialog" onClose={onClose}>
      <div className="source-heading">
        <div>
          <h2 id="source-title">{source.document_name}</h2>
          <p>{source.location}</p>
        </div>
        <form method="dialog">
          <button type="submit" className="close-source" aria-label="Close source"><X size={20} aria-hidden="true" /></button>
        </form>
      </div>
      <blockquote>{source.excerpt}</blockquote>
    </dialog>
  )
}
