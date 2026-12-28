import { TestBed } from '@angular/core/testing';
// eslint-disable-next-line @nx/enforce-module-boundaries -- the package path loads as empty text
import tokens from '../../../../../../node_modules/@rn-forge/ng-tailwind/assets/tokens.css' with {
  loader: 'text',
};
import theme from '../../../styles/theme.css' with { loader: 'text' };
import { CHART_COLORS, CHART_SERIES_TOKENS } from './chart-colors';

/** The `light-dark()` pair a stylesheet gives a custom property. */
function pair(css: string, name: string): [string, string] {
  const match = new RegExp(
    `${name}:\\s*light-dark\\(\\s*(#[0-9a-f]{6}),\\s*(#[0-9a-f]{6})\\s*\\)`,
  ).exec(css);
  if (!match) throw new Error(`${name} is not a light-dark() pair`);
  return [match[1], match[2]];
}

function luminance(hex: string): number {
  const [r, g, b] = [1, 3, 5].map((at) => {
    const c = parseInt(hex.slice(at, at + 2), 16) / 255;
    return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

function contrast(a: string, b: string): number {
  const [low, high] = [luminance(a), luminance(b)].sort((x, y) => x - y);
  return (high + 0.05) / (low + 0.05);
}

describe('chart colours', () => {
  it('has ten tokens with Other last', () => {
    expect(CHART_SERIES_TOKENS).toHaveLength(10);
    expect(CHART_SERIES_TOKENS[9]).toBe('--app-chart-other');
  });

  it.each(CHART_SERIES_TOKENS)('%s has 3:1 against the surfaces', (name) => {
    const colour = pair(theme, name);
    for (const surface of ['--rnf-surface-0', '--rnf-surface-1']) {
      const behind = pair(tokens, surface);
      expect(contrast(colour[0], behind[0])).toBeGreaterThanOrEqual(3);
      expect(contrast(colour[1], behind[1])).toBeGreaterThanOrEqual(3);
    }
  });

  it('reads every colour from the page and leaves nothing behind', () => {
    const before = document.body.childElementCount;
    const colours = TestBed.inject(CHART_COLORS)();
    expect(colours.series).toHaveLength(10);
    expect(document.body.childElementCount).toBe(before);
  });
});
