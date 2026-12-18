export async function readJsonResponse(response, path) {
  const contentType = response.headers.get('content-type') ?? '';
  const isJson = /(?:^|\/)json(?:\s*;|$)/i.test(contentType.split(';', 1)[0].trim())
    || /\+json(?:\s*;|$)/i.test(contentType);

  if (!isJson) {
    const detail = `Expected JSON from ${path}, but the server returned ${contentType || 'an unknown content type'}. Check that the frontend proxy is forwarding this route to the backend.`;
    throw new Error(detail);
  }

  let payload;
  try {
    payload = await response.json();
  } catch {
    throw new Error(`The server returned invalid JSON for ${path}.`);
  }

  if (!response.ok) {
    throw new Error(payload?.detail ?? `${response.status} ${response.statusText}`);
  }
  return payload;
}
