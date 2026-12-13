import { useEffect, useRef, useState } from 'react'
import { ChevronDown, Folder, MessageSquare, Plus, Search, Settings2, SquarePen, X } from 'lucide-react'

function ChatLink({ chat, active, onSelect }) {
  return (
    <button
      className="sidebar-row sidebar-chat"
      type="button"
      aria-current={active ? 'page' : undefined}
      onClick={() => onSelect(chat.id)}
      title={chat.title}
    >
      <MessageSquare size={15} aria-hidden="true" />
      <span>{chat.title}</span>
    </button>
  )
}

function WorkspaceGroup({ workspace, chats, selection, onSelect, onSelectChat, onNewChat }) {
  const active = selection.workspaceId === workspace.id || chats.some(chat => chat.id === selection.chatId)
  const [expanded, setExpanded] = useState(null)
  const open = expanded ?? active

  return (
    <div className="sidebar-group">
      <div className="sidebar-workspace">
        <button
          className="sidebar-row"
          type="button"
          aria-current={selection.workspaceId === workspace.id ? 'page' : undefined}
          onClick={() => { onSelect(workspace.id); setExpanded(true) }}
          title={workspace.name}
        >
          <Folder size={16} aria-hidden="true" /><span>{workspace.name}</span>
        </button>
        <button
          className="sidebar-icon"
          aria-expanded={open}
          type="button"
          aria-label={`${open ? 'Collapse' : 'Expand'} ${workspace.name}`}
          onClick={() => setExpanded(!open)}
        >
          <ChevronDown size={16} aria-hidden="true" />
        </button>
      </div>
      {open && (
        <div className="sidebar-child-chats">
          <button className="sidebar-row" type="button" aria-label={`New chat in ${workspace.name}`} onClick={() => onNewChat(workspace.id)}>
            <Plus size={15} aria-hidden="true" /> New chat
          </button>
          {chats.map(chat => <ChatLink key={chat.id} chat={chat} active={chat.id === selection.chatId} onSelect={onSelectChat} />)}
        </div>
      )}
    </div>
  )
}

export default function WorkspaceSidebar({ open, organization, selection, onSelect, onNewChat, onNewWorkspace, onSearch, onSettings, onClose, error, onRetry }) {
  const { workspaces, chats } = organization
  const localChats = chats.filter(chat => !chat.workspace_id)

  return (
    <aside className={`workspace-sidebar${open ? ' is-open' : ''}`} id="chat-navigation" aria-label="Chat sidebar">
      <header className="sidebar-header">
        <a href="/home" className="workspace-brand">
          <img src="/sm-digital-logo.png" alt="SM Digital home" width="504" height="149" />
        </a>
        <button className="sidebar-icon sidebar-close" type="button" aria-label="Close sidebar" onClick={onClose}><X size={19} aria-hidden="true" /></button>
      </header>
      <nav className="sidebar-content" aria-label="Chats and workspaces">
        <div className="sidebar-actions">
          <button className="sidebar-row sidebar-new-chat" type="button" onClick={() => onNewChat()}><SquarePen size={18} aria-hidden="true" /> New chat</button>
          <button className="sidebar-row" type="button" onClick={onSearch}><Search size={18} aria-hidden="true" /> Search</button>
        </div>
        <section className="sidebar-section" aria-labelledby="sidebar-workspaces-title">
          <div className="sidebar-section-heading">
            <h2 id="sidebar-workspaces-title">Workspaces</h2>
            <button className="sidebar-icon" type="button" aria-label="New workspace" onClick={onNewWorkspace}><Plus size={17} aria-hidden="true" /></button>
          </div>
          {workspaces.map(workspace => (
            <WorkspaceGroup
              key={workspace.id}
              workspace={workspace}
              chats={chats.filter(chat => chat.workspace_id === workspace.id)}
              selection={selection}
              onSelect={id => onSelect({ workspaceId: id })}
              onSelectChat={id => onSelect({ chatId: id })}
              onNewChat={onNewChat}
            />
          ))}
          {!workspaces.length && <p className="sidebar-empty">Group related chats and documents.</p>}
        </section>
        <section className="sidebar-section" aria-labelledby="sidebar-chats-title">
          <h2 id="sidebar-chats-title">Chat history</h2>
          {localChats.map(chat => <ChatLink key={chat.id} chat={chat} active={chat.id === selection.chatId} onSelect={id => onSelect({ chatId: id })} />)}
          {!localChats.length && <p className="sidebar-empty">New chats appear here.</p>}
        </section>
        {error && <div className="sidebar-error"><p role="alert">{error}</p><button className="button button-secondary" type="button" onClick={onRetry}>Retry sidebar</button></div>}
      </nav>
      <div className="sidebar-footer">
        <button className="sidebar-row" type="button" onClick={onSettings}><Settings2 size={18} aria-hidden="true" /> API keys</button>
      </div>
    </aside>
  )
}

export function WorkspaceDialog({ onCreate, onClose }) {
  const dialog = useRef(null)
  const [name, setName] = useState('')
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    if (!dialog.current.open) dialog.current.showModal()
  }, [])

  async function submit(event) {
    event.preventDefault()
    if (!name.trim() || pending) return
    setPending(true)
    setError('')
    try {
      await onCreate(name.trim())
      dialog.current?.close()
    } catch (err) {
      setError(err.message)
    } finally {
      setPending(false)
    }
  }

  return (
    <dialog ref={dialog} className="source-dialog" aria-labelledby="new-workspace-title" onClose={onClose}>
      <div className="source-heading">
        <h2 id="new-workspace-title">New workspace</h2>
        <form method="dialog"><button className="close-source" type="submit" aria-label="Close new workspace"><X size={20} aria-hidden="true" /></button></form>
      </div>
      <form className="organize-form" onSubmit={submit}>
        <label htmlFor="workspace-name">Workspace name</label>
        <input id="workspace-name" value={name} onChange={event => setName(event.target.value)} required maxLength={100} />
        {error && <p role="alert" className="notice notice-error">{error}</p>}
        <button className="button button-primary" type="submit" disabled={pending || !name.trim()}>Create workspace</button>
      </form>
    </dialog>
  )
}
