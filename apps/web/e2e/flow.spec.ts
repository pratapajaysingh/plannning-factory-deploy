import { expect, test } from "@playwright/test";
import { audit, dialog, finishedProject, grill, mapState, openDecision, shot, start } from "./helpers";

test("from a vague request to a ready backlog", async ({ page, context }) => {
  test.setTimeout(240_000);
  const problems: string[] = [];
  page.on("pageerror", (e) => problems.push(e.message));
  await start(page);
  await expect(page.getByTestId("stage")).toBeVisible();
  await shot(page, "map-start");

  const asked = await grill(page);
  expect(asked.length).toBeGreaterThanOrEqual(3);
  expect(new Set(asked).size).toBe(asked.length);

  await openDecision(page, "Approve the competitors");
  await shot(page, "gate1");
  await audit(page);
  await page.getByRole("button", { name: /^Approve \d+ products$/ }).click();

  await openDecision(page, "Review the draft brief");
  await shot(page, "gate2");
  await audit(page);

  // A refresh while the factory waits shows the same map again.
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toBeHidden();
  const before = await mapState(page);
  await shot(page, "map-gate2");
  await audit(page);
  await page.reload();
  await expect(page.getByRole("button", { name: "Open the decision" })).toBeVisible();
  expect(await mapState(page)).toEqual(before);

  await openDecision(page, "Review the draft brief");
  // The map stays usable next to the decision.
  await page.getByRole("button", { name: /^Station 2,/ }).focus();
  await expect(page.getByRole("button", { name: /^Station 2,/ })).toBeInViewport();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { name: "What it does" })).toBeVisible();
  await openDecision(page, "Review the draft brief");
  // Remaining blockers can send the brief back for a second client round.
  for (let round = 1; round <= 2; round++) {
    await page.getByRole("button", { name: "Approve and open the client page" }).click();
    await openDecision(page, "Waiting for the client");
    await shot(page, "client-wait");
    await audit(page);

    const popup = context.waitForEvent("page");
    await page.getByRole("link", { name: "Open the client page" }).click();
    const client = await popup;
    const cards = client.locator("form > ol > li");
    await expect(cards.first()).toBeVisible();
    const count = await cards.count();
    expect(count).toBeGreaterThanOrEqual(round === 1 ? 3 : 1);
    const prompts = (await cards.getByRole("heading").allTextContents()).map((text) => text.replace(/^\d+\.\s*/, ""));
    expect(new Set(prompts).size).toBe(count);
    for (const card of await cards.all()) {
      if (await card.getByRole("radio").count()) await card.locator("label:has(input[type=radio])").first().click();
      else await card.getByRole("textbox").fill("Yes, that is right.");
    }
    if (round === 1) {
      await client
        .locator("label")
        .filter({ hasText: /^Accept$/ })
        .first()
        .click();
    }
    await client.getByLabel("Your name").fill("Sam");
    await shot(client, "client", true);
    await audit(client);
    await client.getByRole("button", { name: "Send my answers" }).click();
    await expect(client.getByText("Your answers were sent")).toBeVisible();
    await client.close();

    await openDecision(page, /^(Review the draft brief|Approve the baseline)$/);
    if (await dialog(page, "Approve the baseline").isVisible()) break;
  }
  await expect(dialog(page, "Approve the baseline")).toBeVisible();
  await page.getByLabel("Name of the approver").fill("Alex");
  await shot(page, "gate3");
  await audit(page);
  await page.getByRole("button", { name: "Approve the baseline", exact: true }).click();

  await openDecision(page, "Approve the backlog");
  await shot(page, "gate4");
  await audit(page);
  await page.getByRole("button", { name: "Approve the backlog", exact: true }).click();

  await expect(page.getByRole("link", { name: "Open the backlog" })).toBeVisible();
  await expect(page.getByRole("button", { name: "5 of 5 stars earned" })).toBeVisible();
  for (let id = 1; id <= 24; id++)
    await expect(page.getByRole("button", { name: new RegExp(`^Station ${id}, .*, done$`) })).toBeVisible();
  await shot(page, "map-done");

  await page.getByRole("button", { name: /^Station 18,/ }).click();
  await expect(page.getByRole("heading", { name: "Checks" })).toBeVisible();
  await shot(page, "drawer");
  await audit(page);
  await page.keyboard.press("Escape");
  expect(problems).toEqual([]);
});

test("a finished run shows its brief, proof, research, ideas and backlog", async ({ page }) => {
  await page.goto(`/projects/${await finishedProject(page.request)}`);
  await page.getByRole("link", { name: "Open the backlog" }).click();
  await expect(page.getByRole("heading", { name: /^S0:/ })).toBeVisible();
  expect(await page.getByRole("heading", { name: /^S\d+:/ }).count()).toBeGreaterThanOrEqual(5);
  await shot(page, "backlog");
  await audit(page);
  const file = page.waitForEvent("download");
  await page.getByRole("button", { name: "Issues (CSV)" }).click();
  expect((await file).suggestedFilename()).toMatch(/\.csv$/);

  const nav = page.getByRole("navigation", { name: "Views" });
  await nav.getByRole("link", { name: "brief" }).click();
  const version = page.getByRole("combobox", { name: "Version" });
  await expect(version).toHaveText("Version 2");
  await shot(page, "brief");
  await audit(page);
  await page.getByRole("button", { name: "Show proof" }).first().click();
  await shot(page, "brief-proof");
  await page.keyboard.press("Escape");
  await page.getByRole("button", { name: "Compare with v1" }).click();
  await expect(page.getByRole("heading", { name: "What changed" })).toBeVisible();
  await shot(page, "brief-diff");

  // The dropdowns work with the keyboard and the mouse.
  await version.focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("option", { name: "Version 2" })).toBeFocused();
  await page.keyboard.press("ArrowUp");
  await expect(page.getByRole("option", { name: "Version 1" })).toBeFocused();
  await page.keyboard.press("Tab");
  await expect(page.getByRole("option", { name: "Version 1" })).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(version).toHaveText("Version 1");
  const filter = page.getByRole("combobox", { name: "Filter items by status" });
  await filter.click();
  await page.getByRole("option", { name: /^Suggestion/ }).hover();
  await shot(page, "select-filter");
  // An open list keeps the focus and hides the page behind it, so only the list is checked.
  await audit(page, "[role=listbox]");
  await page.getByRole("option", { name: /^Suggestion/ }).click();
  await expect(filter).toHaveText(/^Suggestion/);
  await page.getByRole("combobox", { name: "Project" }).click();
  await page.getByRole("option", { name: "New project" }).hover();
  await shot(page, "select-project");
  await audit(page, "[role=listbox]");
  await page.keyboard.press("Escape");
  await expect(page.getByRole("option")).toHaveCount(0);

  await nav.getByRole("link", { name: "research" }).click();
  await expect(page.getByText("Reference only, not requirements.")).toBeVisible();
  await shot(page, "research", true);
  await audit(page);
  await nav.getByRole("link", { name: "ideas" }).click();
  await expect(page.getByRole("heading", { name: "Originality report" })).toBeVisible();
  await shot(page, "ideas", true);
  await audit(page);
  await nav.getByRole("link", { name: "questions" }).click();
  await expect(page.getByRole("heading", { name: "Grill log" })).toBeVisible();
  await shot(page, "questions", true);
  await audit(page);
  await nav.getByRole("link", { name: "timeline" }).click();
  await shot(page, "timeline");
  await audit(page);
});

test("a finished run can be replayed", async ({ page }) => {
  await page.goto(`/projects/${await finishedProject(page.request)}?view=timeline`);
  await page.getByRole("link", { name: "Replay this run" }).click();
  await page.getByText("16×").click();
  await expect(page.getByRole("button", { name: "Play again" })).toBeVisible({ timeout: 60_000 });
  await expect(page.getByRole("button", { name: "5 of 5 stars earned" })).toBeVisible();
  await expect(dialog(page, /./)).toHaveCount(0);

  // Opened a second time, it starts again from the beginning.
  await page.getByRole("button", { name: "Leave replay" }).click();
  await expect(page.getByRole("link", { name: "Open the backlog" })).toBeVisible();
  await page.getByRole("link", { name: "timeline" }).click();
  await page.getByRole("link", { name: "Replay this run" }).click();
  await expect(page.getByRole("button", { name: "Pause" })).toBeVisible();
  await expect(page.getByRole("button", { name: /^Station 1,.*done$/ })).toBeVisible();
});

test("the demo plays the whole workflow by itself", async ({ page }) => {
  test.setTimeout(240_000);
  await page.goto("/");
  await page.getByRole("button", { name: "Watch the demo" }).click();
  await page.waitForURL(/demo=1/);
  const began = Date.now();
  await expect(page.getByText("The demo answers for you and the client")).toBeVisible();
  await expect(dialog(page, "Question 1")).toBeVisible();
  await shot(page, "demo-question");
  await expect(page.getByRole("link", { name: "Open the backlog" })).toBeVisible({ timeout: 220_000 });
  await expect(page.getByText("Fake client quote: caught")).toBeVisible();
  console.log(`Demo length: ${Math.round((Date.now() - began) / 1000)} s`);
});

test("a person can take over the demo, and answer for the client in place", async ({ page }) => {
  test.setTimeout(120_000);
  await page.goto("/");
  await page.getByRole("button", { name: "Watch the demo" }).click();
  await expect(dialog(page, "Review the draft brief")).toBeVisible({ timeout: 90_000 });
  await page.getByRole("button", { name: "Take over" }).click();
  await page.getByRole("button", { name: "Approve and open the client page" }).click();
  await openDecision(page, "Waiting for the client");
  await page.waitForTimeout(5000);
  await expect(dialog(page, "Waiting for the client")).toBeVisible();
  await page.getByRole("button", { name: "Answer here" }).click();
  const cards = page.locator("form > ol > li");
  await expect(cards.first()).toBeVisible();
  for (const card of await cards.all()) {
    if (await card.getByRole("radio").count()) await card.locator("label:has(input[type=radio])").first().click();
    else await card.getByRole("textbox").fill("Yes, that is right.");
  }
  await shot(page, "client-here");
  await audit(page);
  await page.getByRole("button", { name: "Send my answers" }).click();
  await openDecision(page, /Approve the baseline|Waiting for the client/);
});
