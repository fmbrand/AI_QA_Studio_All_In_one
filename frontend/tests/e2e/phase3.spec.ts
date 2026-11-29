import { expect, type Page, test } from "@playwright/test";

// 1x1 PNG
const PNG = Buffer.from(
  "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==",
  "base64",
);

const tab = (page: Page, name: string) =>
  page.getByRole("navigation", { name: "Project sections" }).getByRole("link", { name, exact: true }).click();

async function newProject(page: Page) {
  await page.goto("/register");
  await page.getByLabel("Name").fill("Phase Three Tester");
  await page.getByLabel("Email").fill(`p3-${Date.now()}-${Math.random().toString(36).slice(2, 6)}@example.com`);
  await page.getByLabel("Password").fill("e2e-password-123");
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page).toHaveURL(/\/projects$/);
  await page.getByRole("button", { name: "Create your first project" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Project name").fill(`QA ${Date.now()}`);
  await dialog.getByLabel("Platform").selectOption("web");
  await dialog.getByRole("button", { name: "Create project" }).click();
  await expect(page.getByRole("navigation", { name: "Project sections" })).toBeVisible();
}

test("designs: uploaded screenshots are stored in order and open beside their analysis", async ({ page }) => {
  await newProject(page);
  await tab(page, "Designs");
  await expect(page.getByText("No screens yet")).toBeVisible();
  await page.getByTestId("screens-input").setInputFiles([
    { name: "01-login.png", mimeType: "image/png", buffer: PNG },
    { name: "02-home.png", mimeType: "image/png", buffer: PNG },
  ]);
  const first = page.getByRole("row", { name: /01-login/ });
  await expect(first).toBeVisible();
  await expect(page.getByRole("row").nth(1)).toContainText("01-login");
  await expect(page.getByRole("row").nth(2)).toContainText("02-home");
  await first.getByRole("button").first().click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByRole("img", { name: "Screenshot of 01-login" })).toBeVisible();
  await dialog.getByRole("button", { name: "Edit" }).click();
  await dialog.getByLabel("Screen name").fill("Login");
  await dialog.getByRole("button", { name: "Add component" }).click();
  await dialog.getByLabel("Component name").fill("Sign in button");
  await dialog.getByRole("button", { name: "Save changes" }).click();
  await expect(dialog.getByRole("list", { name: "Components" })).toContainText("Sign in button");
  await expect(dialog.getByRole("button", { name: "Approve analysis" })).toBeVisible();
});

test("test cases: the title rule, review and export in the default format", async ({ page }) => {
  await newProject(page);
  await tab(page, "Test cases");
  await expect(page.getByText("No test cases yet")).toBeVisible();
  await page.getByRole("button", { name: "Add test case" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Title").fill("Check login");
  await dialog.getByLabel("Expected result").fill("The user is signed in.");
  await dialog.getByRole("button", { name: "Add test case" }).click();
  await expect(dialog.getByRole("alert")).toContainText("Verify that");
  await dialog.getByLabel("Title").fill("Verify that a registered user can sign in");
  await dialog.getByRole("button", { name: "Add test case" }).click();

  const row = page.getByRole("row", { name: /TC_001/ });
  await expect(row.getByText("Draft")).toBeVisible();
  await row.getByRole("checkbox").check();
  await page.getByRole("button", { name: "Approve", exact: true }).click();
  await expect(row.getByText("Approved")).toBeVisible();

  await page.getByRole("button", { name: "Export" }).click();
  const downloading = page.waitForEvent("download");
  await page.getByRole("menuitem", { name: "CSV", exact: true }).click();
  const file = await downloading;
  expect(file.suggestedFilename()).toMatch(/test-cases\.csv$/);
  const text = await (await file.createReadStream()).toArray().then((parts) => Buffer.concat(parts).toString("utf8"));
  expect(text).toContain("TC ID,Module,Title,Expected Result");
  expect(text).toContain("TC_001,,Verify that a registered user can sign in,The user is signed in.");
});
