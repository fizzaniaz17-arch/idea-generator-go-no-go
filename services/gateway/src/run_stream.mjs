export async function readRunEvents(url, headers, onRecord, timeoutMs = 300_000) {
  const controller = new AbortController();
  let timeoutId;
  const timeout = new Promise((_, reject) => {
    timeoutId = setTimeout(() => {
      controller.abort();
      reject(new Error("Run progress timed out. Check the run status and try again."));
    }, timeoutMs);
  });
  const stream = async () => {
    const response = await fetch(url, { headers, signal: controller.signal });
    if (!response.ok) throw new Error(`Could not read run events (${response.status})`);
    if (!response.body) throw new Error("Run progress stream was empty.");
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const events = buffer.split("\n\n");
      buffer = events.pop() || "";
      for (const event of events) {
        const line = event.split("\n").find((entry) => entry.startsWith("data: "));
        if (line) onRecord(JSON.parse(line.slice(6)));
      }
    }
    if (buffer.trim()) {
      const line = buffer.split("\n").find((entry) => entry.startsWith("data: "));
      if (line) onRecord(JSON.parse(line.slice(6)));
    }
  };
  try {
    await Promise.race([stream(), timeout]);
  } finally {
    clearTimeout(timeoutId);
  }
}
