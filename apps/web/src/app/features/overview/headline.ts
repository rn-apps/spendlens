import { Period } from '../../api/client';
import { formatDate } from '../../shared/date';

export interface HeadlineFacts {
  /** Net spend of the period and of the previous one. */
  current: number;
  previous: number | null;
  previousPeriod: Period | null;
  /** The category that moved the most. */
  mover?: { label: string; differenceMinor: number | null };
}

/** One sentence or two: how much was spent, and how that compares. */
export function headline(
  { current, previous, previousPeriod, mover }: HeadlineFacts,
  format: (minor: number) => string,
): string {
  const total = `Net spend is ${format(current)}`;
  if (previous === null || !previousPeriod) return `${total}.`;
  const from = formatDate(previousPeriod.from);
  const to = formatDate(previousPeriod.to);
  const dates = from === to ? from : `${from} – ${to}`;
  if (previous === 0) return `${total}. Nothing was spent in ${dates}.`;

  const difference = current - previous;
  // Under 1% of the previous total, compared before any rounding.
  if (Math.abs(difference) * 100 < Math.abs(previous)) {
    return `${total}, about the same as in ${dates}.`;
  }
  const percent = Math.round((Math.abs(difference) / Math.abs(previous)) * 100);
  const word = difference < 0 ? 'less' : 'more';
  const sentence = `${total}, ${percent}% ${word} than in ${dates}.`;

  const moved = mover?.differenceMinor ?? 0;
  const drove =
    Math.sign(moved) === Math.sign(difference) &&
    Math.abs(moved) * 2 >= Math.abs(difference);
  return mover && drove
    ? `${sentence} Most of the change is ${mover.label}.`
    : sentence;
}
