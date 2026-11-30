import { expect, type Page, test } from "@playwright/test";

async function tab(page: Page, name: string) {
  const link = page.getByRole("navigation", { name: "Project sections" }).getByRole("link", { name, exact: true });
  const href = await link.getAttribute("href");
  await link.click();
  await expect(page).toHaveURL(new RegExp(`${href}$`)); // pages share row names; act only on the new one
}

/** Click until the dialog is really open (a click during a route change or a closing dialog can be lost). */
async function openDialog(page: Page, trigger: ReturnType<Page["getByRole"]>) {
  await expect(async () => {
    if ((await page.getByRole("dialog").count()) === 0) await trigger.click();
    await expect(page.getByRole("dialog")).toBeVisible({ timeout: 2000 });
  }).toPass({ timeout: 20_000 });
  return page.getByRole("dialog");
}

async function newProject(page: Page) {
  await page.goto("/register");
  await page.getByLabel("Name").fill("Phase Five Tester");
  await page.getByLabel("Email").fill(`p5-${Date.now()}-${Math.random().toString(36).slice(2, 6)}@example.com`);
  await page.getByLabel("Password").fill("e2e-password-123");
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page).toHaveURL(/\/projects$/);
  await page.getByRole("button", { name: "Create your first project" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Project name").fill(`Trace ${Date.now()}`);
  await dialog.getByLabel("Platform").selectOption("web");
  await dialog.getByRole("button", { name: "Create project" }).click();
  await expect(page.getByRole("navigation", { name: "Project sections" })).toBeVisible();
  await expect(page.getByRole("dialog")).toHaveCount(0);
}

test("traceability: a requirement change flags its test case, impact review clears it, and the team discusses it", async ({ page }) => {
  await newProject(page);

  await tab(page, "Requirements");
  await page.getByRole("button", { name: "Add requirement" }).click();
  let dialog = page.getByRole("dialog");
  await dialog.getByLabel("Title").fill("A customer can cancel a booking");
  await dialog.getByRole("button", { name: "Add requirement" }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  dialog = await openDialog(page, page.getByRole("row", { name: /REQ-001/ }).getByRole("button", { name: "A customer can cancel a booking" }));
  await dialog.getByRole("button", { name: "Approve v1" }).click();
  await expect(dialog.getByText("Approved", { exact: true })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toHaveCount(0);

  await tab(page, "Test cases");
  await page.getByRole("button", { name: "Add test case" }).click();
  dialog = page.getByRole("dialog");
  await dialog.getByLabel("Title").fill("Verify that a customer can cancel a booking");
  await dialog.getByLabel("Expected result").fill("The booking is cancelled.");
  await dialog.getByText("Requirements it tests (0)").click();
  await dialog.getByRole("checkbox", { name: /REQ-001/ }).check();
  await dialog.getByRole("button", { name: "Add test case" }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  const tcRow = page.getByRole("row", { name: /TC_001/ });
  await tcRow.getByRole("checkbox").check();
  await page.getByRole("button", { name: "Approve", exact: true }).click();
  await expect(tcRow.getByText("Approved")).toBeVisible();

  await tab(page, "Traceability");
  const reqRow = page.getByRole("row", { name: /REQ-001/ });
  await expect(reqRow.getByText("1/1 approved")).toBeVisible();

  await tab(page, "Requirements");
  dialog = await openDialog(page, page.getByRole("row", { name: /REQ-001/ }).getByRole("button", { name: "A customer can cancel a booking" }));
  await dialog.getByLabel("Title").fill("A customer can cancel a booking up to 2 hours before it starts");
  await dialog.getByRole("button", { name: "Save as new version" }).click();
  await expect(dialog.getByText("Version 2")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toHaveCount(0);

  await tab(page, "Traceability");
  await expect(page.getByRole("row", { name: /REQ-001/ }).getByText("1 outdated")).toBeVisible();
  await page.getByRole("row", { name: /REQ-001/ }).getByRole("button").first().click();
  await page.getByRole("dialog").getByRole("button", { name: "Analyse impact of the latest change" }).click();
  const impact = page.getByRole("dialog");
  await expect(impact.getByText("Impact of REQ-001 v1 → v2")).toBeVisible();
  await expect(impact.getByText("TC_001 Verify that a customer can cancel a booking — cites v1")).toBeVisible();
  await impact.getByRole("button", { name: "Still valid" }).click();
  await expect(impact.getByText("Decided:")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(page.getByRole("row", { name: /REQ-001/ }).getByText("1 outdated")).toHaveCount(0);

  await tab(page, "Test cases");
  dialog = await openDialog(page, page.getByRole("row", { name: /TC_001/ }).getByRole("button", { name: "Verify that a customer can cancel a booking" }));
  await dialog.getByLabel("Add a comment").fill("Checked against the new 2-hour rule.");
  await dialog.getByRole("button", { name: "Comment" }).click();
  await expect(dialog.getByText("Checked against the new 2-hour rule.")).toBeVisible();
  await expect(dialog.getByText("Discussion (1)")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toHaveCount(0);

  await tab(page, "Reports");
  await expect(page.getByText("Test coverage", { exact: true })).toBeVisible();
  // The edit sent REQ-001 back to draft, so nothing approved is left to cover.
  await expect(page.getByText("0 of 0 approved requirements have an approved test")).toBeVisible();
  await expect(page.getByRole("img", { name: "Test executions per day" })).toBeVisible();
});
