async function request(path, options = {}) {
  let response
  try {
    response = await fetch(`/api/${path}`, options)
  } catch (error) {
    if (error.name === 'AbortError') throw error
    throw new Error('Cannot reach the document server. Check that it is running.', { cause: error })
  }
  const body = await response.json().catch(() => null)
  if (!response.ok || body === null) {
    const error = new Error(typeof body?.detail === 'string'
      ? body.detail
      : 'The document server could not complete the request.')
    error.status = response.status
    throw error
  }
  return body
}

export const getConfig = (signal) => request('config', { signal })
export const getDocuments = (signal) => request('documents', { signal })

export function uploadDocument(file) {
  const body = new FormData()
  body.append('file', file)
  return request('documents', { method: 'POST', body })
}

export function queryDocuments(action, question, documentId) {
  const body = { question }
  if (documentId) body.document_ids = [documentId]
  return request(action, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
}

export const getDocumentPassages = (documentId, offset, signal) => request(`documents/${encodeURIComponent(documentId)}/passages?offset=${offset}`, { signal })

export const saveConfig = (config) => request('config', {
  method: 'PUT',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(config),
})

export const resetConfig = () => request('config', { method: 'DELETE' })

export const extractDocument = (documentId) => request('extract', {
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({ document_ids: [documentId] }),
})
