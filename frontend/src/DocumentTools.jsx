import { useEffect, useRef, useState } from 'react'
import { FolderUp, Paperclip, Search, X } from 'lucide-react'
import ChatMessage, { SourceExcerpt } from './ChatMessage'
import Documents from './Documents'
import { getDocuments, queryDocuments } from './api'

export function UploadControls({ onFiles, disabled }) {
  const files = useRef(null)
  const folder = useRef(null)

  function handleInput(event) {
    const selected = Array.from(event.target.files)
    event.target.value = ''
    if (selected.length) onFiles(selected)
  }

  return (
    <div className="attachment-controls">
      <button className="composer-icon" type="button" disabled={disabled} title="Add files" aria-label="Add files" onClick={() => files.current?.click()}><Paperclip size={18} aria-hidden="true" /></button>
      <button className="composer-icon" type="button" disabled={disabled} title="Add folder" aria-label="Add folder" onClick={() => folder.current?.click()}><FolderUp size={18} aria-hidden="true" /></button>
      <input ref={files} type="file" aria-label="Files to upload" accept=".pdf,.docx,.txt" multiple onChange={handleInput} hidden />
      <input ref={folder} type="file" aria-label="Folder to upload" webkitdirectory="" multiple onChange={handleInput} hidden />
    </div>
  )
}

export function WorkspacePanel({ title, onClose, children, className = '' }) {
  const dialog = useRef(null)
  const heading = useRef(null)

  useEffect(() => {
    if (!dialog.current.open) dialog.current.showModal()
    heading.current.focus()
  }, [])

  return (
    <dialog ref={dialog} className={`source-dialog workspace-panel ${className}`} aria-label={title} onClose={onClose}>
      <div className="source-heading">
        <h2 ref={heading} tabIndex={-1}>{title}</h2>
        <form method="dialog"><button className="close-source" type="submit" aria-label={`Close ${title.toLowerCase()}`}><X size={20} aria-hidden="true" /></button></form>
      </div>
      {children}
    </dialog>
  )
}

export function GlobalDocumentSearch({ onClose }) {
  const [documents, setDocuments] = useState([])
  const [documentsLoading, setDocumentsLoading] = useState(true)
  const [documentsError, setDocumentsError] = useState('')
  const [documentsAttempt, setDocumentsAttempt] = useState(0)
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  const [term, setTerm] = useState('')
  const [results, setResults] = useState(null)
  const [selectedSource, setSelectedSource] = useState(null)

  useEffect(() => {
    const controller = new AbortController()
    getDocuments(undefined, controller.signal).then(data => {
      if (controller.signal.aborted) return
      setDocuments(data)
      setDocumentsError('')
      setDocumentsLoading(false)
    }, requestError => {
      if (controller.signal.aborted) return
      setDocumentsError(requestError.message)
      setDocumentsLoading(false)
    })
    return () => controller.abort()
  }, [documentsAttempt])

  async function submit(event) {
    event.preventDefault()
    const question = term.trim()
    if (!question || pending) return
    setPending(true)
    setError('')
    try {
      const response = await queryDocuments('search', question)
      setResults({ ...response, action: 'search', question })
    } catch (requestError) {
      setError(requestError.message)
    } finally {
      setPending(false)
    }
  }

  return (
    <WorkspacePanel title="Search documents" onClose={onClose} className="global-search-panel">
      <p className="panel-intro">Search across all previous uploads, including files outside the current chat.</p>
      <form className="document-search-form" onSubmit={submit}>
        <input aria-label="Search all documents" type="search" placeholder="Search all documents" value={term} maxLength={2000} onChange={event => setTerm(event.target.value)} />
        <button className="button button-primary" type="submit" disabled={pending || !term.trim()}><Search size={17} aria-hidden="true" /> Search</button>
      </form>
      {pending && <p role="status" className="panel-intro">Searching documents…</p>}
      {error && <p role="alert" className="notice notice-error">{error}</p>}
      {results && <ChatMessage result={results} onSelectSource={setSelectedSource} />}
      <h3 className="panel-section-title">All documents</h3>
      <Documents documents={documents} loading={documentsLoading} error={documentsError} onRetry={() => setDocumentsAttempt(value => value + 1)} />
      {selectedSource && <SourceExcerpt source={selectedSource} onClose={() => setSelectedSource(null)} />}
    </WorkspacePanel>
  )
}
