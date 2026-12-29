import { TestBed } from '@angular/core/testing';
import { CHART_COLORS, CHART_SERIES_TOKENS } from './chart-colors';

describe('chart colours', () => {
  it('has seven series with Other last', () => {
    expect(CHART_SERIES_TOKENS).toHaveLength(8);
    expect(CHART_SERIES_TOKENS[7]).toBe('--app-chart-other');
  });

  it('reads every colour from the page and leaves nothing behind', () => {
    const before = document.body.childElementCount;
    const colours = TestBed.inject(CHART_COLORS)();
    expect(colours.series).toHaveLength(8);
    expect(colours).toHaveProperty('muted', expect.any(String));
    expect(colours).toHaveProperty('subtle', expect.any(String));
    expect(document.body.childElementCount).toBe(before);
  });
});
