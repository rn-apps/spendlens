import { decimalOfMinor, formatMinor, parseMinor } from './money';

describe('formatMinor', () => {
  it('formats negative and positive minor units', () => {
    expect(formatMinor(-123456, 'USD')).toBe('-$1,234.56');
    expect(formatMinor(123456, 'USD')).toBe('$1,234.56');
  });

  it('keeps the sign and the zeros of amounts below one unit', () => {
    expect(formatMinor(-5, 'USD')).toBe('-$0.05');
    expect(formatMinor(0, 'USD')).toBe('$0.00');
    expect(formatMinor(100, 'USD')).toBe('$1.00');
  });

  it('honours the sign option', () => {
    expect(formatMinor(250, 'USD', { sign: 'always' })).toBe('+$2.50');
    expect(formatMinor(-250, 'USD', { sign: 'always' })).toBe('-$2.50');
    expect(formatMinor(0, 'USD', { sign: 'always' })).toBe('$0.00');
    expect(formatMinor(-250, 'USD', { sign: 'never' })).toBe('$2.50');
  });

  it("uses the currency's own number of fraction digits", () => {
    expect(formatMinor(1234, 'JPY')).toBe('¥1,234');
    expect(formatMinor(1234, 'KWD')).toBe('KWD\u00a01.234');
  });

  it('is exact for the largest safe integer', () => {
    expect(formatMinor(Number.MAX_SAFE_INTEGER, 'USD')).toBe(
      '$90,071,992,547,409.91',
    );
  });

  it('refuses a value that is not a safe integer', () => {
    expect(() => formatMinor(1.5, 'USD')).toThrow(RangeError);
  });
});

describe('parseMinor', () => {
  it('reads an amount into minor units without rounding', () => {
    expect(parseMinor('12', 'USD')).toBe(1200);
    expect(parseMinor(' 0.07 ', 'USD')).toBe(7);
    expect(parseMinor('19.9', 'USD')).toBe(1990);
    expect(parseMinor('500', 'JPY')).toBe(500);
  });

  it.each(['', '-1', '1.234', '1,000', 'ten', '99999999999999999999'])(
    'refuses %j',
    (text) => expect(parseMinor(text, 'USD')).toBeNull(),
  );

  it('writes minor units back as a plain amount', () => {
    expect(decimalOfMinor(1990, 'USD')).toBe('19.90');
    expect(decimalOfMinor(7, 'USD')).toBe('0.07');
    expect(decimalOfMinor(500, 'JPY')).toBe('500');
  });
});
