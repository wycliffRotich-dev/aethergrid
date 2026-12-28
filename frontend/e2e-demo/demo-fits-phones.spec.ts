import { readFileSync } from "node:fs";
import { join } from "node:path";

import { expect, test, type Page } from "@playwright/test";

// The demo page fits a phone and its timeline can be read (ADR 0115). On
// 2026-12-28 the published page measured 698px wide at 360, 390 and 430px:
// the timeline drawing had a 640px minimum width inside a card that could
// not shrink. Its text was about 4px tall on a phone, 13 units in a drawing
// 2000 units wide shown 640px wide.

const ORIGIN = "https://demo.aethergrid.co.ke";
const live = process.env.DEMO_URL !== undefined;
const SMALLEST_READABLE_PX = 11;

async function open(page: Page, width: number): Promise<void> {
  await page.setViewportSize({ width, height: 900 });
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
}

for (const width of [360, 390]) {
  test(`at ${width}px the page is no wider than the screen`, async ({ page }) => {
    await open(page, width);
    const size = await page.evaluate(() => ({
      page: document.documentElement.scrollWidth,
      screen: document.documentElement.clientWidth,
    }));
    expect(size.page).toBeLessThanOrEqual(size.screen);
  });
}

for (const width of [390, 1280]) {
  test(`at ${width}px the timeline text is at least ${SMALLEST_READABLE_PX}px tall`, async ({ page }) => {
    await open(page, width);
    const smallest = await page.evaluate(() => {
      const svg = document.querySelector<SVGSVGElement>('section svg[role="img"]');
      if (svg === null) return 0;
      const scale = svg.getBoundingClientRect().width / svg.viewBox.baseVal.width;
      const sizes = Array.from(svg.querySelectorAll("text"), (t) => parseFloat(getComputedStyle(t).fontSize) * scale);
      return Math.min(...sizes);
    });
    expect(smallest).toBeGreaterThanOrEqual(SMALLEST_READABLE_PX);
  });

  test(`at ${width}px no timeline label overlaps another or leaves the drawing`, async ({ page }) => {
    await open(page, width);
    const problems = await page.evaluate(() => {
      const svg = document.querySelector<SVGSVGElement>('section svg[role="img"]');
      if (svg === null) return ["no timeline drawing"];
      const box = svg.getBoundingClientRect();
      const labels = Array.from(svg.querySelectorAll("text"), (t) => ({
        text: t.textContent ?? "",
        r: t.getBoundingClientRect(),
      }));
      const found: string[] = [];
      for (const { text, r } of labels) {
        if (r.left < box.left - 1 || r.right > box.right + 1 || r.top < box.top - 1 || r.bottom > box.bottom + 1) {
          found.push(`outside the drawing: ${text}`);
        }
      }
      for (let i = 0; i < labels.length; i++) {
        for (let j = i + 1; j < labels.length; j++) {
          const a = labels[i].r;
          const b = labels[j].r;
          if (a.left < b.right - 1 && b.left < a.right - 1 && a.top < b.bottom - 1 && b.top < a.bottom - 1) {
            found.push(`overlap: ${labels[i].text} / ${labels[j].text}`);
          }
        }
      }
      return found;
    });
    expect(problems).toEqual([]);
  });
}
