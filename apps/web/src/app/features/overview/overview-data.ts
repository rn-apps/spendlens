import {
  getBreakdown,
  getChanges,
  getFees,
  getMonthly,
  getPace,
  getSummary,
  listTransactions,
} from '../../api/client';
import { COUNTED_STATUSES, GROSS_TYPES } from '../../shared/drill-down';
import { FilterParams } from '../../shared/filter-state';

/** Everything the overview shows for one filter. */
export async function loadOverview(query: FilterParams) {
  const [summary, changes, merchants, fees, largest, pace, monthly] =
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
      getBreakdown({
        query: { ...query, dimension: 'merchant', measure: 'net' },
        throwOnError: true,
      }),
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
      getPace({ query, throwOnError: true }),
      getMonthly({ query, throwOnError: true }),
    ]);

  return {
    currency: summary.data.currency,
    current: summary.data.current,
    previous: summary.data.previous,
    previousPeriod: summary.data.previousPeriod,
    changes: changes.data,
    merchants: merchants.data.items.slice(0, 8),
    fees: fees.data,
    largest: largest.data.items,
    pace: pace.data,
    months: monthly.data.items,
  };
}
