/** How a figure moved since the previous period. */
export interface Change {
  text: string;
  rose: boolean;
}

/** `null` when there is no earlier figure to compare with, or it is zero. */
export function changeText(
  current: number,
  previous: number | undefined,
): Change | null {
  if (!previous) return null;
  const difference = current - previous;
  if (difference === 0) {
    return { text: 'The same as the previous period', rose: false };
  }
  const percent = Math.round((Math.abs(difference) / Math.abs(previous)) * 100);
  const word = difference < 0 ? 'less' : 'more';
  return {
    text: `${percent}% ${word} than the previous period`,
    rose: difference > 0,
  };
}
