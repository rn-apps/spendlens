import { ParamMap } from '@angular/router';
import { FilterParams } from '../../shared/filter-state';

/** What `/v1/transactions` takes beyond the global filter. */
export interface ListQuery extends FilterParams {
  q?: string;
  type?: string[];
  status?: string[];
  uncategorized?: boolean;
  ids?: number[];
  sort?: 'amount';
}

/**
 * The global filter with what the URL adds for a list of transactions. An unset
 * part has no key; without a `status` every status is listed.
 */
export function listQuery(filter: FilterParams, url: ParamMap): ListQuery {
  const q = url.get('q')?.trim();
  const type = url.getAll('type');
  const status = url.getAll('status');
  const ids = url.getAll('ids').map(Number).filter(Number.isSafeInteger);
  return {
    ...filter,
    ...(q && { q }),
    ...(type.length && { type }),
    ...(status.length && { status }),
    ...(url.get('uncategorized') === 'true' && { uncategorized: true }),
    ...(ids.length && { ids }),
    ...(url.get('sort') === 'amount' && { sort: 'amount' as const }),
  };
}

export const TYPES = [
  'purchase',
  'refund',
  'fee',
  'interest',
  'cash_advance',
  'card_payment',
  'transfer',
  'income',
  'adjustment',
  'other',
] as const;
export type TransactionType = (typeof TYPES)[number];

/** `cash_advance` as `Cash advance`. */
export function wordsOf(code: string): string {
  const words = code.replace(/_/g, ' ');
  return words.charAt(0).toUpperCase() + words.slice(1);
}
