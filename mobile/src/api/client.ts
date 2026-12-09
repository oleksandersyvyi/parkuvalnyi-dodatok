import { readSecure, writeSecure } from '@/auth/storage';
import type { TokenPair } from '@/api/types';

const API_URL = (process.env.EXPO_PUBLIC_API_URL ?? 'http://localhost:8030').replace(/\/+$/, '');
const REFRESH_TOKEN_KEY = 'brama.refresh_token';
const REQUEST_TIMEOUT_MS = 12000;

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;

  constructor(status: number, code: string) {
    super(code);
    this.status = status;
    this.code = code;
  }
}

type RequestOptions = {
  method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE';
  body?: unknown;
  headers?: Record<string, string>;
  auth?: boolean;
};

type SessionListener = (signedIn: boolean) => void;

let accessToken: string | null = null;
let refreshToken: string | null = null;
let refreshInFlight: Promise<boolean> | null = null;
const listeners = new Set<SessionListener>();

export function onSessionChange(listener: SessionListener): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

export async function restoreSession(): Promise<boolean> {
  refreshToken = await readSecure(REFRESH_TOKEN_KEY);
  return refreshToken !== null;
}

export async function setSession(tokens: TokenPair | null): Promise<void> {
  accessToken = tokens?.access_token ?? null;
  refreshToken = tokens?.refresh_token ?? null;
  await writeSecure(REFRESH_TOKEN_KEY, refreshToken);
}

async function expireSession(): Promise<void> {
  await setSession(null);
  listeners.forEach((listener) => listener(false));
}

async function send(path: string, options: RequestOptions, withAuth: boolean): Promise<Response> {
  const headers: Record<string, string> = { Accept: 'application/json', ...options.headers };
  if (options.body !== undefined) {
    headers['Content-Type'] = 'application/json';
  }
  if (withAuth && accessToken) {
    headers.Authorization = `Bearer ${accessToken}`;
  }
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS);
  try {
    return await fetch(`${API_URL}${path}`, {
      method: options.method ?? 'GET',
      headers,
      body: options.body === undefined ? undefined : JSON.stringify(options.body),
      signal: controller.signal,
    });
  } catch {
    throw new ApiError(0, 'network_error');
  } finally {
    clearTimeout(timer);
  }
}

async function readErrorCode(response: Response): Promise<string> {
  try {
    const data: unknown = await response.json();
    if (data && typeof data === 'object' && 'detail' in data) {
      const detail = (data as { detail: unknown }).detail;
      if (typeof detail === 'string') {
        return detail;
      }
      if (Array.isArray(detail)) {
        return 'validation_error';
      }
    }
  } catch {
    return `http_${response.status}`;
  }
  return `http_${response.status}`;
}

function refreshSession(): Promise<boolean> {
  if (!refreshToken) {
    return Promise.resolve(false);
  }
  if (!refreshInFlight) {
    const token = refreshToken;
    refreshInFlight = (async () => {
      try {
        const response = await send('/api/v1/auth/refresh', { method: 'POST', body: { refresh_token: token } }, false);
        if (response.status === 401) {
          await expireSession();
          return false;
        }
        if (!response.ok) {
          throw new ApiError(response.status, await readErrorCode(response));
        }
        await setSession((await response.json()) as TokenPair);
        return true;
      } finally {
        refreshInFlight = null;
      }
    })();
  }
  return refreshInFlight;
}

export async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const withAuth = options.auth ?? true;
  if (withAuth && !accessToken && refreshToken) {
    await refreshSession();
  }
  const sentWith = accessToken;
  let response = await send(path, options, withAuth);
  if (response.status === 401 && withAuth && refreshToken) {
    if (accessToken !== sentWith || (await refreshSession())) {
      response = await send(path, options, withAuth);
    }
  }
  if (response.status === 401 && withAuth) {
    await expireSession();
  }
  if (!response.ok) {
    throw new ApiError(response.status, await readErrorCode(response));
  }
  if (response.status === 204) {
    return undefined as T;
  }
  return (await response.json()) as T;
}
