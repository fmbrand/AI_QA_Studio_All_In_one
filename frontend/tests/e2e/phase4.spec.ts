import { expect, type Page, test } from "@playwright/test";

const tab = (page: Page, name: string) =>
  page.getByRole("navigation", { name: "Project sections" }).getByRole("link", { name, exact: true }).click();

async function projectWithApprovedCase(page: Page) {
  await page.goto("/register");
  await page.getByLabel("Name").fill("Phase Four Tester");
  await page.getByLabel("Email").fill(`p4-${Date.now()}-${Math.random().toString(36).slice(2, 6)}@example.com`);
  await page.getByLabel("Password").fill("e2e-password-123");
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page).toHaveURL(/\/projects$/);
  await page.getByRole("button", { name: "Create your first project" }).click();
  let dialog = page.getByRole("dialog");
  await dialog.getByLabel("Project name").fill(`Automation ${Date.now()}`);
  await dialog.getByLabel("Platform").selectOption("web");
  await dialog.getByRole("button", { name: "Create project" }).click();
  await expect(page.getByRole("navigation", { name: "Project sections" })).toBeVisible();
  await expect(page.getByRole("dialog")).toHaveCount(0);

  await tab(page, "Test cases");
  await page.getByRole("button", { name: "Add test case" }).click();
  dialog = page.getByRole("dialog");
  await dialog.getByLabel("Title").fill("Verify that the sign-in page opens");
  await dialog.getByLabel("Expected result").fill("The page has a title.");
  await dialog.getByRole("button", { name: "Add test case" }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  const row = page.getByRole("row", { name: /TC_001/ });
  await row.getByRole("checkbox").check();
  await page.getByRole("button", { name: "Approve", exact: true }).click();
  await expect(row.getByText("Approved")).toBeVisible();
  await tab(page, "Automation");
}

async function writeScript(page: Page) {
  await page.getByRole("button", { name: "Write script" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.locator("#man-name").fill("Sign-in smoke");
  await dialog.getByRole("checkbox", { name: /TC_001/ }).check();
  await dialog.getByRole("button", { name: "Create" }).click();
  const script = page.getByRole("dialog");
  await expect(script.getByText("AUTO-001")).toBeVisible();
  await expect(script.getByText("TC_001 Verify that the sign-in page opens").first()).toBeVisible();
  return script;
}

test("automation: a hand-written script is checked, versioned and approved", async ({ page }) => {
  await projectWithApprovedCase(page);
  const script = await writeScript(page);
  const editor = script.getByLabel("Contents of tests/tc_001.spec.ts");
  await editor.fill(`${await editor.inputValue()}\nconst fs = require("fs");\n`);
  await script.getByRole("button", { name: "Save as v2" }).click();
  await expect(script.getByText("1 safety issue(s) block approval")).toBeVisible();
  await expect(script.getByText("require() is not allowed")).toBeVisible();
  await expect(script.getByRole("button", { name: "Approve" })).toBeDisabled();

  await editor.fill((await editor.inputValue()).replace('const fs = require("fs");', ""));
  await script.getByRole("button", { name: "Save as v3" }).click();
  await expect(script.getByText("safety issue(s) block approval")).toHaveCount(0);
  await script.getByRole("button", { name: "Approve" }).click();
  await expect(script.getByText("Approved", { exact: true })).toBeVisible();
  await script.getByText("History (3 versions)").click();
  await expect(script.getByText(/v2 · edit .* 1 issue/)).toBeVisible();
});

test("automation: an approved script runs in the sandbox and reports its result", async ({ page }) => {
  test.setTimeout(240_000);
  await projectWithApprovedCase(page);
  await expect(page.getByRole("tab", { name: "Scripts" })).toBeVisible();
  const noSandbox = await page.getByText("Script execution and exploring are off").isVisible();
  test.skip(noSandbox, "the API has no sandbox (SANDBOX_ENGINE) here");

  await page.getByRole("tab", { name: "Environments" }).click();
  await page.getByRole("button", { name: "Add environment" }).click();
  const envDialog = page.getByRole("dialog");
  await envDialog.locator("#env-name").fill("This app");
  await envDialog.locator("#env-url").fill(new URL(page.url()).origin);
  await envDialog.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("Not authorized")).toBeVisible();
  await page.getByRole("button", { name: "Authorize" }).click();
  await expect(page.getByText("Authorized", { exact: true })).toBeVisible();

  await page.getByRole("tab", { name: "Scripts" }).click();
  const script = await writeScript(page);
  await script.getByRole("button", { name: "Approve" }).click();
  await script.getByRole("button", { name: "Run", exact: true }).click();

  const run = page.getByRole("dialog");
  await expect(run.getByText("RUN-001")).toBeVisible();
  await expect(run.getByText("Passed", { exact: true })).toBeVisible({ timeout: 180_000 });
  await expect(run.getByText("TC_001 Verify that the sign-in page opens").first()).toBeVisible();
  const downloading = page.waitForEvent("download");
  await run.getByRole("button", { name: "Execution report" }).click();
  expect((await downloading).suggestedFilename()).toBe("RUN-001.md");
});
