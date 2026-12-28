import { expect, test } from '@playwright/test';

test.describe('rail', () => {
  test.describe('in a short window', () => {
    test.use({ viewport: { width: 1360, height: 480 } });

    test('the rail is 76 px wide and scrolls on its own', async ({ page }) => {
      await page.goto('/import');
      const rail = page.getByTestId('rail');
      await expect(rail).toBeVisible();

      const box = await rail.boundingBox();
      expect(box?.width).toBe(76);
      expect(box?.height).toBe(480);
      const sizes = await rail.evaluate((el) => ({
        scroll: el.scrollHeight,
        client: el.clientHeight,
      }));
      expect(sizes.scroll).toBeGreaterThan(sizes.client);

      await rail.evaluate((el) => el.scrollTo(0, el.scrollHeight));
      await expect(rail.getByTestId('api-state')).toBeInViewport();
      expect(await page.evaluate(() => window.scrollY)).toBe(0);

      await page.addStyleTag({ content: 'main > * { display: none }' });
      const overflow = await page.evaluate(() => {
        const root = document.documentElement;
        return root.scrollHeight - root.clientHeight;
      });
      expect(overflow).toBeLessThanOrEqual(0);
    });
  });

  test('the rail fits a tall window', async ({ page }) => {
    await page.goto('/import');
    const rail = page.getByTestId('rail');
    await expect(rail).toBeVisible();

    const overflow = await rail.evaluate(
      (el) => el.scrollHeight - el.clientHeight,
    );
    expect(overflow).toBeLessThanOrEqual(0);
  });
});
