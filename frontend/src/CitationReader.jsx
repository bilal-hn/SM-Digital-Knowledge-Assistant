import { useEffect, useRef } from 'react'
import { FileText, X } from 'lucide-react'
import './citation-reader.css'

function citedPage(location = '') {
  const match = location.match(/\bpage\s+(\d+)\b/i)
  return match ? Number(match[1]) : 1
}

function documentUrl(source, target) {
  const params = new URLSearchParams()
  if (target?.chatId) params.set('chat_id', target.chatId)
  if (target?.workspaceId) params.set('workspace_id', target.workspaceId)
  const search = params.size ? `?${params}` : ''
  return `/api/documents/${encodeURIComponent(source.document_id)}/file${search}`
}

export default function CitationReader({ source, target, onClose }) {
  const closeButton = useRef(null)
  const pdf = /\.pdf$/i.test(source.document_name)
  const page = citedPage(source.location)
  const url = `${documentUrl(source, target)}#page=${page}`

  useEffect(() => {
    closeButton.current?.focus()
  }, [])

  function handleKeyDown(event) {
    if (event.key === 'Escape') {
      event.preventDefault()
      onClose()
    }
  }

  return (
    <aside className="citation-reader" aria-label="Citation source" onKeyDown={handleKeyDown}>
      <header className="citation-reader-header">
        <div className="citation-reader-heading">
          <FileText size={18} aria-hidden="true" />
          <div>
            <h2 title={source.document_name}>{source.document_name}</h2>
            <p>{source.location}</p>
          </div>
        </div>
        <button ref={closeButton} className="reader-close" type="button" onClick={onClose} aria-label="Close source viewer" title="Close source viewer">
          <X size={19} aria-hidden="true" />
        </button>
      </header>
      {pdf ? (
        <iframe
          key={`${source.document_id}:${page}`}
          className="citation-pdf"
          src={url}
          title={`${source.document_name}, page ${page}`}
        />
      ) : (
        <div className="citation-text-view">
          <p>{source.excerpt}</p>
        </div>
      )}
      {pdf && (
        <footer className="citation-reader-excerpt">
          <span>Source excerpt</span>
          <blockquote>{source.excerpt}</blockquote>
        </footer>
      )}
    </aside>
  )
}
