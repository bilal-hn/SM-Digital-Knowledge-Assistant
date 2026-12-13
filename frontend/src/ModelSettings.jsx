import { useEffect, useRef, useState } from 'react'
import { Plus, Trash2, X } from 'lucide-react'
import { resetConfig, saveConfig } from './api'
import { addProviderKey, removeProviderKey } from './key-settings'
import './key-settings.css'

function CustomEndpoint({ config, apply, pending }) {
  const [endpointDraft, setEndpointDraft] = useState(null)
  const [modelDraft, setModelDraft] = useState(null)
  const [key, setKey] = useState('')
  const baseUrl = endpointDraft ?? config?.base_url ?? ''
  const model = modelDraft ?? config?.model ?? ''
  const hasSavedKey = config?.has_key && baseUrl.trim().replace(/\/+$/, '') === config.base_url

  function submit(event) {
    event.preventDefault()
    const body = { base_url: baseUrl.trim(), model: model.trim() }
    if (key.trim()) body.api_key = key.trim()
    apply('custom', () => saveConfig(body), { close: true, clear: () => setKey('') })
  }

  return (
    <details className="key-custom">
      <summary>Advanced endpoint settings</summary>
      <form className="settings-form" onSubmit={submit}>
        <label>
          API base URL
          <input type="url" value={baseUrl} onChange={event => setEndpointDraft(event.target.value)} required placeholder="https://your-provider.example/v1" disabled={!!pending} />
        </label>
        <label>
          Model ID
          <input value={model} onChange={event => setModelDraft(event.target.value)} required autoComplete="off" placeholder="Provider model identifier" disabled={!!pending} />
        </label>
        <label>
          Custom API key
          <input type="password" value={key} onChange={event => setKey(event.target.value)} required={!hasSavedKey} autoComplete="new-password" placeholder={hasSavedKey ? 'Leave blank to keep current key' : 'Enter your API key'} disabled={!!pending} />
        </label>
        <div className="settings-actions">
          {config?.source === 'runtime' && (
            <button className="button button-secondary" type="button" disabled={!!pending} onClick={() => apply('reset', resetConfig, { close: true })}>
              {pending === 'reset' ? 'Resetting…' : 'Reset to server defaults'}
            </button>
          )}
          <button className="button button-primary" type="submit" disabled={!!pending}>
            {pending === 'custom' ? 'Saving…' : 'Save settings'}
          </button>
        </div>
      </form>
    </details>
  )
}

export default function ModelSettings({ config, onApply, onClose }) {
  const dialogRef = useRef(null)
  const [apiKey, setApiKey] = useState('')
  const [pending, setPending] = useState('')
  const [error, setError] = useState('')
  const [feedback, setFeedback] = useState('')
  const providers = config?.providers ?? []

  useEffect(() => {
    const dialog = dialogRef.current
    if (!dialog.open) dialog.showModal()
  }, [])

  async function apply(action, request, { close = false, clear, message } = {}) {
    setPending(action)
    setError('')
    setFeedback('')
    try {
      const next = await request()
      clear?.()
      onApply(next)
      setFeedback(message ?? '')
      if (close) dialogRef.current?.close()
    } catch (err) {
      setError(err.message)
    } finally {
      setPending('')
    }
  }

  function add(event) {
    event.preventDefault()
    if (!apiKey.trim()) return
    apply('add', () => addProviderKey(apiKey.trim()), {
      clear: () => setApiKey(''),
      message: 'API key connected.',
    })
  }

  return (
    <dialog
      ref={dialogRef}
      className="source-dialog model-dialog key-dialog"
      aria-labelledby="model-settings-title"
      onClose={onClose}
      onCancel={event => { if (pending) event.preventDefault() }}
    >
      <div className="source-heading">
        <div>
          <h2 id="model-settings-title">API keys</h2>
          <p>Connect an approved OpenAI, Gemini, Groq, or OpenRouter key to use its models.</p>
        </div>
        <button className="close-source" type="button" disabled={!!pending} aria-label="Close model settings" onClick={() => dialogRef.current?.close()}><X size={20} aria-hidden="true" /></button>
      </div>
      <form className="settings-form key-connect" onSubmit={add}>
        <label htmlFor="provider-key">Provider key</label>
        <div className="key-connect-actions">
          <input id="provider-key" type="password" value={apiKey} onChange={event => setApiKey(event.target.value)} required maxLength={4096} autoComplete="new-password" placeholder="Paste an API key" disabled={!!pending} />
          <button className="button button-primary" type="submit" disabled={!!pending || !apiKey.trim()}>
            <Plus size={16} aria-hidden="true" /> {pending === 'add' ? 'Connecting…' : 'Add key'}
          </button>
        </div>
      </form>
      {error && <p className="notice notice-error" role="alert">{error}</p>}
      {feedback && <p className="key-feedback" role="status">{feedback}</p>}
      {!!providers.length && (
        <section className="key-providers" aria-labelledby="connected-keys-title">
          <h3 id="connected-keys-title">Connected keys</h3>
          <ul>
            {providers.map(provider => (
              <li key={provider.id} className="key-provider">
                <span>
                  <strong>{provider.name}</strong>
                  <small>{provider.models.length} {provider.models.length === 1 ? 'chat model' : 'chat models'}</small>
                </span>
                <button className="close-source" type="button" disabled={!!pending} aria-label={`Remove ${provider.name} key`} onClick={() => apply('remove', () => removeProviderKey(provider.id), { message: `${provider.name} key removed.` })}>
                  <Trash2 size={17} aria-hidden="true" />
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}
      <p className="settings-note">Keys entered here last until the server restarts. Chat sends your question and selected excerpts to the active provider.</p>
      <CustomEndpoint config={config} apply={apply} pending={pending} />
      <div className="settings-actions key-done">
        <button className="button button-secondary" type="button" disabled={!!pending} onClick={() => dialogRef.current?.close()}>Done</button>
      </div>
    </dialog>
  )
}
