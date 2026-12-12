import { useEffect, useRef, useState } from 'react'
import { CheckCircle2, Clock3, FileText, FileUp, TriangleAlert, X } from 'lucide-react'
import { getDocumentPassages } from './api'

const statuses = {
  queued: { label: 'Queued', Icon: Clock3 },
  processing: { label: 'Indexing', Icon: Clock3 },
  ready: { label: 'Ready', Icon: CheckCircle2 },
  failed: { label: 'Failed', Icon: TriangleAlert },
}

function DocumentPreview({ document, onClose, onScope }) {
  const dialogRef = useRef(null)
  const [sources, setSources] = useState([])
  const [nextOffset, setNextOffset] = useState(0)
  const [offset, setOffset] = useState(0)
  const [attempt, setAttempt] = useState(0)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  useEffect(() => {
    const dialog = dialogRef.current
    if (!dialog.open) dialog.showModal()
  }, [])

  useEffect(() => {
    const controller = new AbortController()
    getDocumentPassages(document.id, offset, controller.signal).then(
      page => {
        if (controller.signal.aborted) return
        setSources(previous => offset === 0 ? page.sources : [...previous, ...page.sources])
        setNextOffset(page.next_offset)
        setLoading(false)
      },
      err => {
        if (controller.signal.aborted) return
        setError(err.message)
        setLoading(false)
      },
    )
    return () => controller.abort()
  }, [document.id, offset, attempt])

  function loadMore() {
    setLoading(true)
    setError('')
    setOffset(nextOffset)
  }

  function retry() {
    setLoading(true)
    setError('')
    setAttempt(previous => previous + 1)
  }

  function useDocument() {
    onScope(document.id)
    dialogRef.current?.close()
  }

  return (
    <dialog ref={dialogRef} className="source-dialog document-preview" aria-labelledby="preview-title" onClose={onClose}>
      <div className="source-heading">
        <div>
          <h2 id="preview-title">{document.name}</h2>
          <p>Indexed passages</p>
        </div>
        <form method="dialog">
          <button className="close-source" type="submit" aria-label="Close document preview"><X size={20} aria-hidden="true" /></button>
        </form>
      </div>
      <button className="button button-secondary preview-use" type="button" onClick={useDocument}>Use this document in chat</button>
      {sources.map(source => (
        <section className="preview-passage" key={source.chunk_id}>
          <h3>{source.location}</h3>
          <blockquote>{source.excerpt}</blockquote>
        </section>
      ))}
      {loading && <p className="quiet-message" role="status">Loading passages…</p>}
      {!loading && !sources.length && !error && <p className="quiet-message">No passages found for this document.</p>}
      {error && (
        <div className="notice notice-error">
          <p role="alert">{error}</p>
          <button className="button button-secondary" type="button" onClick={retry}>Retry passages</button>
        </div>
      )}
      {!loading && !error && nextOffset !== null && <button className="button button-secondary preview-more" type="button" onClick={loadMore}>Load more passages</button>}
    </dialog>
  )
}

export default function Documents({ documents, loading, error, uploading, onUpload, onRetry, selectedId, onScope }) {
  const inputRef = useRef(null)
  const [preview, setPreview] = useState(null)

  function handleFile(event) {
    const [file] = event.target.files
    event.target.value = ''
    if (file) onUpload(file)
  }

  return (
    <section className="documents sm-surface" id="documents" aria-labelledby="documents-heading">
      <div className="documents-heading">
        <h2 id="documents-heading">Document history</h2>
        <button className="button button-primary" type="button" aria-label="Upload document" disabled={uploading} onClick={() => inputRef.current?.click()}>
          <FileUp size={17} aria-hidden="true" />
          {uploading ? 'Uploading…' : 'Upload document'}
        </button>
        <input ref={inputRef} type="file" accept=".pdf,.docx,.txt" onChange={handleFile} hidden />
      </div>
      <p className="sm-text-muted formats">PDF, DOCX, or TXT</p>
      {error && (
        <div className="notice notice-error">
          <p role="alert">{error}</p>
          {onRetry && <button className="button button-secondary" type="button" onClick={onRetry}>Retry documents</button>}
        </div>
      )}
      {loading && <p className="quiet-message" role="status">Loading documents…</p>}
      {!loading && !documents.length && !error && (
        <p className="quiet-message">Upload a file to start searching its text.</p>
      )}
      <ul className="document-list" aria-live="polite">
        {documents.map(item => {
          const { label, Icon } = statuses[item.status] ?? statuses.queued
          return (
            <li className={`document-item${item.id === selectedId ? ' is-selected' : ''}`} key={item.id}>
              <FileText className="file-icon" size={18} aria-hidden="true" />
              <div className="document-info">
                {item.status === 'ready' ? (
                  <button className="document-name document-preview-button" type="button" title={item.name} aria-label={`View ${item.name}`} onClick={() => setPreview(item)}>{item.name}</button>
                ) : <span className="document-name" title={item.name}>{item.name}</span>}
                {item.error && <span className="document-error">{item.error}</span>}
              </div>
              <span className={`document-status status-${item.status}`}>
                <Icon size={13} aria-hidden="true" /> {label}
              </span>
            </li>
          )
        })}
      </ul>
      {preview && <DocumentPreview document={preview} onClose={() => setPreview(null)} onScope={onScope} />}
    </section>
  )
}
