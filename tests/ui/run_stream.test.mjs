import assert from "node:assert/strict";
import test from "node:test";
import { readRunEvents } from "../../services/gateway/src/run_stream.mjs";

test("reads and parses run progress records", async () => {
  const originalFetch = globalThis.fetch;
  const records = [];
  globalThis.fetch = async () => new Response(
    'data: {"step_id":1}\n\n',
    { headers: { "content-type": "text/event-stream" } },
  );
  try {
    await readRunEvents("/events", { Authorization: "Bearer token" }, (record) => records.push(record));
    assert.deepEqual(records, [{ step_id: 1 }]);
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("reports stream request failures", async () => {
  const originalFetch = globalThis.fetch;
  globalThis.fetch = async () => new Response("unavailable", { status: 503 });
  try {
    await assert.rejects(
      readRunEvents("/events", {}, () => {}),
      /Could not read run events \(503\)/,
    );
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("aborts a stalled progress request and reports timeout", async () => {
  const originalFetch = globalThis.fetch;
  let requestSignal;
  globalThis.fetch = (_url, options) => {
    requestSignal = options.signal;
    return new Promise((_, reject) => {
      options.signal.addEventListener("abort", () => reject(new DOMException("Aborted", "AbortError")));
    });
  };
  try {
    await assert.rejects(
      readRunEvents("/events", {}, () => {}, 25),
      /Run progress timed out/,
    );
    assert.equal(requestSignal.aborted, true);
  } finally {
    globalThis.fetch = originalFetch;
  }
});
