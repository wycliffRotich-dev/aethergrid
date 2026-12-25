import { readFileSync } from "node:fs";
import { join } from "node:path";

import { expect, test } from "@playwright/test";

// The demo page renders its record in a browser (ADR 0126). On 2026-12-25 a
// page that could only say "The record could not be read." was published
// (ADR 0125), and no check before or after the upload ran the page.
//
// Without DEMO_URL the page is the build in dist-demo, and its read of
// https://demo.aethergrid.co.ke/public/run is answered with the built file,
// byte for byte. With DEMO_URL it is the published page and nothing is
// intercepted.

const ORIGIN = "https://demo.aethergrid.co.ke";
const live = process.env.DEMO_URL !== undefined;

test("the demo page shows the recorded run, with its refusal among the events", async ({ page }) => {
  const problems: string[] = [];
  page.on("console", (message) => {
    if (message.type() === "error" && !message.text().includes("favicon")) problems.push(message.text());
  });
  page.on("pageerror", (error) => problems.push(error.message));

  if (!live) {
    const record = readFileSync(join(process.cwd(), "dist-demo", "public", "run"));
    await page.route(`${ORIGIN}/public/run`, (route) =>
      route.fulfill({
        status: 200,
        headers: { "content-type": "application/octet-stream", "access-control-allow-origin": "*" },
        body: record,
      }),
    );
  }

  await page.goto(`/?v=${Date.now()}`);

  await expect(page.locator('ul[aria-label="events"] li')).toHaveCount(11);
  await expect(page.locator('ul[aria-label="events"] li[data-kind="refusal"]')).toHaveCount(1);
  await expect(page.getByText("hands the job to another worker")).toBeVisible();
  await expect(page.getByText("The record could not be read.")).toHaveCount(0);
  expect(problems).toEqual([]);
});
