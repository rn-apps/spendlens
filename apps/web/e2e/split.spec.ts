import { expect, Page, test } from '@playwright/test';

const MERCHANT = 'GREEN BASKET GROCERS';

/** Opens the list of `MERCHANT`, newest first. */
async function search(page: Page) {
  await page.goto(`/transactions?q=${encodeURIComponent(MERCHANT)}`);
  const rows = page.getByTestId('rows').getByRole('link');
  await expect(rows.first()).toHaveText(MERCHANT);
  return rows;
}

test('a transaction is split, counted by category and put back', async ({
  page,
}) => {
  const rows = await search(page);
  await rows.first().click();
  const panel = page.getByRole('dialog');
  await panel.getByRole('button', { name: 'Split', exact: true }).click();
  await panel.getByRole('textbox', { name: 'Amount of part 1' }).fill('5.00');
  await panel.getByRole('button', { name: 'Add part' }).click();
  const rest = await panel
    .getByRole('textbox', { name: 'Amount of part 2' })
    .inputValue();
  await panel
    .getByRole('combobox', { name: 'Category of part 2' })
    .selectOption({ label: 'Gifts given' });
  await panel.getByRole('button', { name: 'Save split' }).click();
  await expect(panel.getByRole('button', { name: 'Edit split' })).toBeVisible();
  await panel.getByRole('button', { name: 'Close' }).click();
  await expect(panel).toBeHidden();

  await page.getByRole('button', { name: 'Categories', exact: true }).click();
  await page.getByRole('checkbox', { name: 'Gifts given' }).check();
  await expect(page).toHaveURL(/[?&]categoryId=\d+/);
  await page.keyboard.press('Escape');
  const row = page.getByTestId('rows').locator('tbody').getByRole('row');
  await expect(row).toHaveCount(1);
  await expect(row).toContainText('Split');
  await expect(row).toContainText(`-$${rest}`);
  await expect(row).toContainText('of -$');

  await row.getByRole('link').click();
  await panel.getByRole('button', { name: 'Remove split' }).click();
  await page.getByRole('button', { name: 'Remove', exact: true }).click();
  await expect(
    panel.getByRole('button', { name: 'Split', exact: true }),
  ).toBeFocused();
  // The row has left the filter, so the list behind is empty.
  await expect(row).toHaveCount(0);
});

/** Deletes the tag called `name` on the Rules page. */
async function deleteTag(page: Page, name: string) {
  await page.goto('/rules');
  await page.getByRole('button', { name: `Delete ${name}` }).click();
  await page
    .getByRole('dialog')
    .or(page.getByRole('alertdialog'))
    .getByRole('button', { name: 'Delete' })
    .click();
  await expect(
    page.getByRole('button', { name: `Delete ${name}` }),
  ).toHaveCount(0);
}

test('a tag on one part totals only that part', async ({ page }) => {
  const tag = 'Split dock';
  const rows = await search(page);
  await rows.first().click();
  const panel = page.getByRole('dialog');
  await panel.getByRole('button', { name: 'Split', exact: true }).click();
  await panel.getByRole('textbox', { name: 'Amount of part 1' }).fill('5.00');
  await panel.getByRole('button', { name: 'Add part' }).click();
  const rest = await panel
    .getByRole('textbox', { name: 'Amount of part 2' })
    .inputValue();
  await panel
    .getByRole('combobox', { name: 'Category of part 2' })
    .selectOption({ label: 'Gifts given' });
  await panel.getByRole('textbox', { name: 'Add a tag to part 2' }).fill(tag);
  await panel
    .getByRole('button', { name: `Create “${tag}” for part 2` })
    .click();
  await expect(
    panel.getByRole('button', { name: `Remove ${tag} from part 2` }),
  ).toBeVisible();
  await panel.getByRole('button', { name: 'Save split' }).click();
  await expect(panel.getByRole('button', { name: 'Edit split' })).toBeVisible();
  await panel.getByRole('button', { name: 'Close' }).click();
  await expect(panel).toBeHidden();

  await page.getByRole('button', { name: 'Tags', exact: true }).click();
  await page.getByRole('checkbox', { name: tag }).check();
  await expect(page).toHaveURL(/[?&]tagId=\d+/);
  await page.keyboard.press('Escape');
  const total = page.getByRole('status').filter({ hasText: 'Total' });
  await expect(total).toContainText('1 transaction ·');
  await expect(total).toContainText(`-$${rest}`);

  await page.getByTestId('rows').getByRole('link').click();
  await panel.getByRole('button', { name: 'Remove split' }).click();
  await page.getByRole('button', { name: 'Remove', exact: true }).click();
  await expect(
    panel.getByRole('button', { name: 'Split', exact: true }),
  ).toBeFocused();
  await deleteTag(page, tag);
});

test.describe('on a phone', () => {
  test.use({ viewport: { width: 390, height: 844 } });

  const overflow = (page: Page) =>
    page.evaluate(() =>
      [
        document.documentElement,
        ...document.querySelectorAll('rnf-modal, rnf-modal *'),
      ]
        // A field scrolls its own text, which moves nothing around it.
        .filter((element) => !element.matches('input, select, textarea'))
        .filter((element) => !element.matches('.sr-only'))
        .filter(
          (element) =>
            element.clientWidth > 0 &&
            element.scrollWidth > element.clientWidth,
        )
        .map((element) => element.outerHTML.slice(0, 200)),
    );

  test('the split editor fits a phone and works by keyboard', async ({
    page,
  }) => {
    const rows = await search(page);
    await rows.first().press('Enter');
    const panel = page.getByRole('dialog');
    const amount = (part: number) =>
      panel.getByRole('textbox', { name: `Amount of part ${part}` });
    const category = (part: number) =>
      panel.getByRole('combobox', { name: `Category of part ${part}` });
    const add = panel.getByRole('button', { name: 'Add part' });

    await panel
      .getByRole('button', { name: 'Split', exact: true })
      .press('Enter');
    await expect(amount(1)).toBeFocused();
    await page.keyboard.press('ControlOrMeta+a');
    await page.keyboard.type('5.00');
    await add.press('Enter');
    await expect(amount(2)).toBeFocused();
    await page.keyboard.press('ControlOrMeta+a');
    await page.keyboard.type('2.00');
    await page.keyboard.press('Tab');
    await expect(category(2)).toBeFocused();
    await page.keyboard.type('Coffee');
    await page.keyboard.press('Tab');
    await page.keyboard.press('Tab');
    await page.keyboard.type(
      'birthday-present-for-the-neighbours-down-the-long-lakeside-road',
    );
    const tag = 'a-weekend-away-at-the-cabin-by-the-long-lakeside-road';
    const addTag = panel.getByRole('textbox', { name: 'Add a tag to part 2' });
    await addTag.focus();
    await page.keyboard.type(tag);
    await panel
      .getByRole('button', { name: `Create “${tag}” for part 2` })
      .press('Enter');
    await expect(
      panel.getByRole('button', { name: `Remove ${tag} from part 2` }),
    ).toBeVisible();
    await expect(addTag).toBeFocused();
    await add.press('Enter');
    await expect(amount(3)).toBeFocused();
    await page.keyboard.press('Tab');
    await expect(category(3)).toBeFocused();
    await page.keyboard.type('Gifts');
    await expect(panel.getByRole('status')).toHaveText(
      'Nothing left to assign',
    );
    expect(await overflow(page)).toEqual([]);

    await panel.getByRole('button', { name: 'Save split' }).press('Enter');
    await expect(
      panel.getByRole('button', { name: 'Edit split' }),
    ).toBeFocused();
    expect(await overflow(page)).toEqual([]);

    await panel.getByRole('button', { name: 'Remove split' }).press('Enter');
    await page
      .getByRole('button', { name: 'Remove', exact: true })
      .press('Enter');
    await expect(
      panel.getByRole('button', { name: 'Split', exact: true }),
    ).toBeFocused();
    await deleteTag(page, tag);
  });
});
