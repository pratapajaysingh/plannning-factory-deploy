import AxeBuilder from "@axe-core/playwright";
import { type APIRequestContext, expect, type Page } from "@playwright/test";

export const SAMPLE = "We need an app like Uber for dog groomers. Launch soon. Not too expensive.";

/** WCAG 2.1 A and AA rules, checked on the page as it is right now, or on one part of it. */
export async function audit(page: Page, part = "html"): Promise<void> {
  await page.evaluate(() =>
    Promise.all(
      document
        .getAnimations()
        .filter((a) => a.effect?.getTiming().iterations !== Infinity)
        .map((a) => a.finished.catch(() => null)),
    ),
  );
  const { violations } = await new AxeBuilder({ page })
    .include(part)
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
    // docs/frontend.md fixes the station labels ("Station 4, Griller, working"). The visible name is inside, with a comma.
    .disableRules(["label-content-name-mismatch"])
    .analyze();
  const found = violations.flatMap((v) =>
    v.nodes.map((n) => `${v.id}: ${n.target.join(" ")} ${n.any[0]?.message ?? ""}`),
  );
  expect.soft(found).toEqual([]);
}

/** Saves a picture when SHOTS names a folder. Used for design reviews, never for passing or failing. */
export async function shot(page: Page, name: string, fullPage = false): Promise<void> {
  if (!process.env.SHOTS) return;
  await page.waitForTimeout(500);
  await page.screenshot({ path: `${process.env.SHOTS}/${name}.png`, fullPage });
}

export async function start(page: Page, options: { research?: "On" | "Off"; stress?: string[] } = {}): Promise<void> {
  await page.goto("/");
  await page.getByRole("button", { name: "Use the example request" }).click();
  await expect(page.getByLabel("What did the client say?")).toHaveValue(SAMPLE);
  if (options.research || options.stress) await page.getByRole("button", { name: "More options" }).click();
  if (options.research) await page.getByText(options.research, { exact: true }).click();
  for (const label of options.stress ?? []) await page.getByLabel(label).check();
  if (options.research || options.stress) await page.getByRole("button", { name: "Done" }).click();
  await shot(page, "home");
  await audit(page);
  await page.getByRole("button", { name: "Start the factory" }).click();
  await page.waitForURL(/\/projects\//);
}

export const dialog = (page: Page, title: string | RegExp) =>
  page.getByRole("dialog").filter({ has: page.getByRole("heading", { name: title }) });

/** The dialog opens by itself. If the page was still loading, the notice has the same button. */
export async function openDecision(page: Page, title: string | RegExp): Promise<void> {
  const notice = page.getByRole("button", { name: /^(Answer the question|Open the decision|Open client questions)$/ });
  // Several stations may work before the next decision, so a busy computer gets extra time.
  await expect(dialog(page, title).or(notice).first()).toBeVisible({ timeout: 60_000 });
  if (!(await dialog(page, title).isVisible())) await notice.click();
  await expect(dialog(page, title)).toBeVisible();
}

/** Answers the first questions by hand and leaves the rest to the suggestions. Returns the questions in order. */
export async function grill(page: Page): Promise<string[]> {
  const asked: string[] = [];
  await openDecision(page, "Question 1");
  await shot(page, "grill");
  await audit(page);
  for (let n = 1; n < 25; n++) {
    const current = dialog(page, `Question ${n}`);
    const next = page.getByRole("dialog").getByRole("heading", { name: /Approve the competitors|Review the draft/ });
    await expect(current.or(next).first()).toBeVisible();
    if (!(await current.isVisible())) break;
    asked.push(await current.getByRole("heading", { level: 3 }).first().innerText());
    if (n === 2) await current.getByRole("button", { name: "Ask the client", exact: true }).click();
    else if (n === 4) await current.getByRole("button", { name: "Use suggestions for the rest" }).click();
    else if (n < 4) await current.getByRole("button", { name: /^Suggested/ }).click();
    await expect(current).toBeHidden();
  }
  return asked;
}

/** Everything the map shows, as plain data. */
export const mapState = (page: Page) =>
  page.evaluate(() => ({
    stations: [...document.querySelectorAll("[aria-label^='Station ']")].map((e) => e.getAttribute("aria-label")),
    gates: [...document.querySelectorAll("[data-gate]")].map((e) => e.getAttribute("aria-label")),
    stars: document.querySelector("[aria-label$='stars earned']")?.getAttribute("aria-label"),
    progress: document.querySelector("[role=progressbar]")?.getAttribute("aria-valuenow"),
    legend: [...document.querySelectorAll("button")].find((b) => b.textContent?.startsWith("Crates:"))?.textContent,
    crates: document.querySelectorAll("[data-crate]").length,
  }));

const API = "http://localhost:8123/api";

/** Plays the whole workflow through the API, for tests that only need a finished run. Returns the project id. */
export async function finishedProject(request: APIRequestContext): Promise<string> {
  const json = async (path: string, body?: unknown) => {
    const res = body === undefined ? await request.get(API + path) : await request.post(API + path, { data: body });
    expect(res.ok(), `${path}: ${res.status()}`).toBe(true);
    return (await res.json()) as never;
  };
  type Gate = { gate: string; payload: { question: { qid: string; recommended: string }; candidates: unknown[] } };
  const project: { id: string; client_token: string } = await json("/projects", {
    title: "Groomer app",
    raw_text: SAMPLE,
  });
  const run: { id: string } = await json(`/projects/${project.id}/runs`, {});
  for (let i = 0; i < 400; i++) {
    const { status }: { status: string } = await json(`/runs/${run.id}`);
    if (status === "completed") return project.id;
    expect(status).not.toBe("failed");
    const gates: Gate[] = status === "waiting" ? await json(`/runs/${run.id}/gates`) : [];
    const gate = gates[0];
    if (!gate) {
      await new Promise((r) => setTimeout(r, 100));
      continue;
    }
    if (gate.gate === "grill") {
      const { qid, recommended } = gate.payload.question;
      await json(`/runs/${run.id}/grill/answer`, { qid, action: "answer", answer: recommended, has_authority: true });
    } else if (gate.gate === "client") {
      const packet: { round: number; questions: { id: string; options: string[] }[]; ideas: { id: string }[] } =
        await json(`/client/${project.client_token}`);
      await json(`/client/${project.client_token}/answers`, {
        round: packet.round,
        answers: packet.questions.map((q) => ({ question_id: q.id, answer: q.options[0] ?? "Yes" })),
        idea_decisions: packet.ideas.slice(0, 1).map((x) => ({ idea_id: x.id, decision: "accept" })),
      });
    } else if (gate.gate === "gate1")
      await json(`/runs/${run.id}/gates/gate1`, { action: "approve", competitors: gate.payload.candidates });
    else if (gate.gate === "gate3")
      await json(`/runs/${run.id}/gates/gate3`, { action: "client_approved", approver: "Alex" });
    else await json(`/runs/${run.id}/gates/${gate.gate}`, { action: "approve" });
  }
  throw new Error("The run did not finish.");
}
