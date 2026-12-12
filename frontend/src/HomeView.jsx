import { ArrowRight, FileText, MessageSquare, ScanText, Search } from 'lucide-react'
import './landing.css'

function ChatPreview() {
  return (
    <div className="landing-preview landing-answer-preview">
      <p className="landing-preview-question">When do we start a rollback?</p>
      <p className="landing-preview-answer">
        When the production error rate exceeds 2% for five consecutive minutes.
      </p>
      <div className="landing-preview-source">
        <FileText size={14} aria-hidden="true" />
        <span>Release approval SOP · Rollback trigger</span>
      </div>
    </div>
  )
}

function ExtractionPreview() {
  return (
    <div className="landing-preview landing-extraction-preview">
      <p className="landing-preview-filename">
        <FileText size={14} aria-hidden="true" /> Atlas technical proposal
      </p>
      <dl>
        <div><dt>Integrity check</dt><dd>SHA-256 checksums</dd></div>
        <div><dt>Recovery target</dt><dd>45 minutes</dd></div>
        <div><dt>Evidence</dt><dd>Proposal, p. 1</dd></div>
      </dl>
    </div>
  )
}

const previousDocuments = [
  ['Atlas technical proposal', 'PDF'],
  ['Operations handoff', 'DOCX'],
  ['Release approval SOP', 'TXT'],
]

function DocumentsPreview() {
  return (
    <div className="landing-preview landing-documents-preview">
      <p className="landing-preview-filename">
        <Search size={14} aria-hidden="true" /> Previously uploaded
      </p>
      <ul>
        {previousDocuments.map(([name, format]) => (
          <li key={name}>
            <FileText size={14} aria-hidden="true" />
            <span>{name}</span>
            <span className="landing-format">{format}</span>
          </li>
        ))}
      </ul>
    </div>
  )
}

const examples = [
  {
    title: 'Ask with sources',
    description: 'Open the passage behind an answer and check it in context.',
    Icon: MessageSquare,
    Preview: ChatPreview,
  },
  {
    title: 'Extract technical requirements',
    description: 'Pull requirements, dependencies, and risks from specs and handoffs.',
    Icon: ScanText,
    Preview: ExtractionPreview,
  },
  {
    title: 'Revisit past documents',
    description: 'Browse earlier uploads or narrow your search to one document.',
    Icon: FileText,
    Preview: DocumentsPreview,
  },
]

export default function HomeView() {
  return (
    <div className="landing">
      <header className="landing-header">
        <div className="landing-width landing-header-inner">
          <a className="landing-logo" href="/home">
            <img src="/sm-digital-logo.png" alt="SM Digital home" width="504" height="149" />
          </a>
          <nav aria-label="Primary">
            <a href="#examples">Examples</a>
            <a href="/chat">Chat</a>
          </nav>
        </div>
      </header>

      <main className="landing-width">
        <section className="landing-hero" aria-labelledby="landing-title">
          <h1 id="landing-title">Your team’s knowledge, in reach</h1>
          <p>Ask questions about project files, technical specifications, and SOPs. See where each answer came from.</p>
          <a className="landing-start" href="/chat">
            Start chatting <ArrowRight size={18} aria-hidden="true" />
          </a>
        </section>

        <section className="landing-examples" id="examples" aria-labelledby="landing-examples-title">
          <div className="landing-examples-heading">
            <h2 id="landing-examples-title">See what the assistant can do</h2>
            <p>Examples from sample documents</p>
          </div>
          <div className="landing-grid">
            {examples.map(({ title, description, Icon, Preview }) => (
              <article className="landing-example" key={title}>
                <div className="landing-example-copy">
                  <Icon size={20} strokeWidth={1.7} aria-hidden="true" />
                  <h3>{title}</h3>
                  <p>{description}</p>
                </div>
                <Preview />
              </article>
            ))}
          </div>
        </section>
      </main>
    </div>
  )
}
