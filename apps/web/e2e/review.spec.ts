import { expect, test } from '@playwright/test';

test('categorizing a merchant removes its item and moves on', async ({
  page,
}) => {
  await page.goto('/review');
  const tab = page.getByRole('tab', { name: /^Unclassified/ });
  const items = page
    .getByRole('tabpanel')
    .getByRole('listitem')
    .filter({
      has: page.getByRole('heading'),
    });
  await expect(items.first()).toBeVisible();
  const before = Number((await tab.innerText()).match(/\d+/)?.[0]);
  expect(before).toBeGreaterThan(1);
  const item = items.first();
  const merchant = await item.getByRole('heading').innerText();

  await item.getByRole('button', { name: 'Pick category' }).click();
  await item.getByRole('searchbox', { name: 'Search categories' }).fill('gro');
  await item.getByRole('radio', { name: 'Groceries' }).check();
  await item.getByRole('button', { name: 'Save' }).click();

  await expect(page.getByRole('heading', { name: merchant })).toHaveCount(0);
  await expect(tab).toHaveText(new RegExp(`Unclassified\\s+${before - 1}`));
  await expect(items).toHaveCount(before - 1);
  await expect(items.first()).toBeFocused();
});

test('a chosen kind survives a reload', async ({ page }) => {
  await page.goto('/review');
  const tab = page.getByRole('tab', { name: /^Statement differences/ });
  await tab.click();
  await expect(page).toHaveURL(/kind=reconciliation_exception/);
  await page.reload();
  await expect(tab).toHaveAttribute('aria-selected', 'true');
  await expect(page).toHaveURL(/kind=reconciliation_exception/);
});
