import { expect, test } from '@playwright/test';

test('rejecting a saving lowers the total until it is brought back', async ({
  page,
}) => {
  await page.goto('/savings');
  const total = page
    .locator('app-kpi-card')
    .filter({ hasText: 'Counted total per year' });
  const card = page
    .getByTestId('opportunity')
    .filter({ hasText: 'Subscription: STREAMVIEW PLUS' });
  const amount = async () =>
    Number(
      (await total.innerText())
        .match(/\$([\d,]+\.\d\d)/)?.[1]
        .replace(/,/g, ''),
    );
  await expect(card).toBeVisible();
  const before = await amount();
  const shown = await total.innerText();

  await card.getByRole('button', { name: 'Not for us' }).click();
  await expect(card).toHaveCount(0);
  await expect.poll(amount).toBeLessThan(before);

  await page.getByRole('switch', { name: 'Show rejected' }).check();
  await card.getByRole('button', { name: 'Bring back' }).click();
  await expect(total).toHaveText(shown, { useInnerText: true });
});
