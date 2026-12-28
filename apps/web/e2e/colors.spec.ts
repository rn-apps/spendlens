import { expect, Locator, Page, test } from '@playwright/test';

/** The palette's values, as `getComputedStyle` gives them. */
const PALETTES = {
  light: {
    ground: 'rgb(245, 245, 242)',
    accent: 'rgb(39, 53, 143)',
    accentMuted: 'rgb(220, 223, 237)',
    onAccent: 'rgb(255, 255, 255)',
    accent2Text: 'rgb(138, 90, 0)',
    accent2Muted: 'rgb(249, 238, 214)',
  },
  dark: {
    ground: 'rgb(18, 19, 22)',
    accent: 'rgb(138, 180, 248)',
    accentMuted: 'rgb(45, 53, 68)',
    onAccent: 'rgb(16, 19, 26)',
    accent2Text: 'rgb(233, 184, 114)',
    accent2Muted: 'rgb(64, 57, 48)',
  },
} as const;

type Palette = (typeof PALETTES)[keyof typeof PALETTES];

const selected = (page: Page) =>
  page.locator('rnf-segmented-control input:checked + .rnf-segment-face');

async function expectCurrent(link: Locator, palette: Palette) {
  await expect(link).toHaveAttribute('aria-current', 'page');
  await expect(link).toHaveCSS('color', palette.accent);
  await expect(link).toHaveCSS('background-color', palette.accentMuted);
}

/** The count is the last `span` of the link to Review. */
async function expectCount(link: Locator, palette: Palette) {
  const count = link.locator('span').last();
  await expect(count).toHaveText(/^\s*\d+\s*$/);
  await expect(count).toHaveCSS('color', palette.accent2Text);
  await expect(count).toHaveCSS('background-color', palette.accent2Muted);
  await expect(count).toHaveCSS('font-weight', '600');
}

for (const scheme of ['light', 'dark'] as const) {
  const palette = PALETTES[scheme];

  test.describe(scheme, () => {
    test.use({ colorScheme: scheme });

    test.describe('wide', () => {
      test.use({ viewport: { width: 1920, height: 1080 } });

      test('the rail and the period take the palette', async ({ page }) => {
        await page.goto('/overview');
        const rail = page.getByTestId('rail');
        await expect(rail).toHaveCSS('background-color', palette.ground);
        await expectCurrent(
          rail.getByRole('link', { name: 'Overview' }),
          palette,
        );
        await expectCount(rail.getByRole('link', { name: /^Review/ }), palette);
        await expect(selected(page)).toHaveCSS(
          'background-color',
          palette.accent,
        );
        await expect(selected(page)).toHaveCSS('color', palette.onAccent);
        await expect(selected(page)).toHaveCSS('font-weight', '600');
      });

      test('the selected period shows its keyboard focus', async ({ page }) => {
        await page.goto('/overview');
        const radio = page.locator('rnf-segmented-control input:checked');
        await expect(radio).toBeAttached();
        await expect(async () => {
          await page.keyboard.press('Tab');
          await expect(radio).toBeFocused({ timeout: 100 });
        }).toPass();
        await expect(selected(page)).toHaveCSS('outline-style', 'solid');
        await expect(selected(page)).toHaveCSS('outline-width', '2px');
        await expect(selected(page)).toHaveCSS(
          'outline-color',
          palette.onAccent,
        );
      });

      test("forced colours keep the system's", async ({ page }) => {
        await page.emulateMedia({ forcedColors: 'active' });
        await page.goto('/overview');
        await expect(selected(page)).toBeVisible();
        await expect(selected(page)).not.toHaveCSS(
          'background-color',
          palette.accent,
        );
      });
    });

    test.describe('phone', () => {
      test.use({ viewport: { width: 390, height: 844 } });

      test('the top bar and the drawer take the palette', async ({ page }) => {
        await page.goto('/overview');
        const bar = page.getByTestId('top-bar');
        await expect(bar).toHaveCSS('background-color', palette.ground);
        await expectCount(bar.getByRole('link', { name: /^Review/ }), palette);

        await page.getByRole('button', { name: 'Open menu' }).click();
        const drawer = page.getByRole('dialog', { name: 'Menu' });
        await expectCurrent(
          drawer.getByRole('link', { name: 'Overview' }),
          palette,
        );
        await expectCount(
          drawer.getByRole('link', { name: /^Review/ }),
          palette,
        );
      });
    });
  });
}
