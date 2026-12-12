import { useRef } from 'react'
import { CheckCircle2, Clock3, FileText, FileUp, TriangleAlert } from 'lucide-react'

const statuses = {
  queued: { label: 'Queued', Icon: Clock3 },
  processing: { label: 'Indexing', Icon: Clock3 },
  ready: { label: 'Ready', Icon: CheckCircle2 },
  failed: { label: 'Failed', Icon: TriangleAlert },
}

export default function Documents({ documents, loading, error, uploading, onUpload, onRetry }) {
  const inputRef = useRef(null)

  function handleFile(event) {
    const [file] = event.target.files
    event.target.value = ''
    if (file) onUpload(file)
  }

  return (
    <section className="documents sm-surface" id="documents" aria-labelledby="documents-heading">
      <div className="documents-heading">
        <h2 id="documents-heading">Documents</h2>
        <button className="button button-primary" type="button" disabled={uploading} onClick={() => inputRef.current?.click()}>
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
            <li className="document-item" key={item.id}>
              <FileText className="file-icon" size={18} aria-hidden="true" />
              <div className="document-info">
                <span className="document-name" title={item.name}>{item.name}</span>
                {item.error && <span className="document-error">{item.error}</span>}
              </div>
              <span className={`document-status status-${item.status}`}>
                <Icon size={13} aria-hidden="true" /> {label}
              </span>
            </li>
          )
        })}
      </ul>
    </section>
  )
}
