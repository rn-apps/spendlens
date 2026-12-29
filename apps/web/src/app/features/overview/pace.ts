import { Pace } from '../../api/client';
import { ChartCategory, ChartSeries } from '../../shared/ui/chart';

export interface PaceChart {
  /** The days, counted from 1, up to the longer series. */
  categories: ChartCategory[];
  series: ChartSeries[];
  /** The chart's text alternative. */
  label: string;
}

/**
 * The period's cumulative spend against the previous one's, each from its own
 * first day; `null` when there is nothing to draw.
 */
export function paceChart(
  { current, previous }: Pace,
  format: (minor: number) => string,
): PaceChart | null {
  const days = current.length;
  if (!days) return null;
  const lines = [
    { key: 'current', label: 'This period', points: current },
    ...(previous?.length
      ? [{ key: 'previous', label: 'Previous period', points: previous }]
      : []),
  ];
  let label = `Spend pace: ${format(current[days - 1].amountMinor)} by day ${days}`;
  if (previous?.length) {
    const last = Math.min(days, previous.length);
    const by =
      last === days ? 'the same day' : `its last day, day ${previous.length}`;
    label += `, against ${format(previous[last - 1].amountMinor)} in the previous period by ${by}`;
  }
  return {
    categories: Array.from(
      { length: Math.max(...lines.map((line) => line.points.length)) },
      (_, i) => ({ key: String(i), label: `Day ${i + 1}` }),
    ),
    series: lines.map(({ key, label, points }) => ({
      key,
      label,
      values: points.map((point) => point.amountMinor),
    })),
    label: `${label}.`,
  };
}
