import { expect, test } from "@playwright/test";
import { grill, openDecision, shot, start } from "./helpers";

test("planted mistakes are caught on screen", async ({ page }) => {
  await start(page, { stress: ["Fake client quote", "Copied idea"] });
  await grill(page);
  await openDecision(page, "Approve the competitors");
  await page.getByRole("button", { name: /^Approve \d+ products$/ }).click();
  await openDecision(page, "Review the draft brief");
  await page.keyboard.press("Escape");
  await expect(page.getByText("Fake client quote: caught")).toBeVisible();
  await expect(page.getByText("Copied idea: caught")).toBeVisible();
  await shot(page, "stress", true);
});

test("research can be switched off, and both rooms show it", async ({ page }) => {
  await start(page, { research: "Off" });
  await grill(page);
  await openDecision(page, "Review the draft brief");
  await page.keyboard.press("Escape");
  await expect(page.locator("[data-skipped]")).toHaveCount(2);
  await shot(page, "skipped");
  await page.getByRole("link", { name: "research" }).click();
  await expect(page.getByRole("heading", { name: "Research was skipped" })).toBeVisible();
});

test("a phone gets the list, and the map on request", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await start(page);
  await openDecision(page, "Question 1");
  await shot(page, "phone-grill");
  await page.keyboard.press("Escape");
  await expect(page.getByRole("heading", { name: "Mailroom" })).toBeVisible();
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow).toBeLessThanOrEqual(0);
  await shot(page, "phone-list", true);
  await page.getByRole("combobox", { name: "Project" }).click();
  await expect(page.getByRole("option", { name: "New project" })).toBeVisible();
  await shot(page, "phone-select");
  await page.keyboard.press("Escape");
  await page.getByRole("button", { name: "Show the map" }).click();
  await expect(page.getByTestId("stage")).toBeVisible();
  await shot(page, "phone-map");
});

test("stations are real buttons in station order", async ({ page }) => {
  await start(page);
  await openDecision(page, "Question 1");
  await page.keyboard.press("Escape");
  await page.getByRole("button", { name: /^Station 1,/ }).focus();
  await page.keyboard.press("Tab");
  await expect(page.getByRole("button", { name: /^Station 2,/ })).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { name: "What it does" })).toBeVisible();
});

test("on a phone the demo can be watched and stopped", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await page.getByRole("button", { name: "Watch the demo" }).click();
  await expect(page.getByRole("button", { name: /^4 Griller waiting for you/ })).toBeVisible();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await shot(page, "phone-demo");
  await page.getByRole("button", { name: "Take over" }).click();
  await openDecision(page, /^Question/);
});

test("Send back to Merger keeps the review drawer usable", async ({ page }) => {
  await start(page, { research: "Off" });
  await grill(page);
  await openDecision(page, "Review the draft brief");
  let sent = 0;
  let unblock!: () => void;
  const finishing = new Promise<void>((resolve) => {
    unblock = resolve;
  });
  await page.route("**/api/runs/*/gates/gate2", async (route) => {
    sent += 1;
    expect(route.request().postDataJSON()).toMatchObject({
      action: "send_back",
      step: 15,
      note: "Review the open points.",
    });
    if (sent === 1) {
      await route.fulfill({
        status: 422,
        json: { detail: "Please try again" },
        headers: {
          "access-control-allow-origin": new URL(page.url()).origin,
          "access-control-allow-credentials": "true",
        },
      });
      return;
    }
    await finishing;
    await route.continue();
  });

  const drawer = page.getByRole("dialog", { name: "Review the draft brief" });
  const send = drawer.getByRole("button", { name: "Send back" });
  await send.click();
  await drawer.getByText("Merger: open points", { exact: true }).click();
  await expect(drawer.getByRole("radio", { name: "Merger: open points" })).toBeChecked();
  const note = drawer.getByLabel("What should change?");
  await note.fill("Review the open points.");
  await send.click();
  await expect(drawer.getByRole("alert")).toHaveText("Please try again");
  await expect(note).toHaveValue("Review the open points.");
  const response = page.waitForResponse((res) => res.url().endsWith("/gates/gate2") && res.status() === 202);
  try {
    await send.click();
    await expect(drawer.getByText("Sending to Merger…")).toBeVisible();
    await expect(send).toBeDisabled();
  } finally {
    unblock();
  }
  await response;
  await expect(drawer.getByRole("button", { name: "Approve and open the client page" })).toBeVisible();
  expect(sent).toBe(2);
});
