const assert = require('node:assert/strict')
const { test } = require('node:test')
const { chromium } = require('playwright')

const origin = process.env.APP_URL || 'http://127.0.0.1:5173'
const source = {
  document_id: 'known',
  document_name: 'Research notes.txt',
  location: 'Paragraph 2',
  excerpt: 'Follow-up interviews took place after six weeks.',
  chunk_id: 'known-2',
  score: 0.91,
  citation: 1,
}

async function withPage(run) {
  const browser = await chromium.launch()
  try {
    await run(await browser.newPage())
  } finally {
    await browser.close()
  }
}

test('searches stored files, asks a scoped question and opens its cited passage', () => withPage(async (page) => {
  await page.route('**/api/config', route => route.fulfill({ json: { configured: true } }))
  await page.route('**/api/documents', route => route.fulfill({
    json: [{ id: 'known', name: 'Research notes.txt', status: 'ready', error: null }],
  }))
  await page.route('**/api/search', route => {
    assert.deepEqual(route.request().postDataJSON(), { question: 'interviews' })
    return route.fulfill({ json: { sources: [source] } })
  })
  await page.route('**/api/chat', route => {
    assert.deepEqual(route.request().postDataJSON(), {
      question: 'When did the interviews take place?',
      document_ids: ['known'],
    })
    return route.fulfill({
      json: { answer: 'The interviews took place after six weeks [1].', sources: [source] },
    })
  })

  await page.goto(origin + '/chat')
  const question = page.getByRole('textbox', { name: 'Ask or search your documents' })
  await question.fill('interviews', { timeout: 4000 })
  await page.getByRole('button', { name: 'Search', exact: true }).click()
  await page.getByRole('heading', { name: 'Search results' }).waitFor()
  await page.getByRole('article').getByRole('button', { name: /Research notes.txt/ }).click()
  const excerpt = page.getByRole('dialog')
  await excerpt.getByText(source.excerpt).waitFor()
  await excerpt.getByRole('button', { name: 'Close source' }).click()

  await page.getByRole('combobox', { name: 'Search in' }).selectOption('known')
  await question.fill('When did the interviews take place?')
  await page.getByRole('button', { name: 'Ask', exact: true }).click()
  await page.getByText('The interviews took place after six weeks', { exact: false }).waitFor()
  await page.getByRole('button', { name: /Citation 1/ }).click()
  await excerpt.getByText(source.location).waitFor()
  await page.keyboard.press('Escape')
  await excerpt.waitFor({ state: 'hidden' })
}))

test('uploads a file and polls until it is available in the document scope', () => withPage(async (page) => {
  let uploaded = false
  const document = { id: 'new', name: 'Draft.txt', status: 'processing', error: null }
  await page.route('**/api/config', route => route.fulfill({ json: { configured: true } }))
  await page.route('**/api/documents', async route => {
    if (route.request().method() === 'GET') {
      const stored = uploaded ? [{ ...document, status: 'ready' }] : []
      await route.fulfill({ json: stored })
      return
    }
    assert.match(route.request().headers()['content-type'], /^multipart\/form-data; boundary=/)
    assert.match(route.request().postData(), /name="file"; filename="Draft.txt"/)
    uploaded = true
    await route.fulfill({ status: 202, json: document })
  })

  await page.goto(origin + '/chat')
  await page.getByRole('button', { name: 'Upload document' }).waitFor({ timeout: 4000 })
  await page.locator('input[type=file]').setInputFiles({
    name: 'Draft.txt',
    mimeType: 'text/plain',
    buffer: Buffer.from('Text to index.'),
  })
  await page.getByText('Indexing', { exact: true }).waitFor()
  await page.getByText('Ready', { exact: true }).waitFor({ timeout: 5000 })
  await page.getByRole('combobox', { name: 'Search in' }).selectOption('new')
}))

test('shows server setup guidance when chat is unconfigured', () => withPage(async (page) => {
  await page.route('**/api/config', route => route.fulfill({ json: { configured: false } }))
  await page.route('**/api/documents', route => route.fulfill({ json: [] }))
  await page.goto(origin + '/chat')
  await page.getByRole('button', { name: 'Model settings' }).waitFor({ timeout: 4000 })
  const question = page.getByRole('textbox', { name: 'Ask or search your documents' })
  await question.fill('Names')
  assert.equal(await page.getByRole('button', { name: 'Ask', exact: true }).isDisabled(), true)
  assert.equal(await page.getByRole('button', { name: 'Search', exact: true }).isEnabled(), true)
}))

test('renders each of two adjacent citations as a separate source control', () => withPage(async (page) => {
  const secondSource = {
    ...source,
    chunk_id: 'known-3',
    location: 'Paragraph 3',
    citation: 2,
  }
  await page.route('**/api/config', route => route.fulfill({ json: { configured: true } }))
  await page.route('**/api/documents', route => route.fulfill({
    json: [{ id: 'known', name: 'Research notes.txt', status: 'ready', error: null }],
  }))
  await page.route('**/api/chat', route => route.fulfill({
    json: { answer: 'The notes make the timing clear [2][1].', sources: [source, secondSource] },
  }))
  await page.goto(origin + '/chat')
  await page.getByRole('textbox', { name: 'Ask or search your documents' }).fill('When?')
  await page.getByRole('button', { name: 'Ask', exact: true }).click()
  await page.getByRole('button', { name: /Citation 2/ }).click({ timeout: 4000 })
  const excerpt = page.getByRole('dialog')
  await excerpt.getByText('Paragraph 3').waitFor()
  await page.keyboard.press('Escape')
  await page.getByRole('button', { name: /Citation 1/ }).click()
  await excerpt.getByText('Paragraph 2').waitFor()
}))

test('retries catalog and config after startup failures while keeping the draft question', () => withPage(async (page) => {
  let available = false
  await page.route('**/api/config', route => available
    ? route.fulfill({ json: { configured: true } })
    : route.fulfill({ status: 503, json: { detail: 'The answer service is starting.' } }))
  await page.route('**/api/documents', route => available
    ? route.fulfill({ json: [{ id: 'known', name: 'Research notes.txt', status: 'ready', error: null }] })
    : route.fulfill({ status: 503, json: { detail: 'The catalog is starting.' } }))
  await page.goto(origin + '/chat')
  const question = page.getByRole('textbox', { name: 'Ask or search your documents' })
  await question.fill('What were the results?')
  await page.getByText('The answer service is starting.').waitFor()
  await page.getByText('The catalog is starting.').waitFor()

  available = true
  await page.getByRole('button', { name: 'Check answer setup' }).click({ timeout: 4000 })
  await page.getByRole('button', { name: 'Retry documents' }).click()
  await page.getByRole('button', { name: 'Ask', exact: true }).waitFor()
  await page.getByRole('button', { name: 'View Research notes.txt' }).waitFor()
  assert.equal(await page.getByRole('button', { name: 'Ask', exact: true }).isEnabled(), true)
  assert.equal(await question.inputValue(), 'What were the results?')
}))

test('introduces the assistant on home and opens a separate workspace', () => withPage(async (page) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.route('**/api/config', route => route.fulfill({ json: { configured: false } }))
  await page.route('**/api/documents', route => route.fulfill({ json: [] }))
  await page.goto(origin + '/home')
  assert.equal(await page.getByRole('textbox', { name: 'Ask or search your documents' }).count(), 0)
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 390)
  await page.getByRole('link', { name: /Start chatting/i }).first().click()
  await page.waitForURL('**/chat')
  await page.getByRole('textbox', { name: 'Ask or search your documents' }).waitFor()
  await page.goBack()
  await page.getByRole('link', { name: /Start chatting/i }).first().waitFor()
}))

test('sets a model in chat, previews a previous document and extracts cited technical details', () => withPage(async (page) => {
  const config = { configured: false, base_url: '', model: '', has_key: false, source: 'none' }
  await page.route('**/api/config', async route => {
    if (route.request().method() === 'PUT') {
      const submitted = route.request().postDataJSON()
      assert.deepEqual(submitted, {
        base_url: 'https://provider.example/v1',
        model: 'sample-model',
        api_key: 'example-local-test-key',
      })
      Object.assign(config, { ...submitted, configured: true, has_key: true, source: 'runtime' })
      delete config.api_key
    }
    await route.fulfill({ json: config })
  })
  await page.route('**/api/documents', route => route.fulfill({
    json: [{ id: 'known', name: 'Research notes.txt', status: 'ready', error: null }],
  }))
  await page.route('**/api/documents/known/passages*', route => route.fulfill({
    json: { sources: [source], next_offset: null },
  }))
  await page.route('**/api/extract', route => {
    assert.deepEqual(route.request().postDataJSON(), { document_ids: ['known'] })
    return route.fulfill({ json: { answer: 'Run the follow-up after six weeks [1].', sources: [source] } })
  })
  await page.goto(origin + '/chat')
  await page.getByRole('button', { name: 'Model settings', exact: true }).click()
  let dialog = page.getByRole('dialog')
  await dialog.getByLabel('API base URL').fill('https://provider.example/v1')
  await dialog.getByLabel('Model ID').fill('sample-model')
  await dialog.getByLabel('API key').fill('example-local-test-key')
  await dialog.getByRole('button', { name: 'Save settings' }).click()
  await dialog.waitFor({ state: 'hidden' })
  assert.equal(await page.evaluate(() => Object.values(localStorage).join(' ').includes('example-local-test-key')), false)

  await page.getByRole('button', { name: 'View Research notes.txt' }).click()
  dialog = page.getByRole('dialog')
  await dialog.getByText(source.excerpt).waitFor()
  await page.keyboard.press('Escape')
  await page.getByRole('combobox', { name: 'Search in' }).selectOption('known')
  await page.getByRole('button', { name: 'Extract technical details' }).click()
  await page.getByRole('button', { name: /Citation 1/ }).click()
  await page.getByRole('dialog').getByText(source.excerpt).waitFor()
}))
