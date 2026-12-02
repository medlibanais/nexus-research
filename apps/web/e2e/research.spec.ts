import { expect, test, type Page } from "@playwright/test";

const PASSWORD = "E2e-Password-42";

async function register(page: Page): Promise<string> {
  const email = `e2e-${Date.now()}-${Math.random().toString(36).slice(2, 7)}@example.com`;
  await page.goto("/register");
  await page.getByLabel("Display name").fill("E2E");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page).toHaveURL(/\/research$/);
  return email;
}

async function startRun(page: Page, objective: string, depth: "Quick" | "Standard" | "Deep" = "Quick") {
  await page.goto("/research/new");
  await expect(page.getByText("Demo mode", { exact: true })).toBeVisible();
  await page.getByLabel("Research objective").fill(objective);
  await page.getByText(depth, { exact: true }).click();
  await page.getByRole("button", { name: "Start research" }).click();
  await expect(page).toHaveURL(/\/research\/[0-9a-f-]{36}$/);
}

test("unauthenticated users are sent to sign in", async ({ page }) => {
  await page.goto("/research");
  await expect(page).toHaveURL(/\/login\?next=%2Fresearch/);
  await expect(page.getByRole("heading", { name: "Sign in to Nexus Research" })).toBeVisible();
});

test("open redirects are ignored after login", async ({ page }) => {
  const email = await register(page);
  await page.getByRole("button", { name: "Log out" }).click();
  await page.goto("/login?next=//evil.example.com");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(/127\.0\.0\.1:\d+\/research$/);
});

test("full demo research run: live progress, report, citations, claims, evaluation, exports, history", async ({ page }) => {
  await register(page);
  await expect(page.getByText("No research yet.")).toBeVisible();
  await startRun(page, "Compare vector databases for retrieval-augmented generation", "Standard");

  // Demo output is always labelled.
  await expect(page.getByTestId("demo-banner")).toBeVisible();

  // Live progress: tasks appear and run before the run finishes.
  await expect(page.getByTestId("task-card").first()).toBeVisible();
  await expect(page.getByTestId("activity-feed")).toContainText("Plan generated");
  await expect(page.locator('[data-testid="task-card"][data-status="running"]').first()).toBeVisible();

  // Completion.
  await expect(page.getByText(/^Completed/).first()).toBeVisible({ timeout: 60_000 });
  await expect(page.getByTestId("connection")).toHaveCount(0);

  // Report with citations that link to retrieved sources.
  await page.getByRole("tab", { name: /Report/ }).click();
  const report = page.getByTestId("report-body");
  await expect(report.getByRole("heading", { level: 2 }).first()).toBeVisible();
  await expect(report).toContainText("References");
  const citation = report.getByRole("button", { name: /^S\d+$/ }).first();
  const handle = (await citation.textContent())?.trim() ?? "";
  await citation.click();
  await expect(page.getByRole("tab", { name: /Sources/ })).toHaveAttribute("aria-selected", "true");
  await expect(page.locator(`#source-${handle}`)).toBeVisible();
  await expect(page.locator(`#source-${handle}`)).toContainText("Synthetic fixture");

  // Claims with verification status and evidence.
  await page.getByRole("tab", { name: /Claims/ }).click();
  const claim = page.getByTestId("claim").first();
  await expect(claim).toBeVisible();
  await claim.getByRole("button", { name: /Show evidence/ }).click();
  await expect(claim).toContainText("quote verified in source");

  // Evaluation with rubric dimensions.
  await page.getByRole("tab", { name: /Evaluation/ }).click();
  await expect(page.getByText("Factual grounding").first()).toBeVisible();

  // Exports are real downloads containing the demo label and no secrets.
  const [download] = await Promise.all([page.waitForEvent("download"), page.getByRole("link", { name: "Export Markdown" }).click()]);
  expect(download.suggestedFilename()).toMatch(/^nexus-.*\.md$/);
  const md = await (await download.createReadStream()).toArray();
  const text = Buffer.concat(md).toString("utf8");
  expect(text).toContain("Demonstration output");
  expect(text).not.toMatch(/csrf|password|api_key/i);

  // History shows the run with a demo badge; duplicate pre-fills the form.
  await page.getByRole("link", { name: "History" }).click();
  const row = page.getByTestId("run-row").first();
  await expect(row).toContainText("Compare vector databases");
  await expect(row.getByText("Demo")).toBeVisible();
  await row.getByRole("link", { name: "Duplicate" }).click();
  await expect(page.getByLabel("Research objective")).toHaveValue("Compare vector databases for retrieval-augmented generation");
});

test("a page reload keeps the session usable and a running job can be cancelled", async ({ page }) => {
  await register(page);
  await startRun(page, "Investigate the trade-offs of electric vehicle battery chemistries", "Deep");
  await expect(page.getByTestId("task-card").first()).toBeVisible();
  await page.reload(); // CSRF token must be recovered from /auth/me, the run keeps going server-side
  await expect(page.getByTestId("demo-banner")).toBeVisible();
  page.once("dialog", (d) => void d.accept());
  await page.getByRole("button", { name: "Cancel" }).click();
  await expect(page.getByText("This run was cancelled.")).toBeVisible({ timeout: 30_000 });
});

test("settings: keys are masked, never echoed, and private endpoints are refused", async ({ page }) => {
  await register(page);
  await page.getByRole("link", { name: "Settings" }).click();
  await expect(page.getByTestId("provider-card")).toHaveCount(2); // demo model + fixture search

  // A custom endpoint on a private network is rejected.
  await page.getByLabel("Type").selectOption("openai_compatible");
  await page.getByLabel(/Base URL/).fill("http://localhost:11434/v1");
  await page.getByRole("button", { name: "Add", exact: true }).click();
  await expect(page.getByRole("alert").first()).toBeVisible();

  // Add an OpenAI provider and store a key; only a masked hint is ever shown.
  await page.getByLabel("Type").selectOption("openai");
  await page.getByLabel("Name").fill("My OpenAI");
  await page.getByLabel("Default model", { exact: true }).fill("gpt-test");
  await page.getByRole("button", { name: "Add", exact: true }).click();
  const card = page.getByTestId("provider-card").filter({ hasText: "My OpenAI" });
  await expect(card).toContainText("No key");
  const secret = "sk-e2e-SUPERSECRET-0123456789wxyz";
  const keyInput = card.getByLabel("API key for My OpenAI");
  await expect(keyInput).toHaveAttribute("type", "password");
  await keyInput.fill(secret);
  await card.getByRole("button", { name: "Save key" }).click();
  await expect(card).toContainText("Key ••••wxyz");
  await expect(keyInput).toHaveValue("");
  expect(await page.content()).not.toContain("SUPERSECRET");
  const storage = await page.evaluate(() => JSON.stringify({ ...localStorage }) + JSON.stringify({ ...sessionStorage }));
  expect(storage).not.toContain("SUPERSECRET");
});

test("production pages run under a nonce-based CSP without violations", async ({ page, request }) => {
  test.skip(!process.env.CI, "the CSP is applied to production builds, which E2E uses in CI mode");
  const violations: string[] = [];
  page.on("console", (msg) => {
    if (/Content.Security.Policy|Refused to (execute|load)/i.test(msg.text())) violations.push(msg.text());
  });
  page.on("pageerror", (err) => violations.push(err.message));

  const first = (await request.get("/login")).headers()["content-security-policy"] ?? "";
  const second = (await request.get("/login")).headers()["content-security-policy"] ?? "";
  const scriptSrc = first.split("; ").find((d) => d.startsWith("script-src")) ?? "";
  expect(scriptSrc).toMatch(/'nonce-[A-Za-z0-9+/=]+'/);
  expect(scriptSrc).not.toContain("unsafe-inline");
  expect(first).not.toEqual(second); // a fresh nonce per request

  await register(page); // hydration, client navigation and API calls all work
  await startRun(page, "How do vector databases index embeddings?");
  await expect(page.getByText("Demo", { exact: false }).first()).toBeVisible();
  await page.goto("/settings");
  await page.goto("/benchmarks");
  expect(violations).toEqual([]);
});
