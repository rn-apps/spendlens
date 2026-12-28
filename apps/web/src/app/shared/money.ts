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
