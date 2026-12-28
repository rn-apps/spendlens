import { formatDate } from './date';

describe('formatDate', () => {
  it('formats an ISO date without shifting the day', () => {
    expect(formatDate('2026-01-01')).toBe('Jan 1, 2026');
    expect(formatDate('2026-12-31')).toBe('Dec 31, 2026');
  });

  it('refuses text that is not an ISO date', () => {
    expect(() => formatDate('01/02/2026')).toThrow(RangeError);
  });
});
