import { useEffect, useRef, useState } from 'react'
import { ArrowUp, FileText, Menu, Plus, Search, Sparkles } from 'lucide-react'
import ChatMessage, { sourceKey } from './ChatMessage'
import CitationReader from './CitationReader'
import { GlobalDocumentSearch, UploadControls, WorkspacePanel } from './DocumentTools'
import Documents from './Documents'
import ModelPicker from './ModelPicker'
import ModelSettings from './ModelSettings'
import WorkspaceSidebar, { WorkspaceDialog } from './WorkspaceSidebar'
import { createChat, createWorkspace, extractDocument, getChat, getConfig, getDocuments, getOrganization, queryDocuments, uploadDocument } from './api'
import './workspace.css'

const EMPTY_ORGANIZATION = { workspaces: [], chats: [] }
const PENDING_STATUSES = new Set(['queued', 'processing'])
const DOCUMENT_EXTENSIONS = /\.(pdf|docx|txt)$/i

function getSelection() {
  const params = new URLSearchParams(window.location.search)
  const chatId = params.get('chat')
  const workspaceId = params.get('workspace')
  return chatId ? { chatId } : workspaceId ? { workspaceId } : {}
}

function selectionKey(selection) {
  return selection.chatId ? `chat:${selection.chatId}` :
    selection.workspaceId ? `workspace:${selection.workspaceId}` : 'new'
}

function useDocumentList(chatId, workspaceId, activityToken) {
  const [documents, setDocuments] = useState([])
  const [loading, setLoading] = useState(Boolean(chatId || workspaceId))
  const [loadError, setLoadError] = useState('')
  const [attempt, setAttempt] = useState(0)
  const [uploadState, setUploadState] = useState(null)
  const [uploadError, setUploadError] = useState('')
  const refresh = () => setAttempt(n => n + 1)

  useEffect(() => {
    if (!chatId && !workspaceId) return
    const target = { chatId, workspaceId }
    const controller = new AbortController()
    let timer

    async function load() {
      let poll = false
      try {
        const next = await getDocuments(target, controller.signal)
        if (controller.signal.aborted) return
        setDocuments(next)
        setLoadError('')
        poll = next.some(item => PENDING_STATUSES.has(item.status))
      } catch (err) {
        if (controller.signal.aborted) return
        setLoadError(err.message)
      } finally {
        if (!controller.signal.aborted) setLoading(false)
      }
      if (poll) timer = window.setTimeout(load, 1100)
    }

    load()
    return () => {
      controller.abort()
      window.clearTimeout(timer)
    }
  }, [chatId, workspaceId, attempt, activityToken])

  async function upload(files, target) {
    const supported = files.filter(file => DOCUMENT_EXTENSIONS.test(file.name))
    const skipped = files.length - supported.length
    const notices = []
    if (skipped) notices.push(`${skipped} unsupported file${skipped === 1 ? '' : 's'} skipped. Upload PDF, DOCX, or TXT files.`)
    setUploadError('')
    for (const [index, file] of supported.entries()) {
      setUploadState({ current: index + 1, total: supported.length })
      try {
        const item = await uploadDocument(file, target)
        const path = item.relative_path || file.webkitRelativePath || item.name
        setDocuments(previous => [
          { ...item, relative_path: path },
          ...previous.filter(document => document.id !== item.id || (document.relative_path || document.name) !== path),
        ])
      } catch (err) {
        notices.push(`${file.name}: ${err.message}`)
      }
    }
    setUploadState(null)
    const notice = notices.length > 4 ? `${notices.slice(0, 4).join(' ')} ${notices.length - 4} more.` : notices.join(' ')
    setUploadError(notice)
    if (supported.length) refresh()
    return notice
  }

  return { documents, loading, loadError, refresh, uploadState, uploadError, upload }
}

function ChatView({ chatId, workspace, config, configError, onConfig, onRetryConfig, onSettings, onOpenChat, onActivity, onUploadNotice, initialUploadNotice, activityToken }) {
  const [createdChatId, setCreatedChatId] = useState('')
  const activeChatId = chatId ?? createdChatId
  const state = useDocumentList(activeChatId, workspace?.id, activityToken)
  const { documents, uploadState, uploadError, upload } = state
  const [chat, setChat] = useState(null)
  const [results, setResults] = useState([])
  const [scope, setScope] = useState('')
  const [prompt, setPrompt] = useState('')
  const [pending, setPending] = useState('')
  const [error, setError] = useState('')
  const [historyError, setHistoryError] = useState('')
  const [historyAttempt, setHistoryAttempt] = useState(0)
  const [documentsOpen, setDocumentsOpen] = useState(false)
  const [source, setSource] = useState(null)
  const [creating, setCreating] = useState(false)
  const latestResult = useRef(null)
  const composer = useRef(null)
  const sourceTrigger = useRef('')
  const creatingOrUploading = useRef(false)
  const pendingChat = useRef(null)
  const configured = config?.configured === true
  const ready = documents.filter(item => item.status === 'ready').filter((item, index, list) => list.findIndex(candidate => candidate.id === item.id) === index)
  const selected = ready.find(item => item.id === scope)

  useEffect(() => {
    if (!chatId) return
    const controller = new AbortController()
    getChat(chatId, controller.signal).then(next => {
      if (controller.signal.aborted) return
      setChat(next)
      setResults(next.messages)
      setHistoryError('')
    }, err => {
      if (!controller.signal.aborted) setHistoryError(err.message)
    })
    return () => controller.abort()
  }, [chatId, historyAttempt])

  useEffect(() => {
    latestResult.current?.scrollIntoView({ block: 'end', container: 'nearest' })
  }, [results.length])

  function focusDocument(id) {
    setScope(id)
    setDocumentsOpen(false)
    requestAnimationFrame(() => composer.current?.focus())
  }

  function openSource(nextSource) {
    sourceTrigger.current = sourceKey(nextSource)
    setSource(nextSource)
  }

  function closeSource() {
    setSource(null)
    requestAnimationFrame(() => {
      const trigger = [...document.querySelectorAll('[data-source-key]')]
        .find(element => element.dataset.sourceKey === sourceTrigger.current)
      trigger?.focus()
    })
  }

  async function addFiles(files) {
    if (creatingOrUploading.current) return
    creatingOrUploading.current = true
    setCreating(true)
    setError('')
    try {
      if (files.some(file => DOCUMENT_EXTENSIONS.test(file.name)) && !chatId && !workspace) {
        if (!pendingChat.current) {
          pendingChat.current = await createChat()
          setCreatedChatId(pendingChat.current.id)
          onOpenChat(pendingChat.current)
        }
      }
      const targetChatId = activeChatId || pendingChat.current?.id
      const notice = await upload(files, workspace ? { workspaceId: workspace.id } : { chatId: targetChatId })
      if (pendingChat.current) onUploadNotice(pendingChat.current.id, notice)
      if (targetChatId) onActivity()
    } catch (err) {
      setError(err.message)
    } finally {
      creatingOrUploading.current = false
      setCreating(false)
    }
  }

  async function runQuery(action, question, documentId) {
    if (creatingOrUploading.current || pending || (chatId && !chat)) return
    creatingOrUploading.current = true
    setPending(action)
    setError('')
    let newChat
    let succeeded = false
    try {
      if (!chatId && !pendingChat.current) {
        pendingChat.current = await createChat(workspace?.id)
        newChat = pendingChat.current
        setCreatedChatId(newChat.id)
      }
      const activeId = activeChatId || pendingChat.current.id
      const response = action === 'extract'
        ? await extractDocument(documentId, activeId, config?.config_version)
        : await queryDocuments(action, question, documentId, activeId, config?.config_version)
      setResults(previous => [...previous, { ...response, action, question }])
      if (action !== 'extract') setPrompt(current => current === prompt ? '' : current)
      succeeded = true
      if (newChat || (!chatId && pendingChat.current)) newChat = pendingChat.current
      pendingChat.current = null
      onActivity()
    } catch (err) {
      setError(err.message)
      if (action !== 'search' && [409, 503].includes(err.status)) onRetryConfig()
    } finally {
      setPending('')
      creatingOrUploading.current = false
      if (newChat && succeeded) onOpenChat(newChat)
    }
  }

  function submit(event) {
    event.preventDefault()
    const question = prompt.trim()
    const action = event.nativeEvent.submitter?.value ?? (configured ? 'chat' : 'search')
    if (question && (action === 'search' || configured)) runQuery(action, question, selected?.id)
  }

  function extract() {
    if (selected && configured) runQuery('extract', `Extract technical details from ${selected.name}`, selected.id)
  }

  async function beginWorkspaceChat() {
    if (creatingOrUploading.current) return
    creatingOrUploading.current = true
    setCreating(true)
    setError('')
    try {
      onOpenChat(await createChat(workspace.id))
    } catch (err) {
      setError(err.message)
    } finally {
      creatingOrUploading.current = false
      setCreating(false)
    }
  }

  const documentList = <Documents documents={documents} loading={state.loading} error={state.loadError} onRetry={state.refresh} selectedId={scope} onScope={workspace ? undefined : focusDocument} target={workspace ? { workspaceId: workspace.id } : activeChatId ? { chatId: activeChatId } : undefined} />
  const uploadNotice = uploadState && `Uploading ${uploadState.current} of ${uploadState.total}…`
  const busyComposer = Boolean(pending || creating || (chatId && !chat))

  if (workspace) {
    return (
      <section className="workspace-overview" aria-labelledby="workspace-title">
        <div className="workspace-overview-inner">
          <h1 id="workspace-title">{workspace.name}</h1>
          <p>Files added here are available in every chat in this workspace.</p>
          <button className="button button-primary" type="button" onClick={beginWorkspaceChat} disabled={creating}><Plus size={17} aria-hidden="true" /> New workspace chat</button>
          <section className="workspace-files">
            <header><h2>Shared documents</h2><UploadControls onFiles={addFiles} disabled={creating} /></header>
            <p className="formats">PDF, DOCX, or TXT</p>
            {uploadNotice && <p role="status">{uploadNotice}</p>}
            {(error || uploadError) && <p role="alert" className="notice notice-error">{error || uploadError}</p>}
            {documentList}
          </section>
        </div>
      </section>
    )
  }

  return (
    <section className={`workspace-chat${source ? ' has-citation-reader' : ''}`} aria-labelledby="workspace-title">
      <div className="workspace-chat-main">
      <div className="workspace-scroll">
        {historyError ? (
          <div className="workspace-empty">
            <p role="alert">{historyError}</p>
            <button className="button button-secondary" type="button" onClick={() => setHistoryAttempt(n => n + 1)}>Retry chat</button>
          </div>
        ) : !results.length ? (
          <div className="workspace-empty">
            <h1 id="workspace-title">Ask your documents</h1>
            <p>Search and ask across your project documents.</p>
          </div>
        ) : (
          <section className="thread" aria-label="Conversation" aria-live="polite">
            <h1 id="workspace-title" className="visually-hidden">{chat?.title || 'Conversation'}</h1>
            {results.map((result, index) => (
              <div ref={index === results.length - 1 ? latestResult : null} key={result.id ?? index}>
                <ChatMessage result={result} onSelectSource={openSource} />
              </div>
            ))}
          </section>
        )}
      </div>
      <div className="workspace-compose-area">
        {configError && (
          <div className="notice notice-error">
            <p role="alert">{configError}</p>
            <button className="button button-secondary" type="button" onClick={onRetryConfig}>Check answer setup</button>
          </div>
        )}
        {(error || uploadError || initialUploadNotice) && <p className="notice notice-error" role="alert">{error || uploadError || initialUploadNotice}</p>}
        <div className="query-progress" role="status">
          {uploadNotice || { search: 'Searching documents…', chat: 'Looking up passages for your answer…', extract: 'Extracting technical details…' }[pending]}
        </div>
        <form className="composer sm-surface" onSubmit={submit}>
          <textarea className="prompt" ref={composer} aria-label="Ask or search your documents" placeholder="Ask a question or find a passage…" rows="2" maxLength="2000" value={prompt} onChange={event => setPrompt(event.target.value)}
            onKeyDown={event => {
              if (event.key !== 'Enter' || event.shiftKey || event.nativeEvent.isComposing) return
              event.preventDefault()
              event.currentTarget.form.requestSubmit()
            }}
          />
          <div className="composer-tools">
            <div className="composer-group">
              <UploadControls onFiles={addFiles} disabled={creating} />
              {!!documents.length || state.loading || state.loadError ? <button className="composer-icon" type="button" aria-label="Chat documents" title="Chat documents" onClick={() => setDocumentsOpen(true)}><FileText size={18} aria-hidden="true" /></button> : null}
              {!!ready.length && (
                <label className="scope">
                  <span className="visually-hidden">Search in</span>
                  <select value={selected?.id ?? ''} onChange={event => setScope(event.target.value)}>
                    <option value="">All chat documents</option>
                    {ready.map(item => <option key={item.id} value={item.id}>{item.relative_path || item.name}</option>)}
                  </select>
                </label>
              )}
            </div>
            <div className="composer-group composer-actions">
              <ModelPicker config={config} onApply={onConfig} onOpenSettings={onSettings} />
              <button className="composer-icon" type="button" onClick={extract} disabled={!selected || !configured || busyComposer} title="Extract technical details from the selected document" aria-label="Extract technical details"><Sparkles size={18} aria-hidden="true" /></button>
              <button className="composer-icon" type="submit" value="search" disabled={!prompt.trim() || busyComposer} title="Search in this chat" aria-label="Search"><Search size={18} aria-hidden="true" /></button>
              <button className="composer-send" type="submit" value="chat" disabled={!configured || !prompt.trim() || busyComposer} title="Ask" aria-label="Ask"><ArrowUp size={19} aria-hidden="true" /></button>
            </div>
          </div>
        </form>
      </div>
      </div>
      {documentsOpen && <WorkspacePanel title="Chat documents" onClose={() => setDocumentsOpen(false)}>{documentList}</WorkspacePanel>}
      {source && <CitationReader source={source} target={{ chatId: activeChatId }} onClose={closeSource} />}
    </section>
  )
}

export default function ChatWorkspace() {
  const [selection, setSelection] = useState(getSelection)
  const [organization, setOrganization] = useState(EMPTY_ORGANIZATION)
  const [organizationLoaded, setOrganizationLoaded] = useState(false)
  const [uploadNotices, setUploadNotices] = useState({})
  const [organizationError, setOrganizationError] = useState('')
  const [organizationAttempt, setOrganizationAttempt] = useState(0)
  const [config, setConfig] = useState(null)
  const [configError, setConfigError] = useState('')
  const [configAttempt, setConfigAttempt] = useState(0)
  const [sidebarOpen, setSidebarOpen] = useState(false)
  const [dialog, setDialog] = useState('')
  const newChatPending = useRef(false)
  const sidebarTrigger = useRef(null)
  const workspace = organization.workspaces.find(item => item.id === selection.workspaceId)
  const chat = organization.chats.find(item => item.id === selection.chatId)
  const parent = organization.workspaces.find(item => item.id === chat?.workspace_id)
  const refresh = () => setOrganizationAttempt(n => n + 1)

  useEffect(() => {
    function restoreSelection() {
      setSelection(getSelection())
    }
    window.addEventListener('popstate', restoreSelection)
    return () => window.removeEventListener('popstate', restoreSelection)
  }, [])

  useEffect(() => {
    const controller = new AbortController()
    getOrganization(controller.signal).then(next => {
      if (controller.signal.aborted) return
      setOrganization(next)
      setOrganizationLoaded(true)
      setOrganizationError('')
    }, err => {
      if (!controller.signal.aborted) setOrganizationError(err.message)
    })
    return () => controller.abort()
  }, [organizationAttempt])

  useEffect(() => {
    const controller = new AbortController()
    getConfig(controller.signal).then(next => {
      if (controller.signal.aborted) return
      setConfig(next)
      setConfigError('')
    }, err => {
      if (controller.signal.aborted) return
      setConfig(null)
      setConfigError(err.message)
    })
    return () => controller.abort()
  }, [configAttempt])

  function select(next) {
    const params = new URLSearchParams()
    if (next.chatId) params.set('chat', next.chatId)
    if (next.workspaceId) params.set('workspace', next.workspaceId)
    if (selectionKey(next) !== selectionKey(getSelection())) {
      window.history.pushState(null, '', params.size ? `/chat?${params}` : '/chat')
    }
    setSelection(next)
    setSidebarOpen(false)
  }

  function openChat(next) {
    refresh()
    if (selectionKey(selection) === selectionKey(getSelection())) select({ chatId: next.id })
  }

  async function addChat(workspaceId) {
    if (newChatPending.current) return
    newChatPending.current = true
    try {
      openChat(await createChat(workspaceId))
    } catch (err) {
      setOrganizationError(err.message)
    } finally {
      newChatPending.current = false
    }
  }

  async function addWorkspace(name) {
    const item = await createWorkspace(name)
    setOrganization(previous => ({ ...previous, workspaces: [...previous.workspaces, item] }))
    select({ workspaceId: item.id })
    refresh()
  }

  function closeSidebar() {
    setSidebarOpen(false)
    sidebarTrigger.current?.focus()
  }

  function applyConfig(next) {
    setConfig(next)
    setConfigError('')
    setConfigAttempt(n => n + 1)
  }

  function keepUploadNotice(chatId, notice) {
    setUploadNotices(previous => ({ ...previous, [chatId]: notice }))
  }

  const title = workspace?.name ?? chat?.title ?? 'New chat'

  return (
    <div className="sm-workspace">
      <WorkspaceSidebar open={sidebarOpen} organization={organization} selection={selection} onSelect={select} onNewChat={addChat} onNewWorkspace={() => setDialog('workspace')} onSearch={() => setDialog('search')} onSettings={() => setDialog('settings')} onClose={closeSidebar} error={organizationError} onRetry={refresh} />
      <main className="workspace-main">
        <header className="workspace-topbar">
          <button ref={sidebarTrigger} type="button" className="sidebar-icon sidebar-open" aria-label="Open sidebar" aria-expanded={sidebarOpen} aria-controls="chat-navigation" onClick={() => setSidebarOpen(!sidebarOpen)}><Menu size={20} aria-hidden="true" /></button>
          <div className="workspace-crumb">
            {parent && <button type="button" onClick={() => select({ workspaceId: parent.id })}>{parent.name}</button>}
            <span title={title}>{title}</span>
          </div>
        </header>
        {selection.workspaceId && !workspace ? (
          <div className="workspace-empty" role="status">
            <p>{organizationError || (organizationLoaded ? 'This workspace could not be found.' : 'Loading workspace…')}</p>
            {organizationLoaded && !organizationError && <button className="button button-secondary" type="button" onClick={() => select({})}>Start a new chat</button>}
          </div>
        ) : (
          <ChatView key={selectionKey(selection)} chatId={selection.chatId} workspace={workspace} config={config} configError={configError} onConfig={applyConfig} onRetryConfig={() => setConfigAttempt(n => n + 1)} onSettings={() => setDialog('settings')} onOpenChat={openChat} onActivity={refresh} onUploadNotice={keepUploadNotice} initialUploadNotice={uploadNotices[selection.chatId] || ''} activityToken={organizationAttempt} />
        )}
      </main>
      {dialog === 'workspace' && <WorkspaceDialog onCreate={addWorkspace} onClose={() => setDialog('')} />}
      {dialog === 'search' && <GlobalDocumentSearch onClose={() => setDialog('')} />}
      {dialog === 'settings' && <ModelSettings config={config} onApply={applyConfig} onClose={() => setDialog('')} />}
    </div>
  )
}
