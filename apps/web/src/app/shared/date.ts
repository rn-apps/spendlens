const FORMAT = new Intl.DateTimeFormat('en-US', {
  year: 'numeric',
  month: 'short',
  day: 'numeric',
  timeZone: 'UTC',
});

/**
 * Formats an ISO calendar date (`YYYY-MM-DD`) as the same day in every time
 * zone. Throws `RangeError` for other text.
 */
export function formatDate(iso: string): string {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(iso)) {
    throw new RangeError(`Not an ISO date: ${iso}`);
  }
  // A date without a time parses as UTC midnight, and is formatted in UTC.
  return FORMAT.format(new Date(iso));
}

const MONTH = new Intl.DateTimeFormat('en-US', {
  year: 'numeric',
  month: 'short',
  timeZone: 'UTC',
});

/** Formats the month of an ISO calendar date, such as `Feb 2026`. */
export function formatMonth(iso: string): string {
  return MONTH.format(new Date(iso));
}
