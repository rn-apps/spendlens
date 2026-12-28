import { expect, test } from '@playwright/test';

const MERCHANT = 'HARBORLIGHT';

test('a rule for a merchant is added, switched off and deleted', async ({
  page,
}) => {
  await page.goto('/rules');
  await page.getByRole('button', { name: 'Add rule' }).click();
  const form = page.getByRole('form', { name: 'New rule' });
  await form
    .getByRole('searchbox', { name: 'Find a merchant' })
    .fill('harborl');
  await form
    .getByRole('combobox', { name: /^Merchant/ })
    .selectOption({ label: MERCHANT });
  await form
    .getByRole('searchbox', { name: 'Search categories' })
    .fill('gifts');
  await form.getByRole('radio', { name: 'Gifts given' }).check();
  await form.getByRole('button', { name: 'Save rule' }).click();

  const outcome = page.getByRole('status').filter({ hasText: 'changed' });
  await expect(outcome).toHaveText(/Saved\. [1-9]\d* rows? changed/);
  const rule = page
    .getByRole('listitem')
    .filter({ hasText: `Merchant is ${MERCHANT}` });
  await expect(rule).toHaveCount(1);
  await expect(rule.getByText('On', { exact: true })).toBeVisible();

  await rule.getByRole('button', { name: 'Switch off' }).click();
  await expect(rule.getByText('Off', { exact: true })).toBeVisible();
  await expect(rule.getByRole('button', { name: 'Switch on' })).toBeEnabled();

  await rule.getByRole('button', { name: 'Delete' }).click();
  await page
    .getByRole('dialog')
    .or(page.getByRole('alertdialog'))
    .getByRole('button', { name: 'Delete' })
    .click();
  await expect(rule).toHaveCount(0);
  await expect(outcome).toHaveText(/Deleted\./);
});
