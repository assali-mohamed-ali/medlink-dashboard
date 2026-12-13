import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { ApiError, apiFetch, setUnauthorizedHandler } from './apiClient'

const fetchMock = vi.fn()

const CONTRACT_HEADER = 'X-MedLink-Write-Context-Contract'

// A successful answer from a compatible API (the API sets this on every /api response).
function apiAnswer(body: BodyInit | null = null, init: ResponseInit = {}) {
  const headers = new Headers(init.headers)
  if (!headers.has(CONTRACT_HEADER)) headers.set(CONTRACT_HEADER, '1')
  return new Response(body, { ...init, headers })
}

beforeEach(() => {
  vi.stubGlobal('fetch', fetchMock)
  document.cookie = 'XSRF-TOKEN=abc123'
  document.cookie = 'MEDLINK-WRITE-CONTEXT=ctx-default'
})

afterEach(() => {
  fetchMock.mockReset()
  setUnauthorizedHandler(null)
  vi.unstubAllGlobals()
  clearSessionCookies()
})

test('sends cookies and no CSRF header on a GET', async () => {
  fetchMock.mockResolvedValue(apiAnswer(null, { status: 204 }))
  await apiFetch('/auth/csrf')
  const [url, init] = fetchMock.mock.calls[0]
  expect(url).toBe('/api/auth/csrf')
  expect(init.credentials).toBe('same-origin')
  expect(init.headers['X-XSRF-TOKEN']).toBeUndefined()
})

test('copies the XSRF cookie into the header on a POST', async () => {
  fetchMock.mockResolvedValue(apiAnswer(null, { status: 204 }))
  await apiFetch('/auth/logout', { method: 'POST' })
  expect(fetchMock.mock.calls[0][1].headers['X-XSRF-TOKEN']).toBe('abc123')
})

test('sends the captured write context on a POST', async () => {
  document.cookie = 'MEDLINK-WRITE-CONTEXT=ctx-42'
  fetchMock.mockResolvedValue(apiAnswer(null, { status: 204 }))
  await apiFetch('/auth/logout', { method: 'POST' })
  expect(fetchMock.mock.calls[0][1].headers['X-MedLink-Write-Context']).toBe('ctx-42')
})

test('bootstraps a missing write-context cookie before capturing it', async () => {
  clearSessionCookies()
  fetchMock.mockImplementation(answerLikeTheApi)
  await apiFetch('/auth/login', { method: 'POST', body: {} })
  expect(fetchMock.mock.calls.map(([url]) => url)).toEqual(['/api/auth/csrf', '/api/auth/login'])
  expect(fetchMock.mock.calls[1][1].headers['X-MedLink-Write-Context']).toBe('ctx-fresh')
})

test('refuses a successful answer from an incompatible API', async () => {
  fetchMock.mockResolvedValue(
    new Response(JSON.stringify({ user: { id: 1 } }), { status: 200 }),
  )
  await expect(apiFetch('/auth/me')).rejects.toMatchObject({
    status: 0,
    code: 'API_INCOMPATIBLE',
  })
})

test('refuses a response that advertises another contract version', async () => {
  fetchMock.mockResolvedValue(
    apiAnswer(JSON.stringify({ user: { id: 1 } }), {
      status: 200,
      headers: { [CONTRACT_HEADER]: '2' },
    }),
  )
  await expect(apiFetch('/auth/me')).rejects.toMatchObject({ code: 'API_INCOMPATIBLE' })
})

test('sends a JSON body with the right content type', async () => {
  fetchMock.mockResolvedValue(apiAnswer(null, { status: 204 }))
  await apiFetch('/auth/verify-email', {
    method: 'POST',
    body: { token: 'x' },
  })
  const init = fetchMock.mock.calls[0][1]
  expect(init.headers['Content-Type']).toBe('application/json')
  expect(init.body).toBe(JSON.stringify({ token: 'x' }))
})

test('returns undefined on a 204', async () => {
  fetchMock.mockResolvedValue(apiAnswer(null, { status: 204 }))
  await expect(apiFetch('/auth/csrf')).resolves.toBeUndefined()
})

test('returns the parsed JSON on a 200', async () => {
  fetchMock.mockResolvedValue(
    apiAnswer(JSON.stringify({ user: { id: 1 } }), { status: 200 }),
  )
  await expect(apiFetch('/auth/me')).resolves.toEqual({ user: { id: 1 } })
})

test('turns the error body into an ApiError', async () => {
  fetchMock.mockResolvedValue(
    new Response(
      JSON.stringify({ code: 'FORBIDDEN', message: 'Accès refusé.' }),
      { status: 403 },
    ),
  )
  await expect(apiFetch('/admin/users')).rejects.toMatchObject({
    status: 403,
    code: 'FORBIDDEN',
    message: 'Accès refusé.',
  })
})

test('handles a non-JSON error body with a plain message (e.g. the proxy answering while the API is down)', async () => {
  fetchMock.mockResolvedValue(new Response('boom', { status: 500 }))
  await expect(apiFetch('/x')).rejects.toMatchObject({
    status: 500,
    message: 'Un problème est survenu de notre côté. Réessayez dans un instant.',
  })
})

test('calls the unauthorized handler on a 401', async () => {
  const handler = vi.fn()
  setUnauthorizedHandler(handler)
  fetchMock.mockResolvedValue(
    new Response(JSON.stringify({ code: 'UNAUTHENTICATED' }), { status: 401 }),
  )
  await expect(apiFetch('/auth/me')).rejects.toBeInstanceOf(ApiError)
  expect(handler).toHaveBeenCalledTimes(1)
})

test('does not call the unauthorized handler on a 403', async () => {
  const handler = vi.fn()
  setUnauthorizedHandler(handler)
  fetchMock.mockResolvedValue(
    new Response(JSON.stringify({ code: 'FORBIDDEN' }), { status: 403 }),
  )
  await expect(apiFetch('/admin/users')).rejects.toBeInstanceOf(ApiError)
  expect(handler).not.toHaveBeenCalled()
})

test('calls the unauthorized handler on a 401 SESSION_EXPIRED', async () => {
  const handler = vi.fn()
  setUnauthorizedHandler(handler)
  fetchMock.mockResolvedValue(
    new Response(JSON.stringify({ code: 'SESSION_EXPIRED' }), { status: 401 }),
  )
  await expect(apiFetch('/auth/me')).rejects.toBeInstanceOf(ApiError)
  expect(handler).toHaveBeenCalledTimes(1)
})

test('does not call the unauthorized handler on a 401 INVALID_CREDENTIALS', async () => {
  const handler = vi.fn()
  setUnauthorizedHandler(handler)
  fetchMock.mockResolvedValue(
    new Response(JSON.stringify({ code: 'INVALID_CREDENTIALS' }), { status: 401 }),
  )
  await expect(apiFetch('/auth/login', { method: 'POST' })).rejects.toBeInstanceOf(
    ApiError,
  )
  expect(handler).not.toHaveBeenCalled()
})

test('keeps the per-field details of an error', async () => {
  fetchMock.mockResolvedValue(
    new Response(
      JSON.stringify({
        code: 'VALIDATION_FAILED',
        message: 'Données invalides.',
        details: { email: 'invalide' },
      }),
      { status: 400 },
    ),
  )
  await expect(apiFetch('/auth/register', { method: 'POST' })).rejects.toMatchObject({
    code: 'VALIDATION_FAILED',
    details: { email: 'invalide' },
  })
})

test('turns a network failure into a NETWORK_ERROR ApiError', async () => {
  fetchMock.mockRejectedValue(new TypeError('Failed to fetch'))
  await expect(apiFetch('/auth/me')).rejects.toMatchObject({
    status: 0,
    code: 'NETWORK_ERROR',
    message: 'Connexion impossible. Vérifiez votre accès à Internet puis réessayez.',
  })
})

test('gives up when the API does not answer in time', async () => {
  fetchMock.mockRejectedValue(new DOMException('timed out', 'TimeoutError'))
  await expect(apiFetch('/auth/me')).rejects.toMatchObject({ status: 0, code: 'TIMEOUT' })
  expect(fetchMock.mock.calls[0][1].signal).toBeInstanceOf(AbortSignal)
})

function clearSessionCookies() {
  document.cookie = 'XSRF-TOKEN=; expires=Thu, 01 Jan 1970 00:00:00 GMT'
  document.cookie = 'MEDLINK-WRITE-CONTEXT=; expires=Thu, 01 Jan 1970 00:00:00 GMT'
}

// The API sets the XSRF-TOKEN and session-generation cookies when /auth/csrf is called; the mock does the same
function answerLikeTheApi(url: string) {
  if (url === '/api/auth/csrf') {
    document.cookie = 'XSRF-TOKEN=fresh-token'
    document.cookie = 'MEDLINK-WRITE-CONTEXT=ctx-fresh'
  }
  return Promise.resolve(apiAnswer(null, { status: 204 }))
}

test('fetches the CSRF cookie before the first write when there is none', async () => {
  clearSessionCookies()
  fetchMock.mockImplementation(answerLikeTheApi)
  await apiFetch('/auth/login', { method: 'POST', body: {} })
  expect(fetchMock.mock.calls.map(([url]) => url)).toEqual(['/api/auth/csrf', '/api/auth/login'])
  expect(fetchMock.mock.calls[1][1].headers['X-XSRF-TOKEN']).toBe('fresh-token')
})

test('fetches the CSRF cookie only once for parallel writes', async () => {
  clearSessionCookies()
  fetchMock.mockImplementation(answerLikeTheApi)
  await Promise.all([
    apiFetch('/auth/login', { method: 'POST' }),
    apiFetch('/auth/logout', { method: 'POST' }),
  ])
  const csrfCalls = fetchMock.mock.calls.filter(([url]) => url === '/api/auth/csrf')
  expect(csrfCalls).toHaveLength(1)
})

test('does not fetch the CSRF cookie for a GET', async () => {
  clearSessionCookies()
  fetchMock.mockImplementation(answerLikeTheApi)
  await apiFetch('/auth/me')
  expect(fetchMock.mock.calls.map(([url]) => url)).toEqual(['/api/auth/me'])
})

test('stops a write when the CSRF bootstrap fails', async () => {
  document.cookie = 'XSRF-TOKEN=; Max-Age=0'
  fetchMock.mockResolvedValueOnce(new Response('Service unavailable', { status: 503 }))

  await expect(apiFetch('/auth/logout', { method: 'POST' })).rejects.toMatchObject({ status: 503 })
  expect(fetchMock).toHaveBeenCalledTimes(1)
})

test('stops a write when the bootstrap does not set the CSRF cookie', async () => {
  document.cookie = 'XSRF-TOKEN=; Max-Age=0'
  fetchMock.mockResolvedValueOnce(apiAnswer(null, { status: 204 }))

  await expect(apiFetch('/auth/logout', { method: 'POST' })).rejects.toMatchObject({
    code: 'CSRF_BOOTSTRAP_FAILED',
  })
  expect(fetchMock).toHaveBeenCalledTimes(1)
})

test('replays a write at most once after an explicit CSRF rejection', async () => {
  const rejection = () => Response.json({ code: 'CSRF_RETRY_SAME_CONTEXT' }, { status: 403 })
  fetchMock
    .mockResolvedValueOnce(rejection())
    .mockImplementationOnce(async () => {
      document.cookie = 'XSRF-TOKEN=renewed'
      return apiAnswer(null, { status: 204 })
    })
    .mockResolvedValueOnce(rejection())

  await expect(apiFetch('/auth/logout', { method: 'POST' })).rejects.toMatchObject({
    status: 403, code: 'CSRF_RETRY_SAME_CONTEXT',
  })
  expect(fetchMock.mock.calls.map(([url]) => url)).toEqual([
    '/api/auth/logout', '/api/auth/csrf', '/api/auth/logout',
  ])
  expect(fetchMock.mock.calls[2][1].headers['X-XSRF-TOKEN']).toBe('renewed')
  expect(fetchMock.mock.calls[2][1].headers['X-MedLink-Write-Context']).toBe(
    fetchMock.mock.calls[0][1].headers['X-MedLink-Write-Context'],
  )
})

test('never replays a write after a generic forbidden response', async () => {
  fetchMock.mockResolvedValueOnce(Response.json({ code: 'FORBIDDEN' }, { status: 403 }))

  await expect(apiFetch('/auth/logout', { method: 'POST' })).rejects.toMatchObject({
    status: 403, code: 'FORBIDDEN',
  })
  expect(fetchMock).toHaveBeenCalledTimes(1)
})

test('reports HTML returned with a success status as an invalid API response', async () => {
  fetchMock.mockResolvedValueOnce(apiAnswer('<html></html>', { status: 200 }))

  await expect(apiFetch('/auth/me')).rejects.toMatchObject({ code: 'INVALID_RESPONSE' })
})
