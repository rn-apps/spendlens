import { BrowserContext, expect, Locator, Page, test } from '@playwright/test';

// Every figure that links to transactions must equal the total shown there.

interface Figure {
  where: string;
  href: string;
  cents: number;
}

/** Transaction lists opened at once. */
const TABS = 4;

/** The first amount in `text`, in cents, without its sign: spend is listed
 * as money out but shown as a positive figure. */
function centsOf(text: string): number {
  const amount = text.match(/\$([\d,]+)\.(\d\d)/);
  if (!amount) throw new Error(`No amount in: ${text}`);
  return Number(amount[1].replace(/,/g, '') + amount[2]);
}

async function figuresOf(where: string, area: Locator): Promise<Figure[]> {
  const links = area.getByRole('link');
  await expect(links.first(), where).toBeVisible();
  const found = await links.evaluateAll((all) =>
    all.map((link) => ({
      href: link.getAttribute('href') ?? '',
      text: (link as HTMLElement).innerText,
    })),
  );
  return found.map(({ href, text }) => ({
    where: `${where}: ${text.replace(/\s+/g, ' ')}`,
    href,
    cents: centsOf(text),
  }));
}

async function listedCents(page: Page, href: string): Promise<number> {
  await page.goto(href);
  const total = page.getByRole('status').filter({ hasText: 'Total' });
  const empty = page.getByText('No transactions here');
  await expect(total.or(empty), href).toBeVisible();
  if (await empty.isVisible()) return 0;
  return centsOf((await total.innerText()).split('Total')[1]);
}

async function compare(context: BrowserContext, figures: Figure[]) {
  const queue = [...figures];
  await Promise.all(
    Array.from({ length: TABS }, async () => {
      const page = await context.newPage();
      for (let next = queue.shift(); next; next = queue.shift()) {
        expect
          .soft(await listedCents(page, next.href), next.where)
          .toBe(next.cents);
      }
      await page.close();
    }),
  );
}

test('the figures on Overview match their transactions', async ({
  page,
  context,
}) => {
  test.slow();
  await page.goto('/overview?period=12m');
  const cards = page.getByTestId('figures');
  // Financing cost links only once the accounts have loaded.
  await expect(cards.getByRole('link')).toHaveCount(5);
  const months = page.getByTestId('months');
  await months.getByText('Open a month').click();

  // The two totals; a mover's row shows a difference, not its transactions.
  const totals = page
    .getByTestId('changed')
    .getByRole('listitem')
    .filter({ hasText: /(Previous|This) period/ });
  await expect(totals.getByRole('link')).toHaveCount(2);

  const figures = [
    ...(await figuresOf('card', cards)),
    ...(await figuresOf('changed', totals)),
    ...(await figuresOf('month', months)),
    ...(await figuresOf('category', page.getByTestId('category-rows'))),
    ...(await figuresOf('merchant', page.getByTestId('merchants'))),
    ...(await figuresOf('largest', page.getByTestId('largest'))),
  ];
  await compare(context, figures);
});

for (const by of ['category', 'merchant', 'account', 'person']) {
  test(`the figures on Spending by ${by} match their transactions`, async ({
    page,
    context,
  }) => {
    test.slow();
    await page.goto(`/spending?by=${by}`);
    const ranked = page.getByTestId('ranked');
    await expect(ranked).toBeVisible();
    const months = page.getByTestId('months');
    await months.getByText('Open a month').click();

    const figures = [
      ...(await figuresOf('ranked', ranked)),
      ...(await figuresOf('month', months)),
    ];
    await compare(context, figures);
  });
}
