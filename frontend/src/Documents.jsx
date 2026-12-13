import { useEffect, useRef, useState } from 'react'
import { CheckCircle2, Clock3, FileText, TriangleAlert, X } from 'lucide-react'
import { getDocumentPassages } from './api'

const statuses = {
  queued: { label: 'Queued', Icon: Clock3 },
  processing: { label: 'Indexing', Icon: Clock3 },
  ready: { label: 'Ready', Icon: CheckCircle2 },
  failed: { label: 'Failed', Icon: TriangleAlert },
}

function DocumentPreview({ document, onClose, onScope, target }) {
  const targetChatId = target?.chatId
  const targetWorkspaceId = target?.workspaceId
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
    getDocumentPassages(document.id, offset, { chatId: targetChatId, workspaceId: targetWorkspaceId }, controller.signal).then(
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
  }, [document.id, offset, attempt, targetChatId, targetWorkspaceId])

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
    onScope?.(document.id)
    dialogRef.current?.close()
  }

  return (
    <dialog ref={dialogRef} className="source-dialog document-preview" aria-labelledby="preview-title" onClose={onClose}>
      <div className="source-heading">
        <div>
          <h2 id="preview-title">{document.name}</h2>
          <p>{document.relative_path || "Indexed passages"}</p>
        </div>
        <form method="dialog">
          <button className="close-source" type="submit" aria-label="Close document preview"><X size={20} aria-hidden="true" /></button>
        </form>
      </div>
      {onScope && <button className="button button-secondary preview-use" type="button" onClick={useDocument}>Use this document in chat</button>}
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

export default function Documents({ documents, loading, error, onRetry, selectedId, onScope, target }) {
  const [preview, setPreview] = useState(null)

  return (
    <section className="documents sm-surface" aria-label="Document list">
      {error && (
        <div className="notice notice-error">
          <p role="alert">{error}</p>
          {onRetry && <button className="button button-secondary" type="button" onClick={onRetry}>Retry documents</button>}
        </div>
      )}
      {loading && <p className="quiet-message" role="status">Loading documents…</p>}
      {!loading && !documents.length && !error && (
        <p className="quiet-message">No documents yet.</p>
      )}
      <ul className="document-list" aria-live="polite">
        {documents.map(item => {
          const { label, Icon } = statuses[item.status] ?? statuses.queued
          const path = item.relative_path && item.relative_path !== item.name ? item.relative_path : ''
          return (
            <li className={`document-item${item.id === selectedId ? ' is-selected' : ''}`} key={`${item.id}:${item.relative_path ?? ''}`}>
              <FileText className="file-icon" size={18} aria-hidden="true" />
              <div className="document-info">
                {item.status === 'ready' ? (
                  <button className="document-name document-preview-button" type="button" title={path || item.name} aria-label={`View ${path || item.name}`} onClick={() => setPreview(item)}>{item.name}</button>
                ) : <span className="document-name" title={path || item.name}>{item.name}</span>}
                {path && <span className="document-path" title={path}>{path}</span>}
                {item.error && <span className="document-error">{item.error}</span>}
              </div>
              <span className={`document-status status-${item.status}`}>
                <Icon size={13} aria-hidden="true" /> {label}
              </span>
            </li>
          )
        })}
      </ul>
      {preview && <DocumentPreview document={preview} onClose={() => setPreview(null)} onScope={onScope} target={target} />}
    </section>
  )
}
