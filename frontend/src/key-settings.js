import { request } from './api'

const jsonHeaders = { 'Content-Type': 'application/json' }

export const addProviderKey = apiKey => request('keys', {
  method: 'POST',
  headers: jsonHeaders,
  body: JSON.stringify({ api_key: apiKey }),
})

export const removeProviderKey = provider => request(`keys/${encodeURIComponent(provider)}`, { method: 'DELETE' })

export const selectProviderModel = (provider, model) => request('model', {
  method: 'PUT',
  headers: jsonHeaders,
  body: JSON.stringify({ provider, model }),
})
