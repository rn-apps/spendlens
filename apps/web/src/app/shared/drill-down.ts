import { Params } from '@angular/router';
import { FilterChanges, FilterParams, FilterState } from './filter-state';

/** The transaction types of gross spend. */
export const GROSS_TYPES = ['purchase', 'fee', 'interest', 'cash_advance'];
/** The transaction types of net spend. */
export const NET_TYPES = [...GROSS_TYPES, 'refund'];
/** The statuses every metric counts; a row in review is in none. */
export const COUNTED_STATUSES = ['unassigned', 'posted'];

export type KeyDimension = 'category' | 'merchant' | 'person' | 'account';

/** The filter of a list of transactions, beyond the global one. */
export interface DrillDown extends FilterChanges {
  type?: string[];
  status?: string[];
  uncategorized?: boolean;
  ids?: number[];
}

/**
 * The query params of `/transactions` for the current filter narrowed by
 * `drill`. Only counted statuses are listed unless `status` says otherwise.
 */
export function transactionsQuery(
  filter: FilterState,
  drill: DrillDown = {},
): Params {
  const {
    type,
    status = COUNTED_STATUSES,
    uncategorized,
    ids,
    ...changes
  } = drill;
  return {
    ...filter.linkTo(changes),
    ...(type && { type }),
    status,
    ...(uncategorized && { uncategorized }),
    ...(ids && { ids }),
  };
}

/** The query of the counted rows with `ids`, whatever the global filter. */
export function idsQuery(filter: FilterState, ids: number[]): Params {
  return transactionsQuery(filter, {
    ids,
    period: 'all',
    accountId: [],
    personId: [],
    categoryId: [],
    merchantId: [],
    tagId: [],
  });
}

/**
 * The filter for one key of a breakdown, or `null` when the API cannot filter
 * to it, as for rows with no merchant.
 */
export function keyFilter(
  dimension: KeyDimension,
  key: number | null,
  current: FilterParams,
): DrillDown | null {
  if (dimension === 'category') {
    if (key === null) return { categoryId: [], uncategorized: true };
    // Filtered categories that are not this one are subcategories of it, and
    // narrower: replacing them would list more than the figure counts.
    const set = current.categoryId ?? [];
    return { categoryId: set.length && !set.includes(key) ? set : [key] };
  }
  return key === null ? null : { [`${dimension}Id`]: [key] };
}

/** The days of the month starting on `month` that are inside the filter. */
export function monthRange(
  month: string,
  { from, to }: FilterParams,
): { from: string; to: string } {
  const [year, number] = month.split('-').map(Number);
  // Day 0 of the next month is the last day of this one.
  const end = new Date(Date.UTC(year, number, 0)).toISOString().slice(0, 10);
  return {
    from: from && from > month ? from : month,
    to: to && to < end ? to : end,
  };
}
