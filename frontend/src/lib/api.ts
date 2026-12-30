export const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000'

export const TOKEN_STORAGE_KEY = 'synaphex_token'

let unauthorizedHandler: (() => void) | null = null

export function registerUnauthorizedHandler(handler: () => void): () => void {
  unauthorizedHandler = handler
  return () => {
    if (unauthorizedHandler === handler) {
      unauthorizedHandler = null
    }
  }
}

export class ApiError extends Error {
  status?: number

  constructor(message: string, status?: number) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

export async function apiRequest<T>(
  endpoint: string,
  options: RequestInit = {},
): Promise<T> {
  const normalizedEndpoint = endpoint.startsWith('/')
    ? endpoint
    : `/${endpoint}`
  const url = `${API_BASE_URL}${normalizedEndpoint}`

  const headers = new Headers(options.headers)
  if (!headers.has('Content-Type') && !(options.body instanceof FormData)) {
    headers.set('Content-Type', 'application/json')
  }

  const token = localStorage.getItem(TOKEN_STORAGE_KEY)
  if (token && !headers.has('Authorization')) {
    headers.set('Authorization', `Bearer ${token}`)
  }

  let response: Response
  try {
    response = await fetch(url, {
      ...options,
      headers,
    })
  } catch {
    throw new ApiError(
      'Unable to reach Synaphex backend API. Ensure the FastAPI server is running to authenticate.',
    )
  }

  const contentType = response.headers.get('content-type') || ''
  const isJson = contentType.includes('application/json')

  let payload: unknown = null
  if (response.status !== 204 && isJson) {
    try {
      payload = await response.json()
    } catch {
      payload = null
    }
  }

  if (!response.ok) {
    if (
      response.status === 401 &&
      !normalizedEndpoint.startsWith('/api/v1/auth/login') &&
      !normalizedEndpoint.startsWith('/api/v1/auth/register')
    ) {
      unauthorizedHandler?.()
    }

    const errorDetail =
      payload && typeof payload === 'object'
        ? (payload as { detail?: unknown; message?: unknown; error?: unknown })
            .detail ??
          (payload as { message?: unknown }).message ??
          (payload as { error?: unknown }).error
        : null

    const message =
      typeof errorDetail === 'string' && errorDetail.trim().length > 0
        ? errorDetail
        : `Request failed with status ${response.status}.`

    throw new ApiError(message, response.status)
  }

  return payload as T
}
