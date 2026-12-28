/** Which amounts carry a sign. */
export type MoneySign = 'auto' | 'always' | 'never';

/**
 * Formats an integer amount of minor units, such as cents, in `en-US`.
 * `sign` is `'auto'` (`-` when negative), `'always'` (also `+` when positive)
 * or `'never'`. Throws `RangeError` when `minor` is not a safe integer.
 */
export function formatMinor(
  minor: number,
  currency: string,
  { sign = 'auto' }: { sign?: MoneySign } = {},
): string {
  if (!Number.isSafeInteger(minor)) {
    throw new RangeError(`Not a whole number of minor units: ${minor}`);
  }
  const format = new Intl.NumberFormat('en-US', {
    style: 'currency',
    currency,
  });
  const places = format.resolvedOptions().maximumFractionDigits ?? 0;
  const digits = String(Math.abs(minor)).padStart(places + 1, '0');
  const split = digits.length - places;
  const fraction = digits.slice(split);
  // Only the whole part is formatted as a number, so no division is needed.
  const text = format
    .formatToParts(BigInt(digits.slice(0, split)))
    .map((part) => (part.type === 'fraction' ? fraction : part.value))
    .join('');

  if (sign === 'never' || minor === 0) return text;
  if (minor < 0) return `-${text}`;
  return sign === 'always' ? `+${text}` : text;
}

/**
 * Reads an unsigned amount typed as `12` or `12.50` into minor units of
 * `currency`; `null` for other text or more decimals than the currency has.
 */
export function parseMinor(text: string, currency: string): number | null {
  const places = placesOf(currency);
  const match = /^(\d+)(?:\.(\d+))?$/.exec(text.trim());
  if (!match || (match[2]?.length ?? 0) > places) return null;
  const minor = Number(match[1] + (match[2] ?? '').padEnd(places, '0'));
  return Number.isSafeInteger(minor) ? minor : null;
}

/** An unsigned `minor` amount as `parseMinor` reads it, such as `12.50`. */
export function decimalOfMinor(minor: number, currency: string): string {
  const places = placesOf(currency);
  const digits = String(minor).padStart(places + 1, '0');
  if (!places) return digits;
  return `${digits.slice(0, -places)}.${digits.slice(-places)}`;
}

function placesOf(currency: string): number {
  const format = new Intl.NumberFormat('en-US', {
    style: 'currency',
    currency,
  });
  return format.resolvedOptions().maximumFractionDigits ?? 0;
}
