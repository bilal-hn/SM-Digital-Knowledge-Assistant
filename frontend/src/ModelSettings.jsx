import { useEffect, useRef, useState } from 'react'
import { X } from 'lucide-react'
import { resetConfig, saveConfig } from './api'

export default function ModelSettings({ config, onApply, onClose }) {
  const dialogRef = useRef(null)
  const [endpointDraft, setEndpointDraft] = useState(null)
  const [modelDraft, setModelDraft] = useState(null)
  const [apiKey, setApiKey] = useState('')
  const [pending, setPending] = useState('')
  const [error, setError] = useState('')
  const baseUrl = endpointDraft ?? config?.base_url ?? ''
  const model = modelDraft ?? config?.model ?? ''
  const hasSavedKey = config?.has_key && baseUrl.trim().replace(/\/+$/, '') === config.base_url

  useEffect(() => {
    const dialog = dialogRef.current
    if (!dialog.open) dialog.showModal()
  }, [])

  async function apply(action, request) {
    setPending(action)
    setError('')
    try {
      const next = await request()
      setApiKey('')
      onApply(next)
      dialogRef.current?.close()
    } catch (err) {
      setError(err.message)
    } finally {
      setPending('')
    }
  }

  function submit(event) {
    event.preventDefault()
    const payload = { base_url: baseUrl.trim(), model: model.trim() }
    if (apiKey.trim()) payload.api_key = apiKey.trim()
    apply('save', () => saveConfig(payload))
  }

  return (
    <dialog
      ref={dialogRef}
      className="source-dialog model-dialog"
      aria-labelledby="model-settings-title"
      onClose={onClose}
      onCancel={event => { if (pending) event.preventDefault() }}
    >
      <div className="source-heading">
        <div>
          <h2 id="model-settings-title">Model settings</h2>
          <p>Use an approved OpenAI-compatible endpoint. It receives your question and the passages selected for your answer.</p>
        </div>
        <button className="close-source" type="button" disabled={!!pending} aria-label="Close model settings" onClick={() => dialogRef.current?.close()}><X size={20} aria-hidden="true" /></button>
      </div>
      <form className="settings-form" onSubmit={submit}>
        <label>
          API base URL
          <input type="url" value={baseUrl} onChange={event => setEndpointDraft(event.target.value)} required autoComplete="url" placeholder="https://your-provider.example/v1" disabled={!!pending} />
        </label>
        <label>
          Model ID
          <input type="text" value={model} onChange={event => setModelDraft(event.target.value)} required autoComplete="off" placeholder="Provider model identifier" disabled={!!pending} />
        </label>
        <label>
          API key
          <input type="password" value={apiKey} onChange={event => setApiKey(event.target.value)} required={!hasSavedKey} autoComplete="new-password" placeholder={hasSavedKey ? 'Leave blank to keep current key' : 'Enter your provider’s API key'} disabled={!!pending} />
        </label>
        <p className="settings-note">Settings entered here apply until the server restarts.</p>
        {error && <p className="notice notice-error" role="alert">{error}</p>}
        <div className="settings-actions">
          {config?.source === 'runtime' && (
            <button className="button button-secondary" type="button" disabled={!!pending} onClick={() => apply('reset', resetConfig)}>
              {pending === 'reset' ? 'Resetting…' : 'Reset to server defaults'}
            </button>
          )}
          <button className="button button-primary" type="submit" disabled={!!pending}>
            {pending === 'save' ? 'Saving…' : 'Save settings'}
          </button>
        </div>
      </form>
    </dialog>
  )
}
