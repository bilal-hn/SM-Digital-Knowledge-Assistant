import { useEffect, useRef, useState } from 'react'
import { FileText, LoaderCircle, RotateCw, X } from 'lucide-react'
import CitationTextPreview from './CitationTextPreview'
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
  const [pdfState, setPdfState] = useState({ key: '', url: '', error: false })
  const [attempt, setAttempt] = useState(0)
  const pdf = /\.pdf$/i.test(source.document_name)
  const plainText = /\.txt$/i.test(source.document_name)
  const textPreview = plainText || /\.docx$/i.test(source.document_name)
  const page = citedPage(source.location)
  const url = documentUrl(source, target)
  const requestKey = `${url}:${attempt}`

  useEffect(() => {
    closeButton.current?.focus()
  }, [])

  useEffect(() => {
    if (!pdf) return undefined
    const controller = new AbortController()
    let objectUrl = ''
    fetch(url, { signal: controller.signal })
      .then(response => {
        if (!response.ok || !response.headers.get('content-type')?.includes('application/pdf')) {
          throw new Error('PDF preview endpoint unavailable')
        }
        return response.blob()
      })
      .then(blob => {
        if (controller.signal.aborted) return
        objectUrl = URL.createObjectURL(blob)
        setPdfState({ key: requestKey, url: objectUrl, error: false })
      })
      .catch(() => {
        if (!controller.signal.aborted) setPdfState({ key: requestKey, url: '', error: true })
      })
    return () => {
      controller.abort()
      if (objectUrl) URL.revokeObjectURL(objectUrl)
    }
  }, [pdf, url, requestKey])

  function handleKeyDown(event) {
    if (event.key === 'Escape') {
      event.preventDefault()
      onClose()
    }
  }

  const loadedPdf = pdfState.key === requestKey ? pdfState : null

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
        loadedPdf?.error ? (
          <div className="citation-pdf-error" role="alert">
            <p>PDF preview unavailable. Restart the SM Digital backend and try again.</p>
            <button type="button" onClick={() => setAttempt(value => value + 1)}><RotateCw size={16} aria-hidden="true" /> Retry</button>
          </div>
        ) : loadedPdf?.url ? (
          <iframe
            key={`${source.document_id}:${page}`}
            className="citation-pdf"
            src={`${loadedPdf.url}#page=${page}`}
            title={`${source.document_name}, page ${page}`}
          />
        ) : (
          <div className="citation-pdf-loading" role="status"><LoaderCircle size={18} aria-hidden="true" /> Loading PDF…</div>
        )
      ) : textPreview && (target?.chatId || target?.workspaceId) ? (
        <CitationTextPreview
          key={`${url}:${source.chunk_id ?? source.location}`}
          source={source}
          target={target}
          plainText={plainText}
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
