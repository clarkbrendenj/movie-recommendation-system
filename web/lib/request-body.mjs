/** Finish a small unread mutation body before returning an early error.
 * Canceling even a small unread body leaves Wrangler's HTTP proxy waiting for
 * its upstream input stream. Drain within the same limit as JSON parsing, then
 * cancel oversized input so rejected requests cannot force unbounded work.
 * @param {Request} request
 */
export async function discardUnreadBody(request) {
  if (!request.body || request.bodyUsed) return;
  const reader = request.body.getReader();
  try {
    let length = 0;
    while (true) {
      const { done, value } = await reader.read();
      if (done) return;
      length += value.byteLength;
      if (length > 4096) { await reader.cancel(); return; }
    }
  } finally {
    reader.releaseLock();
  }
}
