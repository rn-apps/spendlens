import { expect, Page, test } from '@playwright/test';

/** The widgets, in the order of the document. */
const WIDGETS = [
  'summary',
  'changed',
  'categories',
  'pace',
  'months',
  'attention',
  'merchants',
  'largest',
] as const;
type Widget = (typeof WIDGETS)[number];

async function open(page: Page, width: number, height: number) {
  await page.setViewportSize({ width, height });
  await page.goto('/overview?period=last-month');
  for (const name of ['pace', 'months']) {
    await expect(
      page.getByTestId(name).locator('canvas').first(),
    ).toBeVisible();
  }
  await expect(page.getByTestId('largest')).toBeVisible();
}

async function boxes(page: Page) {
  const found = {} as Record<Widget, { x: number; y: number; bottom: number }>;
  for (const name of WIDGETS) {
    const box = await page.getByTestId(name).boundingBox();
    if (!box) throw new Error(`${name} has no box`);
    found[name] = {
      x: Math.round(box.x),
      y: Math.round(box.y),
      bottom: Math.round(box.y + box.height),
    };
  }
  return found;
}

/**
 * Each column lists its widgets from the top; the first widgets of each row
 * share their top, and the columns run from left to right.
 */
async function expectLayout(page: Page, columns: Widget[][], rows: Widget[][]) {
  const box = await boxes(page);
  const lefts = columns.map(([first]) => box[first].x);
  expect(lefts).toEqual([...lefts].sort((a, b) => a - b));
  expect(new Set(lefts).size).toBe(columns.length);
  for (const [i, column] of columns.entries()) {
    for (const [j, name] of column.entries()) {
      expect(box[name].x, name).toBe(lefts[i]);
      if (j) {
        expect(box[name].y, name).toBeGreaterThanOrEqual(
          box[column[j - 1]].bottom,
        );
      }
    }
  }
  for (const row of rows) {
    for (const name of row) {
      expect(box[name].y, name).toBe(box[row[0]].y);
      expect(box[name].bottom, name).toBe(box[row[0]].bottom);
    }
  }
}

for (const colorScheme of ['light', 'dark'] as const) {
  test.describe(colorScheme, () => {
    test.use({ colorScheme });

    test('everything down to income against spend fits 1920 × 1080', async ({
      page,
    }) => {
      await open(page, 1920, 1080);
      for (const name of [
        'figures',
        'changed',
        'categories',
        'pace',
        'months',
      ]) {
        const box = await page.getByTestId(name).boundingBox();
        expect((box?.y ?? 0) + (box?.height ?? 0), name).toBeLessThanOrEqual(
          1080,
        );
      }
      expect(await page.evaluate(() => window.scrollY)).toBe(0);
    });
  });
}

for (const width of [1920, 1280]) {
  test(`three columns at ${width}`, async ({ page }) => {
    await open(page, width, 1080);
    await expectLayout(
      page,
      [
        ['summary', 'changed', 'attention'],
        ['categories', 'merchants'],
        ['pace', 'months', 'largest'],
      ],
      [
        ['changed', 'months'],
        ['attention', 'merchants', 'largest'],
      ],
    );
    const box = await boxes(page);
    expect(box.categories.y).toBe(box.summary.y);
    expect(box.pace.y).toBe(box.summary.y);
    expect(box.categories.bottom).toBe(box.changed.bottom);
  });
}

for (const width of [1279, 820]) {
  test(`two columns at ${width}`, async ({ page }) => {
    await open(page, width, 900);
    await expectLayout(
      page,
      [
        ['summary', 'changed', 'attention', 'largest'],
        ['categories', 'pace', 'months', 'merchants'],
      ],
      [
        ['summary', 'categories'],
        ['changed', 'pace'],
        ['attention', 'months'],
        ['largest', 'merchants'],
      ],
    );
  });
}

for (const width of [819, 390]) {
  test(`one column at ${width}`, async ({ page }) => {
    await open(page, width, 844);
    await expectLayout(
      page,
      [
        [
          'summary',
          'attention',
          'changed',
          'categories',
          'pace',
          'months',
          'merchants',
          'largest',
        ],
      ],
      [],
    );
  });
}

test('a line of Needs attention opens that kind in Review', async ({
  page,
}) => {
  await open(page, 1360, 900);
  const link = page
    .getByTestId('attention')
    .locator('a[href^="/review?kind="]')
    .first();
  const href = (await link.getAttribute('href')) ?? '';
  const kind = new URL(href, 'http://test').searchParams.get('kind');
  const name = (await link.innerText()).replace(/^\s*\d+\s+/, '').trim();
  await link.click();
  await expect(page).toHaveURL(new RegExp(`/review\\?kind=${kind}$`));
  await expect(
    page.getByRole('tab', { name: new RegExp(`^${name}`) }),
  ).toHaveAttribute('aria-selected', 'true');
});
