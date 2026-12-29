import { expect, Page, test } from '@playwright/test';

test.use({ viewport: { width: 390, height: 844 }, hasTouch: true });

/** The kit ignores a press outside a modal in its first 500 ms. */
const SETTLE = 600;

const bar = (page: Page) => page.getByTestId('top-bar');
const menu = (page: Page) => page.getByTestId('menu-button');
const drawer = (page: Page) => page.getByRole('dialog', { name: 'Menu' });

async function open(page: Page) {
  await page.getByRole('button', { name: 'Open menu' }).click();
  await expect(drawer(page)).toBeVisible();
}

test('the drawer leaves room to tap outside, and closes there', async ({
  page,
}) => {
  await page.goto('/overview');
  await open(page);
  const box = await page.locator('rnf-modal').boundingBox();
  expect(box?.x).toBe(0);
  expect(box?.width).toBe(288);

  await page.waitForTimeout(SETTLE);
  await page.touchscreen.tap(370, 400);
  await expect(drawer(page)).toHaveCount(0);
  await expect(menu(page)).toBeFocused();
});

test('every target is at least 44 px high', async ({ page }) => {
  await page.goto('/overview');
  await expect(bar(page).getByRole('link', { name: /^Review/ })).toBeVisible();
  const measure = async (root: ReturnType<typeof bar>) => {
    const targets = await root.locator('a, button').all();
    for (const target of targets) {
      const box = await target.boundingBox();
      expect
        .soft(box?.height, await target.innerHTML())
        .toBeGreaterThanOrEqual(44);
    }
    return targets.length;
  };

  // The Review link and the menu button.
  expect(await measure(bar(page))).toBe(2);
  await open(page);
  // Nine pages, the close button and three themes.
  expect(await measure(drawer(page))).toBe(13);
});

test('the page behind does not scroll while the drawer is open', async ({
  page,
}) => {
  await page.goto('/overview?period=12m');
  await expect(page.getByTestId('largest')).toBeVisible();
  await page.evaluate(() => window.scrollTo(0, 200));
  await open(page);
  const main = page.locator('main');
  const before = await main.boundingBox();

  await page.mouse.move(340, 500);
  await page.mouse.wheel(0, 600);
  await page.waitForTimeout(SETTLE);

  expect(await main.boundingBox()).toEqual(before);
});

test('the top bar stays while the page scrolls', async ({ page }) => {
  await page.goto('/overview?period=12m');
  await expect(page.getByTestId('largest')).toBeVisible();
  await page.evaluate(() => window.scrollTo(0, 600));
  expect(await page.evaluate(() => window.scrollY)).toBeGreaterThan(0);
  expect((await bar(page).boundingBox())?.y).toBe(0);
});

test('the drawer closes when the window reaches 820 px', async ({ page }) => {
  await page.goto('/overview');
  await open(page);
  await page.setViewportSize({ width: 900, height: 844 });
  await expect(drawer(page)).toHaveCount(0);
  await expect(bar(page)).toBeHidden();
  await expect(page.getByTestId('rail')).toBeVisible();
});
