import assert from "node:assert/strict";
import { createServer } from "node:http";
import { readFile } from "node:fs/promises";
import { after, before, test } from "node:test";
import { chromium } from "playwright";

const gatewaySource = new URL("../../services/gateway/src/", import.meta.url);
const dimensions = [
  "demand",
  "competition",
  "differentiation",
  "feasibility",
  "risk",
  "learning",
];
let browser;
let baseUrl;
let scenario;

const server = createServer((request, response) => {
  void handleRequest(request, response).catch((error) => {
    response.writeHead(500, { "Content-Type": "application/json" });
    response.end(JSON.stringify({ detail: error.message }));
  });
});

async function handleRequest(request, response) {
  const url = new URL(request.url, "http://127.0.0.1");
  if (request.method === "GET" && url.pathname === "/") {
    response.writeHead(200, { "Content-Type": "text/html; charset=utf-8" });
    response.end(await readFile(new URL("index.html", gatewaySource)));
    return;
  }
  if (request.method === "GET" && url.pathname === "/run-stream.mjs") {
    response.writeHead(200, { "Content-Type": "text/javascript; charset=utf-8" });
    response.end(await readFile(new URL("run_stream.mjs", gatewaySource)));
    return;
  }

  const chunks = [];
  for await (const chunk of request) chunks.push(chunk);
  const rawBody = Buffer.concat(chunks).toString("utf8");
  const body = rawBody ? JSON.parse(rawBody) : undefined;
  const result = await scenario({
    method: request.method,
    pathname: url.pathname,
    searchParams: url.searchParams,
    body,
    headers: request.headers,
  });

  if (result?.stream) {
    response.writeHead(result.status || 200, {
      "Cache-Control": "no-cache",
      "Content-Type": "text/event-stream",
    });
    if (result.event) response.write(`data: ${JSON.stringify(result.event)}\n\n`);
    if (!result.hold) response.end();
    return;
  }

  response.writeHead(result?.status || 200, { "Content-Type": "application/json" });
  response.end(JSON.stringify(result?.body ?? {}));
}

function json(status, body) {
  return { status, body };
}

function progressEvent() {
  return {
    step_id: 1,
    ts: "2026-12-04T00:00:00Z",
    agent: "test-agent",
    kind: "progress",
    tool: "test-tool",
    cost_usd: 0.01,
  };
}

function verdict(version = 1, outcome = "GO") {
  return {
    version,
    verdict: outcome,
    score: 76,
    confidence: 0.82,
    stability: "STABLE",
    gates: { evidence: "pass", feasibility: "pass" },
    gate_reasons: {},
    scores: dimensions.map((dimension) => ({
      dimension,
      score: 4,
      confidence: 0.8,
      reason: `${dimension} evidence supports this rating.`,
    })),
    weights: Object.fromEntries(dimensions.map((dimension) => [dimension, 1])),
    sensitivity: { reasons: [] },
    evidence: [{
      evidence_id: "evidence-1",
      quote: "Students coordinate study groups.",
      source: "Hacker News",
      url: "https://example.test/source",
      verified: true,
    }],
    what_would_make_go: [{
      dimension: "feasibility",
      new_score: 4.5,
      change: "Improve feasibility",
    }],
  };
}

const profile = {
  user_id: "user-1",
  name: null,
  degree: null,
  university: null,
  campus: null,
  skills: ["Python"],
  skill_levels: {},
  learning_priorities: [],
  career_priorities: [],
  hours_per_week: null,
  weeks_available: null,
  team_size: null,
  compute: null,
  goal: null,
  project_budget_usd: null,
  available_technology: [],
  interests: ["education"],
};

async function openPage({ authenticated = false, shortTimeout = false } = {}) {
  const context = await browser.newContext();
  await context.addInitScript((hasSession) => {
    if (hasSession) {
      localStorage.setItem("ideaToken", "test-token");
      localStorage.setItem("ideaUser", "user-1");
    }
  }, authenticated);
  if (shortTimeout) {
    await context.addInitScript(() => {
      const originalSetTimeout = window.setTimeout.bind(window);
      window.setTimeout = (callback, delay, ...args) => (
        originalSetTimeout(callback, delay === 300_000 ? 20 : delay, ...args)
      );
    });
  }
  const page = await context.newPage();
  await page.goto(baseUrl);
  return { context, page };
}

before(async () => {
  browser = await chromium.launch({ headless: true });
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  baseUrl = `http://127.0.0.1:${server.address().port}`;
});

after(async () => {
  if (browser) await browser.close();
  await new Promise((resolve) => server.close(resolve));
});

test("account, profile, empty history, and compare validation work in the browser", async (t) => {
  let savedProfile;
  scenario = async ({ method, pathname, body }) => {
    if (method === "POST" && ["/auth/register", "/auth/login"].includes(pathname)) {
      return json(200, { token: "test-token", user_id: "user-1" });
    }
    if (method === "GET" && pathname === "/profile") return json(200, profile);
    if (method === "PUT" && pathname === "/profile") {
      savedProfile = body;
      return json(200, body);
    }
    if (method === "GET" && pathname === "/ideas") return json(200, { ideas: [] });
    return json(404, { detail: `Unexpected request ${method} ${pathname}` });
  };

  const { context, page } = await openPage();
  t.after(() => context.close());

  assert.equal(await page.locator("#authScreen").isVisible(), true);
  assert.equal(await page.locator("#appWorkspace").isVisible(), false);
  assert.equal(await page.locator("#sidebar").isVisible(), false);
  await page.getByLabel("Email").fill("student@example.test");
  await page.getByLabel("Password").fill("password123");
  await page.getByRole("button", { name: "Create account" }).click();
  await page.getByText("Your workspace is ready.", { exact: true }).waitFor();
  assert.equal(await page.locator("#authScreen").isVisible(), false);
  assert.equal(await page.locator("#page-dashboard").isVisible(), true);
  await page.getByRole("link", { name: "My ideas" }).click();
  await page.getByText("No saved ideas yet.", { exact: true }).waitFor();

  await page.getByRole("link", { name: "Profile" }).click();
  await page.locator("#studentName").fill("Test Student");
  await page.locator("#degree").fill("Computer Science");
  await page.locator("#university").fill("Test University");
  await page.locator("#campus").fill("Main campus");
  await page.getByLabel("Skills").fill("Python, Playwright");
  await page.getByLabel("Skill levels (optional)").fill("Python: beginner");
  await page.getByLabel("What would you like to learn?").fill("API design, testing");
  await page.getByLabel("Career goals (optional)").fill("Open-source experience");
  await page.getByLabel("Hours available per week").fill("18");
  await page.getByLabel("Interests").fill("Education, Health");
  await page.getByLabel("Available technology").fill("Python, SQLite");
  await page.getByRole("button", { name: "Save profile" }).click();
  await page.getByText("Profile saved. New runs will use these settings.", { exact: true }).waitFor();

  assert.deepEqual(savedProfile, {
    user_id: "user-1",
    name: "Test Student",
    degree: "Computer Science",
    university: "Test University",
    campus: "Main campus",
    skills: ["Python", "Playwright"],
    skill_levels: { Python: "beginner" },
    learning_priorities: ["API design", "testing"],
    career_priorities: ["Open-source experience"],
    hours_per_week: 18,
    weeks_available: null,
    team_size: null,
    compute: null,
    goal: null,
    project_budget_usd: null,
    available_technology: ["Python", "SQLite"],
    interests: ["Education", "Health"],
  });

  await page.getByRole("link", { name: "My ideas" }).click();
  await page.getByRole("button", { name: "Compare ideas" }).click();
  await page.getByText("Save at least two ideas before comparing.", { exact: true }).waitFor();
  assert.match(await page.locator("#notice").getAttribute("class"), /error/);

  await page.getByRole("button", { name: "Sign out" }).click();
  assert.equal(await page.locator("#authScreen").isVisible(), true);
  assert.equal(await page.locator("#appWorkspace").isVisible(), false);
  await page.getByLabel("Email").fill("student@example.test");
  await page.getByLabel("Password").fill("password123");
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.getByText("Your workspace is ready.", { exact: true }).waitFor();
});

test("API failures are rendered as visible error feedback", async (t) => {
  scenario = async ({ method, pathname }) => {
    if (method === "POST" && pathname === "/auth/register") {
      return json(409, { detail: "Email is already registered." });
    }
    return json(404, { detail: `Unexpected request ${method} ${pathname}` });
  };

  const { context, page } = await openPage();
  t.after(() => context.close());

  await page.getByLabel("Email").fill("existing@example.test");
  await page.getByLabel("Password").fill("password123");
  await page.getByRole("button", { name: "Create account" }).click();
  await page.getByText("Email is already registered.", { exact: true }).waitFor();
  assert.match(await page.locator("#notice").getAttribute("class"), /error/);
});

test("an expired session returns the user to the sign-in screen", async (t) => {
  scenario = async ({ method, pathname }) => {
    if (method === "GET" && pathname === "/profile") {
      return json(401, { detail: "Invalid or expired token" });
    }
    return json(404, { detail: `Unexpected request ${method} ${pathname}` });
  };

  const { context, page } = await openPage({ authenticated: true });
  t.after(() => context.close());

  await page.getByText("Invalid or expired token", { exact: true }).waitFor();
  assert.equal(await page.locator("#authScreen").isVisible(), true);
  assert.equal(await page.locator("#appWorkspace").isVisible(), false);
  assert.equal(await page.locator("#sidebar").isVisible(), false);
});

test("home layout remains usable on a narrow screen", async (t) => {
  scenario = async ({ method, pathname }) => {
    if (method === "GET" && pathname === "/profile") return json(200, profile);
    if (method === "GET" && pathname === "/ideas") return json(200, { ideas: [] });
    return json(404, { detail: `Unexpected request ${method} ${pathname}` });
  };
  const { context, page } = await openPage({ authenticated: true });
  t.after(() => context.close());
  await page.setViewportSize({ width: 390, height: 844 });

  const widths = await page.evaluate(() => ({
    viewport: document.documentElement.clientWidth,
    content: document.documentElement.scrollWidth,
  }));
  assert.ok(widths.content <= widths.viewport, "page should not scroll horizontally");
  await page.getByRole("link", { name: "Discover ideas" }).click();
  await page.getByRole("button", { name: "Discover ideas" }).waitFor({ state: "visible" });
  await page.getByRole("link", { name: "Validate an idea" }).click();
  await page.getByRole("button", { name: "Validate idea" }).waitFor({ state: "visible" });
});

test("Discover, verdict challenge, what-if, history, and comparison work in the browser", async (t) => {
  const ideas = [
    { id: "idea-1", title: "Study planner", version: 2 },
    { id: "idea-2", title: "Campus events", version: 1 },
  ];
  const completedRun = {
    id: "discover-1",
    kind: "discover",
    status: "completed",
    result: {
      ideas: [{
        idea: {
          id: "idea-1",
          title: "Study planner",
          description: "Coordinate student study plans.",
        },
        verdict: verdict(),
      }],
    },
  };
  let acceptedChallenge;
  scenario = async ({ method, pathname, searchParams, body }) => {
    if (method === "GET" && pathname === "/profile") return json(200, profile);
    if (method === "GET" && pathname === "/ideas") return json(200, { ideas });
    if (method === "POST" && pathname === "/discover") {
      return json(202, { run_id: "discover-1", status: "running" });
    }
    if (method === "GET" && pathname === "/runs/discover-1/events") {
      return { stream: true, event: progressEvent() };
    }
    if (method === "GET" && pathname === "/runs/discover-1") return json(200, completedRun);
    if (method === "POST" && pathname === "/ideas/idea-1/whatif") {
      return json(200, verdict(2));
    }
    if (method === "POST" && pathname === "/ideas/idea-1/challenge") {
      if (body.claim === "unsupported objection") {
        return json(200, {
          status: "unsupported",
          result: { reason: "No verified evidence supports that objection." },
        });
      }
      acceptedChallenge = body;
      return json(200, { status: "accepted", verdict: verdict(3, "PIVOT") });
    }
    if (method === "GET" && pathname === "/ideas/idea-1/versions") {
      return json(200, {
        idea_id: "idea-1",
        versions: [
          { version: 1, verdict: { verdict: "GO" } },
          { version: 2, verdict: { verdict: "GO" } },
        ],
      });
    }
    if (method === "GET" && pathname === "/compare") {
      return json(200, {
        dimensions: Object.fromEntries(
          dimensions.map((dimension) => [dimension, { first: 4, second: 3 }]),
        ),
      });
    }
    return json(404, { detail: `Unexpected request ${method} ${pathname}?${searchParams}` });
  };

  const { context, page } = await openPage({ authenticated: true });
  t.after(() => context.close());

  await page.getByRole("link", { name: "Discover ideas" }).click();
  await page.getByRole("button", { name: "Discover ideas" }).click();
  await page.locator("#discoverResults").getByRole("heading", { name: "Study planner" }).waitFor();
  await page.getByText("GO", { exact: true }).waitFor();
  await page.getByText(/configured checks and score support moving forward/).waitFor();
  await page.locator("#discoverResults [role=progressbar]").waitFor();

  await page.getByRole("button", { name: "Apply suggested change" }).click();
  await page.getByText("Created version 2 for Study planner.", { exact: true }).waitFor();

  await page.getByLabel("Challenge claim").fill("A matching source contradicts the idea");
  await page.getByRole("button", { name: "Challenge a claim" }).click();
  await page.getByText("PIVOT", { exact: true }).waitFor();
  assert.deepEqual(acceptedChallenge.evidence_ids, ["evidence-1"]);

  await page.getByLabel("Challenge claim").fill("unsupported objection");
  await page.getByRole("button", { name: "Challenge a claim" }).click();
  await page.getByText("No verified evidence supports that objection.", { exact: true }).waitFor();
  assert.match(await page.locator("#notice").getAttribute("class"), /error/);

  await page.getByRole("link", { name: "My ideas" }).click();
  await page.getByRole("button", { name: "Refresh ideas" }).click();
  await page.locator("#compareFirst").selectOption("idea-1");
  await page.locator("#compareSecond").selectOption("idea-2");
  await page.getByRole("button", { name: "Compare ideas" }).click();
  await page.locator("#comparison table tr").nth(5).waitFor();
  assert.equal(await page.locator("#comparison table tr").count(), 7);

  await page.getByRole("button", { name: "Versions" }).first().click();
  await page.getByText("Study planner: v1 GO · v2 GO", { exact: true }).waitFor();
});

test("Validate answer and approval continue to a verdict", async (t) => {
  let run = {
    id: "validate-1",
    kind: "validate",
    status: "awaiting_answer",
    question: "How many total build hours do you estimate?",
  };
  let answerBody;
  let approvalBody;
  scenario = async ({ method, pathname, body }) => {
    if (method === "GET" && pathname === "/profile") return json(200, profile);
    if (method === "GET" && pathname === "/ideas") return json(200, { ideas: [] });
    if (method === "POST" && pathname === "/validate") {
      return json(202, { run_id: "validate-1", status: "awaiting_answer" });
    }
    if (method === "GET" && pathname === "/runs/validate-1") return json(200, run);
    if (method === "POST" && pathname === "/runs/validate-1/answer") {
      answerBody = body;
      run = {
        id: "validate-1",
        kind: "validate",
        status: "awaiting_approval",
        estimated_cost_usd: 0.08,
        requested_budget_usd: 1,
        token_ceiling: 20000,
        page_ceiling: 50,
      };
      return json(200, { run_id: "validate-1", status: "awaiting_approval" });
    }
    if (method === "POST" && pathname === "/runs/validate-1/approve") {
      approvalBody = body;
      run = {
        id: "validate-1",
        kind: "validate",
        status: "completed",
        result: { ...verdict(), idea_id: "idea-1" },
      };
      return json(200, { run_id: "validate-1", status: "running" });
    }
    if (method === "GET" && pathname === "/runs/validate-1/events") {
      return { stream: true, event: progressEvent() };
    }
    if (method === "GET" && pathname === "/ideas/idea-1") {
      return json(200, {
        id: "idea-1",
        title: "Study planning tool",
        description: "A tool that helps student teams coordinate study plans.",
      });
    }
    return json(404, { detail: `Unexpected request ${method} ${pathname}` });
  };

  const { context, page } = await openPage({ authenticated: true });
  t.after(() => context.close());

  await page.getByRole("link", { name: "Validate an idea" }).click();
  await page.locator("#ideaTitle").fill("Study planning tool");
  await page.locator("#ideaDescription").fill("A tool that helps student teams coordinate study plans.");
  await page.getByRole("button", { name: "Validate idea" }).click();
  await page.getByText("How many total build hours do you estimate?", { exact: true }).waitFor();
  await page.getByLabel("Estimated total build hours").fill("120");
  await page.getByRole("button", { name: "Submit answer" }).click();
  await page.getByText(/Token ceiling: 20000\. Page ceiling: 50\./).waitFor();
  await page.getByLabel("Approved budget in USD").fill("0.5");
  await page.getByRole("button", { name: "Approve" }).click();
  await page.locator("#validateResult .badge").waitFor();
  await page.getByText("demand evidence supports this rating.", { exact: true }).waitFor();

  assert.deepEqual(answerBody, { answer: "120 hours" });
  assert.deepEqual(approvalBody, { decision: "approve", approved_budget_usd: 0.5 });
  assert.equal(await page.locator("#validateResult .badge").textContent(), "GO");
});

test("empty Discover results and stalled progress have visible feedback", async (t) => {
  scenario = async ({ method, pathname }) => {
    if (method === "GET" && pathname === "/profile") return json(200, profile);
    if (method === "GET" && pathname === "/ideas") return json(200, { ideas: [] });
    if (method === "POST" && pathname === "/discover") {
      return json(202, { run_id: "empty-run", status: "running" });
    }
    if (method === "GET" && pathname === "/runs/empty-run/events") {
      return { stream: true, event: progressEvent() };
    }
    if (method === "GET" && pathname === "/runs/empty-run") {
      return json(200, {
        id: "empty-run",
        kind: "discover",
        status: "completed",
        result: { ideas: [] },
      });
    }
    return json(404, { detail: `Unexpected request ${method} ${pathname}` });
  };

  const { context, page } = await openPage({ authenticated: true });
  t.after(() => context.close());
  await page.getByRole("link", { name: "Discover ideas" }).click();
  await page.getByRole("button", { name: "Discover ideas" }).click();
  await page.getByText("No ideas found. Try a different niche or update your interests.", { exact: true }).waitFor();

  scenario = async ({ method, pathname }) => {
    if (method === "GET" && pathname === "/profile") return json(200, profile);
    if (method === "GET" && pathname === "/ideas") return json(200, { ideas: [] });
    if (method === "POST" && pathname === "/discover") {
      return json(202, { run_id: "slow-run", status: "running" });
    }
    if (method === "GET" && pathname === "/runs/slow-run/events") return { stream: true, hold: true };
    return json(404, { detail: `Unexpected request ${method} ${pathname}` });
  };

  await context.addInitScript(() => {
    const originalSetTimeout = window.setTimeout.bind(window);
    window.setTimeout = (callback, delay, ...args) => (
      originalSetTimeout(callback, delay === 300_000 ? 20 : delay, ...args)
    );
  });
  await page.reload();
  await page.getByRole("link", { name: "Discover ideas" }).click();
  await page.getByRole("button", { name: "Discover ideas" }).click();
  await page.locator("#discoverResults").getByText(/Run progress timed out/).waitFor();
  await page.getByText(/Run progress timed out/).last().waitFor();
  assert.match(await page.locator("#discoverResults .status.error").textContent(), /Run progress timed out/);
});
