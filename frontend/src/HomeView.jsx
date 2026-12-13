import { ArrowRight, ArrowUp, FileText, FolderClosed, Paperclip, Search, SquarePen } from 'lucide-react'
import './landing.css'

const features = [
  [FileText, 'Page-linked sources'],
  [FolderClosed, 'Chats and workspaces'],
  [Search, 'Search and technical extraction'],
]

function ChatPreview() {
  return (
    <figure className="landing-chat-preview" aria-label="Chat preview">
      <div className="landing-preview-frame">
        <aside className="landing-preview-sidebar" aria-label="Chat navigation">
          <div className="landing-preview-brand">
            <img src="/sm-digital-logo.png" alt="SM Digital" width="504" height="149" />
          </div>
          <ul className="landing-preview-nav">
            <li><SquarePen size={15} aria-hidden="true" /><span>New chat</span></li>
            <li><FolderClosed size={15} aria-hidden="true" /><span>Workspaces</span></li>
            <li><Search size={15} aria-hidden="true" /><span>Search documents</span></li>
          </ul>
        </aside>

        <div className="landing-preview-main">
          <div className="landing-preview-thread" aria-hidden="true" />

          <div className="landing-preview-composer">
            <div className="landing-preview-composer-tools" aria-hidden="true">
              <Paperclip size={17} />
              <span><ArrowUp size={16} /></span>
            </div>
          </div>
        </div>
      </div>
    </figure>
  )
}

export default function HomeView() {
  return (
    <div className="landing">
      <header className="landing-header">
        <div className="landing-width landing-header-inner">
          <a className="landing-logo" href="/home">
            <img src="/sm-digital-logo.png" alt="SM Digital home" width="504" height="149" />
          </a>
          <nav aria-label="Primary">
            <a href="/chat">Chat</a>
          </nav>
        </div>
      </header>

      <main className="landing-width landing-hero" aria-labelledby="landing-title">
        <section className="landing-intro">
          <h1 id="landing-title"><span>Ask your files.</span>{' '}<span>Find the source.</span></h1>
          <p>Search project documents and trace answers to their source.</p>
          <ul className="landing-features">
            {features.map(([Icon, text]) => (
              <li key={text}><Icon size={20} strokeWidth={1.75} aria-hidden="true" /><span>{text}</span></li>
            ))}
          </ul>
          <a className="landing-start" href="/chat">
            Start chatting <ArrowRight size={18} aria-hidden="true" />
          </a>
        </section>
        <ChatPreview />
      </main>
    </div>
  )
}
