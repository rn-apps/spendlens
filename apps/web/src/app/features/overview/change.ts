import { CardChange } from '../../shared/ui/kpi-card';

/**
 * How a figure moved since the previous period; `undefined` without one.
 * `rose` says that it went up.
 */
export function changeText(
  current: number,
  previous: number | undefined,
): CardChange | undefined {
  if (previous === undefined) return undefined;
  if (previous === 0) return { text: 'none before', rose: false };
  const difference = current - previous;
  if (difference === 0) return { text: 'no change', rose: false };
  const percent = Math.round((Math.abs(difference) / Math.abs(previous)) * 100);
  const rose = difference > 0;
  return {
    arrow: rose ? '↑' : '↓',
    text: percent === 0 ? '<1%' : `${percent}%`,
    spoken: `${rose ? 'more' : 'less'} than the previous period`,
    rose,
  };
}
