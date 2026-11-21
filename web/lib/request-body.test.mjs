import assert from "node:assert/strict";
import test from "node:test";
import { discardUnreadBody } from "./request-body.mjs";

test("early rejection drains a complete small body and releases its stream", async () => {
  let canceled = false;
  const chunks = [new Uint8Array(1000), new Uint8Array(3096)];
  const body = new ReadableStream({
    pull(controller) { if (chunks.length) controller.enqueue(chunks.shift()); else controller.close(); },
    cancel() { canceled = true; },
  }, { highWaterMark: 0 });
  const request = new Request("http://localhost/api/ratings", { method: "PUT", body, duplex: "half" });
  await discardUnreadBody(request);
  assert.equal(request.bodyUsed, true);
  assert.equal(body.locked, false);
  assert.equal(canceled, false);
  assert.equal(chunks.length, 0);
});

test("oversized rejected bodies cancel after crossing the existing 4096-byte bound", async () => {
  let canceled = false, reads = 0;
  const body = new ReadableStream({
    pull(controller) { reads++; controller.enqueue(new Uint8Array(4097)); },
    cancel() { canceled = true; },
  }, { highWaterMark: 0 });
  const request = new Request("http://localhost/api/ratings", { method: "PUT", body, duplex: "half" });
  await discardUnreadBody(request);
  assert.equal(canceled, true);
  assert.equal(reads, 1);
  assert.equal(body.locked, false);
});

test("bodyless and previously consumed requests need no cleanup", async () => {
  await discardUnreadBody(new Request("http://localhost/api/me"));
  const request = new Request("http://localhost/api/ratings", { method: "PUT", body: "{}" });
  await request.text();
  const previouslyLocked = request.body.locked;
  await discardUnreadBody(request);
  assert.equal(request.body.locked, previouslyLocked);
});
