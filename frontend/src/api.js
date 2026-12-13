export async function request(path, options = {}) {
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

const jsonRequest = (path, body, method = 'POST') => request(path, {
  method,
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(body),
})

function documentPath({ chatId, workspaceId } = {}) {
  const params = new URLSearchParams()
  if (chatId) params.set('chat_id', chatId)
  if (workspaceId) params.set('workspace_id', workspaceId)
  return params.size ? `documents?${params}` : 'documents'
}

export const getConfig = (signal) => request('config', { signal })
export const getOrganization = (signal) => request('organization', { signal })
export const getChat = (id, signal) => request(`chats/${encodeURIComponent(id)}`, { signal })
export const createChat = (workspaceId) => jsonRequest('chats', { workspace_id: workspaceId ?? null })
export const createWorkspace = (name) => jsonRequest('workspaces', { name })
export const getDocuments = (target, signal) => request(documentPath(target), { signal })

export function uploadDocument(file, target) {
  const body = new FormData()
  body.append('file', file)
  if (file.webkitRelativePath) body.append('relative_path', file.webkitRelativePath)
  return request(documentPath(target), { method: 'POST', body })
}

export function queryDocuments(action, question, documentId, chatId, configVersion) {
  const body = { question }
  if (documentId) body.document_ids = [documentId]
  if (chatId) body.chat_id = chatId
  if (configVersion && action !== 'search') body.config_version = configVersion
  return jsonRequest(action, body)
}

export const getDocumentPassages = (documentId, offset, target, signal, limit) => {
  const params = new URLSearchParams({ offset: String(offset) })
  if (limit !== undefined) params.set('limit', String(limit))
  if (target?.chatId) params.set('chat_id', target.chatId)
  if (target?.workspaceId) params.set('workspace_id', target.workspaceId)
  return request(`documents/${encodeURIComponent(documentId)}/passages?${params}`, { signal })
}

export const saveConfig = (config) => jsonRequest('config', config, 'PUT')
export const resetConfig = () => request('config', { method: 'DELETE' })

export function extractDocument(documentId, chatId, configVersion) {
  const body = { document_ids: [documentId] }
  if (chatId) body.chat_id = chatId
  if (configVersion) body.config_version = configVersion
  return jsonRequest('extract', body)
}
