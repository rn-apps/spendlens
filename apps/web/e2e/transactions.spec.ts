import { expect, test } from '@playwright/test';

test('a transaction is found, corrected with a note and closed', async ({
  page,
}) => {
  await page.goto('/transactions');
  const rows = page.getByTestId('rows').getByRole('link');
  await expect(rows.first()).toBeVisible();
  await page.getByRole('searchbox', { name: 'Search' }).fill('pinewood');
  // Every row left is the searched one, so the search has been applied.
  await expect(rows.filter({ hasNotText: 'PINEWOOD BISTRO' })).toHaveCount(0);
  await rows.first().click();

  const panel = page.getByRole('dialog');
  await expect(
    panel.getByRole('heading', { name: 'PINEWOOD BISTRO' }),
  ).toBeVisible();
  await panel
    .getByRole('searchbox', { name: 'Search categories' })
    .fill('coffee');
  await panel.getByRole('radio', { name: 'Coffee' }).check();
  await panel.getByRole('textbox', { name: 'Note' }).fill('only had a coffee');
  await panel.getByRole('button', { name: 'Save' }).click();

  const change = panel
    .getByRole('listitem')
    .filter({ hasText: 'only had a coffee' });
  await expect(change).toContainText('Coffee');

  await panel.getByRole('button', { name: 'Close' }).click();
  await expect(panel).toBeHidden();
  await expect(page).not.toHaveURL(/[?&]tx=/);
});
