export class ApiError extends Error {
  status: number
  code: string
  details: unknown

  constructor(status: number, code: string, message: string, details?: unknown) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.details = details
  }
}

const WRITE_METHODS = new Set(['POST', 'PUT', 'PATCH', 'DELETE'])

// Only these 401 codes mean "the session is over". Other 401s are business
// answers (wrong password, wrong MFA code, wrong current password).
const SESSION_ENDED_CODES = new Set(['UNAUTHENTICATED', 'SESSION_EXPIRED'])

// A request the API does not answer within this time fails with TIMEOUT instead of hanging.
const TIMEOUT_MS = 15_000

const CSRF_COOKIE = 'XSRF-TOKEN'
const WRITE_CONTEXT_COOKIE = 'MEDLINK-WRITE-CONTEXT'
const WRITE_CONTEXT_HEADER = 'X-MedLink-Write-Context'
const WRITE_CONTEXT_CONTRACT_HEADER = 'X-MedLink-Write-Context-Contract'
const WRITE_CONTEXT_CONTRACT_VERSION = '1'

let unauthorizedHandler: ((error: ApiError) => void) | null = null

// AuthProvider registers itself here, so an ended session logs the user out everywhere.
export function setUnauthorizedHandler(
  handler: ((error: ApiError) => void) | null,
) {
  unauthorizedHandler = handler
}

function readCookie(name: string): string | null {
  const match = document.cookie
    .split('; ')
    .find((entry) => entry.startsWith(`${name}=`))
  const value = match ? decodeURIComponent(match.slice(name.length + 1)) : ''
  return value || null
}

// One request for the CSRF cookie, shared by every write that starts while it runs.
let csrfRequest: Promise<void> | null = null

async function csrfToken(rejectedToken?: string, force = false): Promise<string> {
  const currentToken = readCookie(CSRF_COOKIE)
  if (!force && currentToken && currentToken !== rejectedToken) return currentToken

  if (!csrfRequest) {
    csrfRequest = send('/auth/csrf', { method: 'GET', cache: 'no-store' })
      .then(async (response) => {
        if (!response.ok) throw await failure(response)
        if (response.status !== 204 || !readCookie(CSRF_COOKIE)) {
          throw new ApiError(response.status, 'CSRF_BOOTSTRAP_FAILED', 'La session ne peut pas être sécurisée. Réessayez.')
        }
      })
      .finally(() => {
        csrfRequest = null
      })
  }
  await csrfRequest
  const token = readCookie(CSRF_COOKIE)
  if (!token) {
    throw new ApiError(0, 'CSRF_BOOTSTRAP_FAILED', 'La session ne peut pas être sécurisée. Réessayez.')
  }
  return token
}

async function send(path: string, init: RequestInit): Promise<Response> {
  try {
    const response = await fetch(`/api${path}`, {
      ...init,
      credentials: 'same-origin',
      signal: AbortSignal.timeout(TIMEOUT_MS),
    })
    const contract = response.headers.get(WRITE_CONTEXT_CONTRACT_HEADER)
    if (contract !== WRITE_CONTEXT_CONTRACT_VERSION && (response.ok || contract !== null)) {
      throw new ApiError(
        0,
        'API_INCOMPATIBLE',
        'Cette version de l’application n’est pas compatible avec le serveur. Rechargez la page ou contactez le support.',
      )
    }
    return response
  } catch (error) {
    if (error instanceof ApiError) throw error
    if (error instanceof DOMException && error.name === 'TimeoutError') {
      throw new ApiError(0, 'TIMEOUT', 'Le serveur met trop de temps à répondre. Veuillez réessayer.')
    }
    // fetch() only throws when no answer arrived at all (offline, API down, DNS)
    throw new ApiError(0, 'NETWORK_ERROR', 'Connexion impossible. Vérifiez votre accès à Internet puis réessayez.')
  }
}

async function toApiError(response: Response): Promise<ApiError> {
  let code = 'UNKNOWN'
  let message = 'Un problème est survenu de notre côté. Réessayez dans un instant.'
  let details: unknown
  try {
    const data = await response.json()
    if (typeof data.code === 'string') code = data.code
    if (typeof data.message === 'string') message = data.message
    details = data.details
  } catch {
    // the error body is not JSON: keep the generic message
  }
  return new ApiError(response.status, code, message, details)
}

// The error of a failed answer; an ended session logs the user out everywhere.
async function failure(response: Response): Promise<ApiError> {
  const error = await toApiError(response)
  if (response.status === 401 && SESSION_ENDED_CODES.has(error.code)) {
    unauthorizedHandler?.(error)
  }
  return error
}

type RequestOptions = {
  method?: string
  body?: unknown
}

/**
 * The only way the app calls the API (`/api` + path): sends the cookies, the CSRF header on writes
 * (fetching the cookie first when there is none), and turns every failure into an ApiError.
 */
export async function apiFetch<T = void>(
  path: string,
  { method = 'GET', body }: RequestOptions = {},
): Promise<T> {
  const headers: Record<string, string> = { Accept: 'application/json' }
  const multipart = body instanceof FormData

  if (body !== undefined && !multipart) {
    headers['Content-Type'] = 'application/json'
  }
  const write = WRITE_METHODS.has(method)
  if (write && !readCookie(WRITE_CONTEXT_COOKIE)) {
    // The bootstrap publishes both the CSRF and the session-generation cookie; a write that
    // starts before it would otherwise be bound to the literal "anonymous" generation.
    await csrfToken(undefined, true)
  }
  // Capture before the first await. Server validation also covers a cookie change during fetch.
  if (write) headers[WRITE_CONTEXT_HEADER] = readCookie(WRITE_CONTEXT_COOKIE) ?? 'anonymous'
  const token = write ? await csrfToken() : undefined
  if (token) headers['X-XSRF-TOKEN'] = token
  const requestBody = body === undefined ? undefined : multipart ? body : JSON.stringify(body)
  let response = await send(path, { method, headers, body: requestBody })

  if (!response.ok) {
    const error = await failure(response)
    if (!token || error.status !== 403 || error.code !== 'CSRF_RETRY_SAME_CONTEXT') throw error
    // The API rejected this write before its controller and verified its original context.
    // Keep that context on the replay even if another tab replaced the session cookie.
    const renewedToken = await csrfToken(token)
    response = await send(path, {
      method, headers: { ...headers, 'X-XSRF-TOKEN': renewedToken }, body: requestBody,
    })
    if (!response.ok) throw await failure(response)
  }

  if (response.status === 204) return undefined as T
  try {
    return (await response.json()) as T
  } catch (error) {
    if (error instanceof DOMException && ['AbortError', 'TimeoutError'].includes(error.name)) {
      throw new ApiError(0, 'TIMEOUT', 'Le serveur met trop de temps à répondre. Veuillez réessayer.')
    }
    throw new ApiError(response.status, 'INVALID_RESPONSE', 'Le serveur a renvoyé une réponse inattendue.')
  }
}

/** The file name the API suggests in Content-Disposition (`attachment; filename="x.csv"`), if any. */
function filenameOf(disposition: string | null): string | null {
  const encoded = disposition?.match(/filename\*=UTF-8''([^;]+)/i)
  if (encoded?.[1]) {
    try {
      return decodeURIComponent(encoded[1])
    } catch {
      // A malformed RFC 5987 value: fall back to the plain filename below.
    }
  }
  const match = disposition?.match(/filename="?([^";]+)"?/i)
  return match?.[1] ?? null
}

/**
 * A GET whose answer is a text file (the CSV export): same cookies, timeout and errors as apiFetch.
 * Returns the text and the file name the API suggests. Errors still come back as JSON, so both are accepted.
 */
export async function apiFetchText(path: string): Promise<{ text: string; filename: string | null }> {
  const response = await send(path, { method: 'GET', headers: { Accept: 'text/csv, application/json' } })

  if (!response.ok) throw await failure(response)

  return { text: await response.text(), filename: filenameOf(response.headers.get('Content-Disposition')) }
}

/**
 * A GET whose answer is a binary file (a patient document): same cookies, timeout and errors as apiFetch.
 * The API answers a refused download with JSON, so the error is still an ApiError.
 */
export async function apiFetchBlob(
  path: string,
): Promise<{ blob: Blob; filename: string | null; contentType: string | null }> {
  const response = await send(path, {
    method: 'GET',
    headers: { Accept: 'application/pdf, image/png, image/jpeg, application/json' },
  })

  if (!response.ok) throw await failure(response)

  return {
    blob: await response.blob(),
    filename: filenameOf(response.headers.get('Content-Disposition')),
    contentType: response.headers.get('Content-Type'),
  }
}
