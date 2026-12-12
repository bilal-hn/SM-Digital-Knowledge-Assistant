import { useEffect, useRef, useState } from 'react'
import { ArrowUp, Search } from 'lucide-react'
import Documents from './Documents'
import ChatMessage, { SourceExcerpt } from './ChatMessage'
import { getConfig, getDocuments, queryDocuments, uploadDocument } from './api'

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

export default function HomeView() {
  const { documents, loading, error, uploading, upload, retry } = useDocuments()
  const [configured, setConfigured] = useState(null)
  const [configError, setConfigError] = useState('')
  const [configAttempt, setConfigAttempt] = useState(0)
  const [scope, setScope] = useState('')
  const [prompt, setPrompt] = useState('')
  const [pending, setPending] = useState('')
  const [queryError, setQueryError] = useState('')
  const [results, setResults] = useState([])
  const [selectedSource, setSelectedSource] = useState(null)
  const latestResult = useRef(null)
  const ready = documents.filter(item => item.status === 'ready')
  const selectedId = ready.some(item => item.id === scope) ? scope : ''

  useEffect(() => {
    const controller = new AbortController()
    getConfig(controller.signal).then(
      config => {
        if (controller.signal.aborted) return
        setConfigured(config.configured)
        setConfigError('')
      },
      error => {
        if (controller.signal.aborted) return
        setConfigured(null)
        setConfigError(error.message)
      },
    )
    return () => controller.abort()
  }, [configAttempt])

  function checkConfig() {
    setConfigAttempt(previous => previous + 1)
  }

  async function submit(event) {
    event.preventDefault()
    const action = event.nativeEvent.submitter?.value ?? (configured ? 'chat' : 'search')
    const question = prompt.trim()
    if (!question || pending || (action === 'chat' && !configured)) return

    setPending(action)
    setQueryError('')
    try {
      const response = await queryDocuments(action, question, selectedId)
      setResults(previous => [...previous, { ...response, action, question }])
      setPrompt(current => current === prompt ? '' : current)
      requestAnimationFrame(() => latestResult.current?.scrollIntoView({ block: 'nearest' }))
    } catch (error) {
      setQueryError(error.message)
      if (action === 'chat' && (!error.status || error.status >= 500)) checkConfig()
    } finally {
      setPending('')
    }
  }

  return (
    <div className="sm-home" id="top">
      <header className="sm-home-header">
        <div className="header-inner">
          <a href="#top" className="brand" aria-label="SM Digital home">
            <img src="/sm-digital-logo.png" alt="SM Digital" width="504" height="149" />
          </a>
          <nav aria-label="Primary">
            <a href="#workspace">Workspace</a>
            <a href="#documents">Documents</a>
          </nav>
        </div>
      </header>

      <main className="page-wrap">
        <section className="screen-in" id="workspace" aria-labelledby="workspace-title">
          <div className="hero">
            <h1 className="sm-font-display" id="workspace-title">Ask your documents</h1>
            <p className="sm-text-muted">Search across your files or ask a question and check the passages behind the answer.</p>
          </div>
          <form className="composer sm-surface" onSubmit={submit}>
            <textarea
              className="prompt"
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
                <select aria-label="Search in" value={selectedId} onChange={event => setScope(event.target.value)}>
                  <option value="">All ready documents</option>
                  {ready.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
                </select>
              </label>
              <div className="actions">
                <button className="button button-secondary" type="submit" value="search" disabled={!prompt.trim() || !!pending}>
                  <Search size={17} aria-hidden="true" /> Search
                </button>
                <button className="button button-primary" type="submit" value="chat" disabled={!configured || !prompt.trim() || !!pending}>
                  <ArrowUp size={17} aria-hidden="true" /> Ask
                </button>
              </div>
            </div>
          </form>
          {(configured === false || configError) && (
            <div className={`notice${configError ? ' notice-error' : ''}`}>
              {configError ? <p role="alert">{configError}</p> : (
                <p>
                  To enable answers, set <code>SM_LLM_BASE_URL</code>, <code>SM_LLM_MODEL</code>, and{' '}
                  <code>SM_LLM_API_KEY</code> in the server’s <code>.env</code> file and restart it. You can still search documents.
                </p>
              )}
              <button className="button button-secondary" type="button" onClick={checkConfig}>Check answer setup</button>
            </div>
          )}
          {queryError && <p className="notice notice-error" role="alert">{queryError}</p>}
          <div className="query-progress" role="status">
            {pending === 'search' && 'Searching documents…'}
            {pending === 'chat' && 'Looking up passages for your answer…'}
          </div>
        </section>

        <div className={`work-area${results.length ? ' has-results' : ''}`}>
          {!!results.length && (
            <section className="thread" aria-label="Search and chat history" aria-live="polite">
              {results.map((result, index) => (
                <div ref={index === results.length - 1 ? latestResult : null} key={index}>
                  <ChatMessage result={result} onSelectSource={setSelectedSource} />
                </div>
              ))}
            </section>
          )}
          <Documents documents={documents} loading={loading} error={error} uploading={uploading} onUpload={upload} onRetry={retry} />
        </div>
      </main>

      {selectedSource && <SourceExcerpt source={selectedSource} onClose={() => setSelectedSource(null)} />}
    </div>
  )
}
