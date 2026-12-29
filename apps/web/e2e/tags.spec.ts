import { expect, test } from '@playwright/test';

const TAG = 'Lakeside weekend';
const RENAMED = 'Lake trip';

test('a tag is created on a transaction, filtered by, renamed and deleted', async ({
  page,
}) => {
  await page.goto('/transactions');
  const rows = page.getByTestId('rows').getByRole('link');
  await rows.first().click();

  const panel = page.getByRole('dialog');
  await panel.getByRole('textbox', { name: 'Add a tag' }).fill(TAG);
  await panel.getByRole('button', { name: `Create “${TAG}”` }).click();
  await expect(
    panel.getByRole('button', { name: `Remove ${TAG}` }),
  ).toBeVisible();
  await panel.getByRole('button', { name: 'Save' }).click();
  await expect(
    panel.getByRole('listitem').filter({ hasText: `Tags: none → ${TAG}` }),
  ).toBeVisible();
  await panel.getByRole('button', { name: 'Close' }).click();
  await expect(panel).toBeHidden();

  await page.getByRole('button', { name: 'Tags', exact: true }).click();
  await page.getByRole('checkbox', { name: TAG }).check();
  await expect(page).toHaveURL(/[?&]tagId=\d+/);
  await expect(
    page.getByRole('status').filter({ hasText: 'Total' }),
  ).toContainText('1 transaction ·');

  await page.goto('/rules');
  await page.getByRole('button', { name: `Rename ${TAG}` }).click();
  await page
    .getByRole('textbox', { name: `New name for ${TAG}` })
    .fill(RENAMED);
  await page.getByRole('button', { name: 'Save', exact: true }).click();
  await expect(
    page.getByRole('status').filter({ hasText: 'Renamed.' }),
  ).toBeVisible();

  await page.getByRole('button', { name: `Delete ${RENAMED}` }).click();
  await page
    .getByRole('dialog')
    .or(page.getByRole('alertdialog'))
    .getByRole('button', { name: 'Delete' })
    .click();
  await expect(
    page.getByRole('status').filter({ hasText: 'Deleted.' }),
  ).toBeVisible();
  await expect(
    page.getByRole('button', { name: `Delete ${RENAMED}` }),
  ).toHaveCount(0);
});
