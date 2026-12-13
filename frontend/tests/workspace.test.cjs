const assert = require('node:assert/strict')
const { test } = require('node:test')
const { chromium } = require('playwright')

const origin = process.env.APP_URL || 'http://127.0.0.1:5173'
const document = { id: 'known', name: 'operations.txt', status: 'ready', error: null, relative_path: 'operations.txt' }
const source = {
  document_id: 'known',
  document_name: 'operations.txt',
  location: 'Lines 2–3',
  excerpt: 'The on-call engineer must acknowledge the alert within 15 minutes.',
  chunk_id: 'known::1',
  score: 0.91,
  citation: 1,
}
const unconfigured = { configured: false, has_key: false, providers: [], active_provider: null, source: 'none' }
const configured = {
  configured: true, has_key: true, source: 'runtime', model: 'test-model', config_version: 'version-1', active_provider: 'groq',
  providers: [{ id: 'groq', name: 'Groq', models: [{ id: 'test-model', label: 'Test model' }, { id: 'alternate-model', label: 'Alternate model' }] }],
}

async function withPage(run, options) {
  const browser = await chromium.launch()
  try {
    const page = await browser.newPage(options)
    page.setDefaultTimeout(7000)
    await run(page)
  } finally {
    await browser.close()
  }
}

function fixture(page, options = {}) {
  const chats = options.chats ?? [{ id: 'chat-1', title: 'Incident response', workspace_id: null }]
  const workspaces = options.workspaces ?? []
  const documents = options.documents ?? [document]
  const messages = options.messages ?? []
  let config = options.config ?? configured
  let queryCalls = 0
  return page.route('**/api/**', async route => {
    const url = new URL(route.request().url())
    const method = route.request().method()
    let body
    if (url.pathname === '/api/organization') {
      body = { chats, workspaces }
    } else if (url.pathname === '/api/workspaces') {
      const workspace = { id: 'workspace-1', ...route.request().postDataJSON() }
      workspaces.push(workspace)
      body = workspace
    } else if (url.pathname === '/api/chats') {
      const chat = { id: 'new-chat', title: 'New chat', workspace_id: route.request().postDataJSON()?.workspace_id ?? null }
      chats.push(chat)
      body = chat
    } else if (url.pathname.startsWith('/api/chats/')) {
      const chat = chats.find(item => item.id === url.pathname.split('/').at(-1))
      body = { ...chat, messages: chat.id === 'chat-1' ? messages : [] }
    } else if (url.pathname === '/api/config') {
      body = config
    } else if (url.pathname === '/api/keys') {
      assert.deepEqual(route.request().postDataJSON(), { api_key: 'gsk_local_test' })
      config = configured
      body = config
    } else if (url.pathname === '/api/model') {
      const selected = route.request().postDataJSON()
      assert.deepEqual(selected, { provider: 'groq', model: 'alternate-model' })
      config = { ...config, model: selected.model }
      body = config
    } else if (url.pathname.includes('/passages')) {
      body = { sources: [source], next_offset: null }
    } else if (url.pathname === '/api/documents') {
      if (method === 'POST') {
        options.onUpload?.(url, route.request().postData())
        body = { ...document, id: String(documents.length + 1), name: 'incoming.txt', relative_path: 'Specs/incoming.txt' }
        documents.push(body)
      } else {
        body = documents
      }
    } else if (url.pathname === '/api/search') {
      options.onQuery?.(url.pathname, route.request().postDataJSON())
      body = { sources: [source] }
    } else if (['/api/chat', '/api/extract'].includes(url.pathname)) {
      options.onQuery?.(url.pathname, route.request().postDataJSON())
      queryCalls += 1
      if (options.conflictOnFirstQuery && queryCalls === 1) {
        config = { ...config, config_version: 'version-2' }
        await route.fulfill({ status: 409, json: { detail: 'The model selection changed.' } })
        return
      }
      body = { answer: 'Acknowledge the alert within 15 minutes [1].', sources: [source] }
    }
    await route.fulfill(body === undefined ? { status: 404, json: {} } : { json: body })
  })
}

test('homepage uses a single intro, links directly to chat, and fits mobile', () => withPage(async page => {
  await fixture(page)
  await page.goto(origin + '/home')
  assert.equal(await page.locator('a[href*="#"]').count(), 0)
  assert.equal(await page.getByRole('textbox', { name: 'Ask or search your documents' }).count(), 0)
  assert.equal(await page.evaluate(() => globalThis.document.documentElement.scrollWidth), 390)
  await page.getByRole('link', { name: /Start chatting/i }).click()
  await page.waitForURL(/\/chat(?:\?|$)/)
  await page.getByRole('textbox', { name: 'Ask or search your documents' }).waitFor()
  await page.goBack()
  await page.getByRole('link', { name: /Start chatting/i }).waitFor()
}, { viewport: { width: 390, height: 844 } }))

test('questions and extraction use the active chat and show working citations', () => withPage(async page => {
  const requests = []
  await fixture(page, { onQuery: (path, body) => requests.push([path, body]) })
  await page.goto(origin + '/chat?chat=chat-1')
  const question = page.getByRole('textbox', { name: 'Ask or search your documents' })
  await page.getByRole('combobox', { name: 'Search in' }).selectOption('known')
  await question.fill('What is the acknowledgement deadline?')
  await page.getByRole('button', { name: 'Ask', exact: true }).click()
  await page.getByRole('button', { name: /Citation 1/ }).click()
  await page.locator('.citation-reader').getByText(source.excerpt).waitFor()
  await page.keyboard.press('Escape')
  await page.locator('.citation-reader').waitFor({ state: 'detached' })
  await page.getByRole('button', { name: 'Extract technical details' }).click()
  await page.getByRole('button', { name: /Citation 1/ }).last().waitFor()
  assert.deepEqual(requests, [
    ['/api/chat', { question: 'What is the acknowledgement deadline?', document_ids: ['known'], chat_id: 'chat-1', config_version: 'version-1' }],
    ['/api/extract', { document_ids: ['known'], chat_id: 'chat-1', config_version: 'version-1' }],
  ])
}))

test('starts a standalone chat and the draft is addressed to that chat', () => withPage(async page => {
  const requests = []
  await fixture(page, { onQuery: (path, body) => requests.push([path, body]) })
  await page.goto(origin + '/chat')
  const newChatButton = page.getByRole('button', { name: 'New chat', exact: true })
  await newChatButton.waitFor()
  await newChatButton.click()
  await page.waitForURL(/chat=new-chat/)
  await page.getByRole('textbox', { name: 'Ask or search your documents' }).fill('triage')
  await page.locator('form').getByRole('button', { name: 'Search', exact: true }).click()
  await page.getByRole('heading', { name: 'Search results' }).waitFor()
  assert.equal(requests[0][1].chat_id, 'new-chat')
}))

test('a first question from the empty chat is scoped and saved, and a config conflict keeps the draft', () => withPage(async page => {
  const requests = []
  await fixture(page, { onQuery: (path, body) => requests.push([path, body]), conflictOnFirstQuery: true })
  await page.goto(origin + '/chat')
  const prompt = page.getByRole('textbox', { name: 'Ask or search your documents' })
  await prompt.fill('What belongs in this new chat?')
  const configRefresh = page.waitForResponse(response => response.url().endsWith('/api/config'))
  await page.getByRole('button', { name: 'Ask', exact: true }).click()
  await page.getByRole('alert').getByText(/model selection changed/i).waitFor()
  await configRefresh
  assert.equal(await prompt.inputValue(), 'What belongs in this new chat?')
  await page.getByRole('button', { name: 'Ask', exact: true }).click()
  await page.waitForURL(/chat=new-chat/)
  assert.equal(requests[0][1].chat_id, 'new-chat')
  assert.equal(requests[0][1].config_version, 'version-1')
  assert.equal(requests[1][1].chat_id, 'new-chat')
  assert.equal(requests[1][1].config_version, 'version-2')
}, { viewport: { width: 1280, height: 900 } }))

test('pastes a key once and keeps it out of browser storage', () => withPage(async page => {
  await fixture(page, { config: unconfigured })
  await page.goto(origin + '/chat?chat=chat-1')
  await page.getByRole('button', { name: 'API keys', exact: true }).click()
  const dialog = page.getByRole('dialog')
  await dialog.getByLabel('Provider key', { exact: true }).fill('gsk_local_test')
  await dialog.getByRole('button', { name: 'Add key' }).click()
  await dialog.getByText('Groq', { exact: true }).first().waitFor()
  await dialog.getByRole('button', { name: 'Done', exact: true }).click()
  const model = page.getByRole('combobox', { name: 'Answer model' })
  await Promise.all([
    page.waitForResponse(response => response.request().method() === 'PUT' && response.url().endsWith('/api/model')),
    model.selectOption({ label: 'Alternate model' }),
  ])
  assert.equal(await page.evaluate(() => [...Object.values(localStorage), ...Object.values(sessionStorage)].join(' ').includes('gsk_local_test')), false)
}))

test('opens a workspace and creates a chat under it', () => withPage(async page => {
  await fixture(page)
  await page.goto(origin + '/chat')
  await page.getByRole('button', { name: 'New workspace', exact: true }).click()
  const dialog = page.getByRole('dialog')
  await dialog.getByLabel('Workspace name').fill('Operations')
  await dialog.getByRole('button', { name: 'Create workspace' }).click()
  await page.waitForURL(/workspace=workspace-1/)
  await page.getByRole('button', { name: 'New chat in Operations', exact: true }).click()
  await page.waitForURL(/chat=new-chat/)
  await page.getByRole('textbox', { name: 'Ask or search your documents' }).waitFor()
}))

test('folder upload sends relative paths with the active chat scope', () => withPage(async page => {
  const fs = require('node:fs/promises')
  const path = require('node:path')
  const os = require('node:os')
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'sm-folders-'))
  try {
    const folder = path.join(root, 'Specs')
    await fs.mkdir(folder)
    await fs.writeFile(path.join(folder, 'incoming.txt'), 'Draft specification.')
    await fs.writeFile(path.join(folder, 'ignore.bin'), 'Unsupported file.')
    const uploads = []
    await fixture(page, { onUpload: (url, body) => uploads.push([url, body]) })
    await page.goto(origin + '/chat?chat=chat-1')
    await Promise.all([
      page.waitForResponse(response => response.request().method() === 'POST'
        && new URL(response.url()).pathname === '/api/documents'),
      page.locator('input[webkitdirectory]').setInputFiles(folder),
    ])
    assert.equal(uploads.length, 1)
    const [url, payload] = uploads[0]
    assert.equal(url.searchParams.get('chat_id'), 'chat-1')
    assert.match(payload, /Specs\/incoming\.txt/)
  } finally {
    await fs.rm(root, { recursive: true, force: true })
  }
}))

test('first upload gives a blank chat a stable URL before indexing finishes', () => withPage(async page => {
  await fixture(page)
  const fs = require('node:fs/promises')
  const path = require('node:path')
  const os = require('node:os')
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'sm-first-upload-'))
  try {
    const file = path.join(root, 'handoff.txt')
    await fs.writeFile(file, 'Use this chat to review the handoff.')
    await page.goto(origin + '/chat')
    await Promise.all([
      page.waitForURL(/chat=new-chat/),
      page.waitForResponse(response => response.request().method() === 'POST'
        && new URL(response.url()).pathname === '/api/documents'),
      page.locator('input[aria-label="Files to upload"]').setInputFiles(file),
    ])
    assert.match(page.url(), /chat=new-chat/)
  } finally {
    await fs.rm(root, { recursive: true, force: true })
  }
}))

test('sidebar search looks across prior documents independently from the active chat', () => withPage(async page => {
  const requests = []
  await fixture(page, { onQuery: (path, body) => requests.push([path, body]) })
  await page.goto(origin + '/chat?chat=chat-1')
  await page.getByRole('complementary', { name: 'Chat sidebar' }).getByRole('button', { name: 'Search', exact: true }).click()
  const dialog = page.getByRole('dialog', { name: 'Search documents' })
  await dialog.getByRole('searchbox', { name: 'Search all documents' }).fill('on-call')
  await dialog.getByRole('button', { name: 'Search', exact: true }).click()
  await dialog.getByRole('heading', { name: 'Search results' }).waitFor()
  assert.deepEqual(requests, [['/api/search', { question: 'on-call' }]])
  assert.match(page.url(), /chat=chat-1/)
}))
