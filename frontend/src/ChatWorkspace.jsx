import { useEffect, useRef, useState } from 'react'
import { ArrowUp, FileText, Search, Settings2, Sparkles } from 'lucide-react'
import Documents from './Documents'
import ChatMessage, { SourceExcerpt } from './ChatMessage'
import { extractDocument, getConfig, getDocuments, queryDocuments, uploadDocument } from './api'
import ModelSettings from './ModelSettings'
import './workspace.css'

const POLL_DELAY = 1200
const pendingStatuses = new Set(['queued', 'processing'])

function useDocuments() {
  const [documents, setDocuments] = useState([])
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState('')
  const [uploadError, setUploadError] = useState('')
  const [uploading, setUploading] = useState(false)
  const [loadAttempt, setLoadAttempt] = useState(0)
  const uploadVersion = useRef(0)
  const shouldPoll = documents.some(item => pendingStatuses.has(item.status))

  useEffect(() => {
    const controller = new AbortController()
    let timer

    async function refresh() {
      const version = uploadVersion.current
      try {
        const stored = await getDocuments(controller.signal)
        if (controller.signal.aborted) return
        if (version === uploadVersion.current) setDocuments(stored)
        setLoadError('')
      } catch (error) {
        if (controller.signal.aborted) return
        setLoadError(error.message)
      } finally {
        if (!controller.signal.aborted) setLoading(false)
      }
      if (shouldPoll) timer = window.setTimeout(refresh, POLL_DELAY)
    }

    if (shouldPoll) timer = window.setTimeout(refresh, POLL_DELAY)
    else refresh()

    return () => {
      controller.abort()
      window.clearTimeout(timer)
    }
  }, [shouldPoll, loadAttempt])

  async function upload(file) {
    setUploading(true)
    setUploadError('')
    try {
      const item = await uploadDocument(file)
      uploadVersion.current += 1
      setDocuments(previous => [item, ...previous.filter(document => document.id !== item.id)])
    } catch (error) {
      setUploadError(error.message)
    } finally {
      setUploading(false)
    }
  }

  const retry = loadError ? () => setLoadAttempt(previous => previous + 1) : null
  return { documents, loading, error: uploadError || loadError, uploading, upload, retry }
}

export default function ChatWorkspace() {
  const { documents, loading, error, uploading, upload, retry } = useDocuments()
  const [config, setConfig] = useState(null)
  const [configError, setConfigError] = useState('')
  const [configAttempt, setConfigAttempt] = useState(0)
  const [settingsOpen, setSettingsOpen] = useState(false)
  const [documentsOpen, setDocumentsOpen] = useState(false)
  const [scope, setScope] = useState('')
  const [prompt, setPrompt] = useState('')
  const [pending, setPending] = useState('')
  const [queryError, setQueryError] = useState('')
  const [results, setResults] = useState([])
  const [selectedSource, setSelectedSource] = useState(null)
  const latestResult = useRef(null)
  const composer = useRef(null)
  const ready = documents.filter(item => item.status === 'ready')
  const selectedDocument = ready.find(item => item.id === scope)
  const configured = config?.configured === true

  useEffect(() => {
    const controller = new AbortController()
    getConfig(controller.signal).then(
      next => {
        if (controller.signal.aborted) return
        setConfig(next)
        setConfigError('')
      },
      err => {
        if (controller.signal.aborted) return
        setConfig(null)
        setConfigError(err.message)
      },
    )
    return () => controller.abort()
  }, [configAttempt])

  useEffect(() => {
    latestResult.current?.scrollIntoView({ block: 'end', container: 'nearest' })
  }, [results.length])

  function checkConfig() {
    setConfigAttempt(previous => previous + 1)
  }

  function applyConfig(next) {
    setConfig(next)
    setConfigError('')
    checkConfig()
  }

  async function runQuery(action, question, documentId) {
    if (pending) return
    setPending(action)
    setQueryError('')
    try {
      const response = action === 'extract'
        ? await extractDocument(documentId)
        : await queryDocuments(action, question, documentId)
      setResults(previous => [...previous, { ...response, action, question }])
      if (action !== 'extract') setPrompt(current => current === prompt ? '' : current)
    } catch (err) {
      setQueryError(err.message)
      if (action !== 'search' && (!err.status || err.status >= 500)) checkConfig()
    } finally {
      setPending('')
    }
  }

  function submit(event) {
    event.preventDefault()
    const action = event.nativeEvent.submitter?.value ?? (configured ? 'chat' : 'search')
    const question = prompt.trim()
    if (!question || (action === 'chat' && !configured)) return
    runQuery(action, question, selectedDocument?.id)
  }

  function useDocument(documentId) {
    setScope(documentId)
    setDocumentsOpen(false)
    requestAnimationFrame(() => composer.current?.focus())
  }

  function extract() {
    if (!configured || !selectedDocument) return
    runQuery('extract', `Extract technical details from ${selectedDocument.name}`, selectedDocument.id)
  }

  return (
    <div className="sm-workspace">
      <header className="workspace-header">
        <a href="/home" className="workspace-brand">
          <img src="/sm-digital-logo.png" alt="SM Digital home" width="504" height="149" />
        </a>
        <div className="workspace-header-actions">
          <button className="button button-secondary workspace-documents-toggle" type="button" aria-expanded={documentsOpen} aria-controls="documents" onClick={() => setDocumentsOpen(previous => !previous)}>
            <FileText size={17} aria-hidden="true" /> Documents
          </button>
          <button className="button button-secondary" type="button" onClick={() => setSettingsOpen(true)}>
            <Settings2 size={17} aria-hidden="true" /> <span>Model settings</span>
          </button>
        </div>
      </header>

      <main className="workspace-layout">
        <div className={`workspace-sidebar${documentsOpen ? ' is-open' : ''}`}>
          <Documents documents={documents} loading={loading} error={error} uploading={uploading} onUpload={upload} onRetry={retry} selectedId={selectedDocument?.id} onScope={useDocument} />
        </div>
        <section className="workspace-chat" aria-labelledby="workspace-title">
          <header className="workspace-chat-header">
            <h1 id="workspace-title">Ask your documents</h1>
            <span className="workspace-model" title={config?.model}>{configured ? config.model || 'Model connected' : 'Search available'}</span>
          </header>
          <div className="workspace-scroll">
            {!results.length && (
              <div className="workspace-empty">
                <span className="workspace-empty-icon"><FileText size={25} aria-hidden="true" /></span>
                <h2>Find the answer in your files</h2>
                <p>Search previous uploads, ask a question, or extract requirements and other technical details from a selected document.</p>
              </div>
            )}
            {!!results.length && (
              <section className="thread" aria-label="Search and chat history" aria-live="polite">
                {results.map((result, index) => (
                  <div ref={index === results.length - 1 ? latestResult : null} key={index}>
                    <ChatMessage result={result} onSelectSource={setSelectedSource} />
                  </div>
                ))}
              </section>
            )}
          </div>

          <div className="workspace-compose-area">
            {(config?.configured === false || configError) && (
              <div className={`notice${configError ? ' notice-error' : ''}`}>
                {configError ? <p role="alert">{configError}</p> : (
                  <p>Document search is available. Configure a model to ask questions or extract technical details.</p>
                )}
                <button className="button button-secondary" type="button" onClick={configError ? checkConfig : () => setSettingsOpen(true)}>
                  {configError ? 'Check answer setup' : 'Configure model'}
                </button>
              </div>
            )}
            {queryError && <p className="notice notice-error" role="alert">{queryError}</p>}
            <div className="query-progress" role="status">
              {pending === 'search' && 'Searching documents…'}
              {pending === 'chat' && 'Looking up passages for your answer…'}
              {pending === 'extract' && 'Extracting technical details…'}
            </div>
            <form className="composer sm-surface" onSubmit={submit}>
              <textarea
                className="prompt"
                ref={composer}
                aria-label="Ask or search your documents"
                placeholder="Ask a question or enter a search term…"
                rows="2"
                maxLength="2000"
                value={prompt}
                onChange={event => setPrompt(event.target.value)}
                onKeyDown={event => {
                  if (event.key !== 'Enter' || event.shiftKey || event.nativeEvent.isComposing) return
                  event.preventDefault()
                  event.currentTarget.form.requestSubmit()
                }}
              />
              <div className="composer-tools">
                <label className="scope">
                  <span>Search in</span>
                  <select aria-label="Search in" value={selectedDocument?.id ?? ''} onChange={event => setScope(event.target.value)}>
                    <option value="">All ready documents</option>
                    {ready.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
                  </select>
                </label>
                <div className="actions">
                  <button className="button button-secondary" type="button" onClick={extract} disabled={!selectedDocument || !configured || !!pending} title="Choose one ready document and configure a model to extract technical details">
                    <Sparkles size={16} aria-hidden="true" /> Extract technical details
                  </button>
                  <button className="button button-secondary" type="submit" value="search" disabled={!prompt.trim() || !!pending}>
                    <Search size={17} aria-hidden="true" /> Search
                  </button>
                  <button className="button button-primary" type="submit" value="chat" disabled={!configured || !prompt.trim() || !!pending}>
                    <ArrowUp size={17} aria-hidden="true" /> Ask
                  </button>
                </div>
              </div>
            </form>
          </div>
        </section>
      </main>

      {settingsOpen && <ModelSettings config={config} onApply={applyConfig} onClose={() => setSettingsOpen(false)} />}
      {selectedSource && <SourceExcerpt source={selectedSource} onClose={() => setSelectedSource(null)} />}
    </div>
  )
}
