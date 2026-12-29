import {
  getBreakdown,
  getChanges,
  getFees,
  getSummary,
  listTransactions,
} from '../../api/client';
import {
  COUNTED_STATUSES,
  GROSS_TYPES,
  monthRange,
  monthsOf,
} from '../../shared/drill-down';
import { FilterParams } from '../../shared/filter-state';

/** Everything the overview shows for one filter. */
export async function loadOverview(query: FilterParams) {
  const rank = async (dimension: 'top_category' | 'merchant' | 'month') =>
    (
      await getBreakdown({
        query: { ...query, dimension, measure: 'net' },
        throwOnError: true,
      })
    ).data.items;
  const [summary, changes, categories, merchants, byMonth, fees, largest] =
    await Promise.all([
      getSummary({ query, throwOnError: true }),
      getChanges({
        query: {
          ...query,
          dimension: 'top_category',
          measure: 'net',
          movers: 3,
        },
        throwOnError: true,
      }),
      rank('top_category'),
      rank('merchant'),
      rank('month'),
      getFees({ query, throwOnError: true }),
      listTransactions({
        query: {
          ...query,
          type: GROSS_TYPES,
          status: COUNTED_STATUSES,
          sort: 'amount',
          pageSize: 5,
        },
        throwOnError: true,
      }),
    ]);

  // An open end of the range is the first or last month with spend.
  const spent = byMonth.map((row) => String(row.key)).sort();
  const first = query.from ?? spent[0];
  const last = query.to ?? spent[spent.length - 1];
  // Only the summary has income, so each month is asked for on its own.
  const months = await Promise.all(
    (first && last ? monthsOf(first, last) : []).map(async (month) => {
      const { data } = await getSummary({
        query: { ...query, ...monthRange(month, query) },
        throwOnError: true,
      });
      return {
        month,
        netSpendMinor: data.current.netSpendMinor,
        incomeMinor: data.current.incomeMinor,
      };
    }),
  );

  return {
    currency: summary.data.currency,
    current: summary.data.current,
    previous: summary.data.previous,
    previousPeriod: summary.data.previousPeriod,
    changes: changes.data,
    categories: categories.slice(0, 8),
    merchants: merchants.slice(0, 8),
    months,
    fees: fees.data,
    largest: largest.data.items,
  };
}
