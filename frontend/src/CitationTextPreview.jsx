import { useEffect, useRef, useState } from 'react'
import { ArrowLeft, ArrowRight, LoaderCircle } from 'lucide-react'
import { getDocumentPassages } from './api'

const PAGE_SIZE = 7

function citationOffset({ chunk_id: chunkId }) {
  const ordinal = Number(chunkId?.match(/::([1-9]\d*)$/)?.[1])
  return Number.isSafeInteger(ordinal) ? Math.floor((ordinal - 1) / PAGE_SIZE) * PAGE_SIZE : 0
}

export default function CitationTextPreview({ source, target, plainText }) {
  const citationPage = citationOffset(source)
  const [offset, setOffset] = useState(citationPage)
  const [attempt, setAttempt] = useState(0)
  const [result, setResult] = useState(null)
  const viewport = useRef(null)
  const citation = useRef(null)
  const { chatId, workspaceId } = target
  const documentId = source.document_id

  useEffect(() => {
    const controller = new AbortController()
    getDocumentPassages(documentId, offset, { chatId, workspaceId }, controller.signal, PAGE_SIZE).then(
      data => {
        if (!controller.signal.aborted) setResult({ offset, attempt, data })
      },
      error => {
        if (!controller.signal.aborted) setResult({ offset, attempt, error: error.message })
      },
    )
    return () => controller.abort()
  }, [documentId, offset, chatId, workspaceId, attempt])

  const current = result?.offset === offset && result.attempt === attempt ? result : null
  const passages = current?.data?.sources
  const error = current?.error
  const nextOffset = current?.data?.next_offset
  const hasCitation = passages?.some(passage => passage.chunk_id === source.chunk_id)
  const atCitationPage = offset === citationPage
  const showExcerpt = Boolean(error || (atCitationPage && !hasCitation))
  const showNavigation = !atCitationPage || offset > 0 || (current ?? result)?.data?.next_offset != null

  useEffect(() => {
    if (current && viewport.current) viewport.current.scrollTop = Math.max(0, (citation.current?.offsetTop ?? 0) - 16)
  }, [current])

  function browse(next) {
    setOffset(next)
    setAttempt(value => value + 1)
  }

  return (
    <>
      <div ref={viewport} className={`citation-text-view${plainText ? ' citation-plain-text' : ''}`}
        role="region" aria-label="Document text" tabIndex={0}>
        {!current && <p className="citation-text-status" role="status"><LoaderCircle size={16} aria-hidden="true" /> Loading document text…</p>}
        {error && (
          <div className="citation-text-status">
            <p role="alert">{error}</p>
            <button className="button button-secondary" type="button" onClick={() => browse(offset)}>Retry</button>
          </div>
        )}
        {showExcerpt && (
          <section className="citation-passage is-cited">
            <h3>Saved excerpt · {source.location}</h3>
            <p>{source.excerpt}</p>
          </section>
        )}
        {passages?.map(passage => {
          const cited = passage.chunk_id === source.chunk_id
          return (
            <section key={passage.chunk_id} ref={cited ? citation : undefined} className={`citation-passage${cited ? ' is-cited' : ''}`}>
              <h3>{passage.location}{cited && <span className="citation-passage-label">Cited</span>}</h3>
              <p>{cited ? source.excerpt : passage.excerpt}</p>
            </section>
          )
        })}
      </div>
      {showNavigation && (
        <nav className="citation-text-navigation" aria-label="Browse document text">
          <button type="button" className="button button-secondary" disabled={!current || offset === 0}
            onClick={() => browse(Math.max(0, offset - PAGE_SIZE))}><ArrowLeft size={14} aria-hidden="true" /> Earlier</button>
          {!atCitationPage && (
            <button type="button" className="button button-secondary" onClick={() => browse(citationPage)}>Back to citation</button>
          )}
          <button type="button" className="button button-secondary" disabled={nextOffset == null}
            onClick={() => browse(nextOffset)}>Later <ArrowRight size={14} aria-hidden="true" /></button>
        </nav>
      )}
    </>
  )
}
