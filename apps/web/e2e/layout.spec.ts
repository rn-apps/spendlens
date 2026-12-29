import { expect, Locator, Page, test } from '@playwright/test';

/** Each screen, and what shows once its data has arrived. */
const SCREENS: [string, (page: Page) => Locator][] = [
  ['/overview?period=last-month', (page) => page.getByTestId('largest')],
  ['/transactions', (page) => page.getByTestId('rows')],
  ['/spending', (page) => page.getByTestId('ranked')],
  ['/recurring', (page) => page.getByTestId('series').first()],
  ['/savings', (page) => page.getByTestId('opportunity').first()],
  // CSV exports carry no statements.
  ['/statements', (page) => page.getByText('No statements yet')],
  ['/review', (page) => page.getByRole('tabpanel').getByRole('list').first()],
  ['/import', (page) => page.getByText('card.csv')],
  [
    '/rules',
    (page) =>
      page
        .getByText('No rules yet')
        .or(page.getByRole('button', { name: /^Edit / }).first()),
  ],
];

for (const colorScheme of ['light', 'dark'] as const) {
  test.describe(colorScheme, () => {
    test.use({ colorScheme });

    for (const [path, ready] of SCREENS) {
      test(`${path} loads cleanly and does not scroll sideways`, async ({
        page,
      }) => {
        const errors: string[] = [];
        page.on('pageerror', (error) => errors.push(String(error)));
        page.on('console', (message) => {
          if (message.type() === 'error') errors.push(message.text());
        });

        await page.goto(path);
        await expect(ready(page)).toBeVisible();

        const overflow = await page.evaluate(() => {
          const root = document.documentElement;
          return root.scrollWidth - root.clientWidth;
        });
        expect(overflow).toBeLessThanOrEqual(0);
        expect(errors).toEqual([]);
      });
    }
  });
}
