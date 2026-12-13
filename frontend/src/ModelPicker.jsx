import { useState } from 'react'
import { Settings2 } from 'lucide-react'
import { selectProviderModel } from './key-settings'

const modelValue = (provider, model) => JSON.stringify([provider, model])

export default function ModelPicker({ config, onApply, onOpenSettings }) {
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  const providers = config?.providers ?? []
  const active = config?.active_provider ? modelValue(config.active_provider, config.model) : ''

  async function choose(event) {
    const [provider, model] = JSON.parse(event.target.value)
    setPending(true)
    setError('')
    try {
      onApply(await selectProviderModel(provider, model))
    } catch (err) {
      setError(err.message)
    } finally {
      setPending(false)
    }
  }

  if (!providers.length) {
    return (
      <button className="button button-secondary model-picker-button" type="button" onClick={onOpenSettings} title={config?.model || 'Connect a provider key'}>
        <Settings2 size={16} aria-hidden="true" />
        <span>{config?.configured ? config.model || 'Answer model' : 'Add API key'}</span>
      </button>
    )
  }

  return (
    <div className="model-picker">
      <label>
        <span className="key-visually-hidden">Answer model</span>
        <select value={active} onChange={choose} disabled={pending} title={config?.model || 'Select model'}>
          <option value="" disabled>{config?.configured ? config.model || 'Server model' : 'Choose a model'}</option>
          {providers.map(provider => (
            <optgroup key={provider.id} label={provider.name}>
              {provider.models.map(model => <option key={model.id} value={modelValue(provider.id, model.id)}>{model.label}</option>)}
            </optgroup>
          ))}
        </select>
      </label>
      {error && <p className="key-picker-error" role="alert">{error}</p>}
    </div>
  )
}
