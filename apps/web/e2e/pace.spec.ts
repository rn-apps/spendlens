import { expect, test } from '@playwright/test';

/** The first day of the month `back` months before this one. */
function firstOfMonth(back: number): string {
  const today = new Date();
  const day = new Date(today.getFullYear(), today.getMonth() - back, 1);
  const month = String(day.getMonth() + 1).padStart(2, '0');
  return `${day.getFullYear()}-${month}-01`;
}

test('a point on the spend pace opens its day', async ({ page }) => {
  await page.goto('/overview?period=last-month');
  const chart = page.getByTestId('pace').getByRole('img');
  await expect(chart.locator('canvas').first()).toBeVisible();
  await chart.scrollIntoViewIfNeeded();
  const box = await chart.boundingBox();
  if (!box) throw new Error('The chart has no box');

  // The point's height is not known, so try down the plot; a point is 8px.
  const x = box.x + box.width / 2;
  for (let y = box.y + 40; y < box.y + box.height; y += 4) {
    await page.mouse.move(x, y);
    await page.waitForTimeout(50);
    await page.mouse.click(x, y);
    await page.waitForTimeout(50);
    if (page.url().includes('/transactions')) break;
  }

  await expect(page).toHaveURL(/\/transactions\?/);
  const params = new URL(page.url()).searchParams;
  const from = params.get('from') ?? '';
  expect(params.get('to')).toBe(from);
  // The point may be on either line.
  expect(from >= firstOfMonth(2)).toBe(true);
  expect(from < firstOfMonth(0)).toBe(true);
});
