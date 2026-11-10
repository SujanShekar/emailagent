/**
 * Authenticated API Fetcher
 * Automatically attaches X-Requested-With: EmailAgent to protect against
 * Cross-Site Request Forgery and unauthorized local port probing.
 */
export async function apiFetch(input: RequestInfo | URL, init?: RequestInit): Promise<Response> {
  const headers = new Headers(init?.headers);
  headers.set("X-Requested-With", "EmailAgent");

  return fetch(input, {
    ...init,
    headers,
  });
}

