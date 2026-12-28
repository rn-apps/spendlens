import { getBreakdown, getSummary, getTrend } from '../../api/client';
import { FilterParams } from '../../shared/filter-state';

export type SpendingDimension =
  'top_category' | 'category' | 'merchant' | 'person' | 'account';

export interface SpendingQuery extends FilterParams {
  dimension: SpendingDimension;
  measure: 'gross' | 'net';
}

/**
 * The ranked rows, the trend and the total of one view. `parent` names the
 * category whose subcategories are asked for.
 */
export async function loadSpending(
  query: SpendingQuery,
  parent: number | null,
) {
  const { dimension, measure, ...filter } = query;
  const [summary, breakdown, trend, parents] = await Promise.all([
    getSummary({ query: filter, throwOnError: true }),
    getBreakdown({ query, throwOnError: true }),
    getTrend({ query: { ...filter, dimension, measure }, throwOnError: true }),
    parent === null
      ? undefined
      : getBreakdown({
          query: { ...filter, measure, dimension: 'top_category' },
          throwOnError: true,
        }),
  ]);
  const { current, currency } = summary.data;
  return {
    currency,
    totalMinor:
      measure === 'net' ? current.netSpendMinor : current.grossSpendMinor,
    rows: breakdown.data.items,
    trend: trend.data.items,
    parentName: parents?.data.items.find((row) => row.key === parent)?.label,
  };
}
