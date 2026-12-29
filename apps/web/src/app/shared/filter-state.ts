import {
  computed,
  inject,
  Injectable,
  InjectionToken,
  Signal,
} from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { NavigationEnd, Params, Router } from '@angular/router';
import { filter, map } from 'rxjs';

/** Returns the current date; its local calendar day is "today". */
export const TODAY = new InjectionToken<() => Date>('TODAY', {
  providedIn: 'root',
  factory: () => () => new Date(),
});

/** The preset periods, in the order they are offered. */
export const PERIODS = [
  'this-month',
  'last-month',
  '3m',
  '6m',
  '12m',
  'ytd',
  'all',
] as const;
export type PeriodKey = (typeof PERIODS)[number];
export type PeriodChoice = PeriodKey | 'custom';

export const DIMENSIONS = [
  'accountId',
  'personId',
  'categoryId',
  'merchantId',
  'tagId',
] as const;
export type Dimension = (typeof DIMENSIONS)[number];

/** What every analytics endpoint takes. An unset filter has no key. */
export interface FilterParams {
  from?: string;
  to?: string;
  accountId?: number[];
  personId?: number[];
  categoryId?: number[];
  merchantId?: number[];
  tagId?: number[];
}

/**
 * Parts of the filter to override. `period` and `from`/`to` replace each other;
 * an empty value or list removes that part.
 */
export interface FilterChanges extends FilterParams {
  period?: PeriodKey;
}

/** The period of the explorer and of every screen but the Overview. */
const DEFAULT_PERIOD: PeriodKey = '12m';
/** How many full months before this one each rolling preset starts. */
const MONTHS_BACK = { 'this-month': 0, '3m': 3, '6m': 6, '12m': 12 } as const;

/**
 * The global filter, kept in the router's query so that a link or a reload
 * restores the view. Changes replace the history entry.
 */
@Injectable({ providedIn: 'root' })
export class FilterState {
  private readonly router = inject(Router);
  private readonly today = inject(TODAY);

  private readonly url = toSignal(
    this.router.events.pipe(
      filter((event) => event instanceof NavigationEnd),
      map((event) => event.urlAfterRedirects),
    ),
    { initialValue: this.router.url },
  );

  /** The filter as the URL states it, without the values that are not valid. */
  private readonly query = computed<FilterChanges>(
    () => {
      const map = this.router.parseUrl(this.url()).queryParamMap;
      const period = PERIODS.find((key) => key === map.get('period'));
      const ids = DIMENSIONS.map((name) => [
        name,
        [...new Set(map.getAll(name).filter(isId).map(Number))],
      ]);
      return clean({
        period,
        from: period ? undefined : isoOrNothing(map.get('from')),
        to: period ? undefined : isoOrNothing(map.get('to')),
        ...Object.fromEntries(ids),
      });
    },
    { equal: sameJson },
  );

  /** The period of the current screen when the URL states none. */
  private readonly screenDefault = computed<PeriodKey>(() =>
    this.url().split(/[?#]/)[0] === '/overview' ? 'this-month' : DEFAULT_PERIOD,
  );

  /** The chosen preset, or `custom` for a `from` and `to` range. */
  readonly period: Signal<PeriodChoice> = computed(() => {
    const { period, from, to } = this.query();
    return period ?? (from || to ? 'custom' : this.screenDefault());
  });

  /** The filter as request parameters; changes only when they do. */
  readonly params: Signal<FilterParams> = computed(
    () => {
      const query = this.query();
      const choice = this.period();
      const range =
        choice === 'custom'
          ? { from: query.from, to: query.to }
          : this.range(choice);
      const ids = DIMENSIONS.map((name) => [name, query[name]]);
      return clean({ ...range, ...(Object.fromEntries(ids) as FilterParams) });
    },
    { equal: sameJson },
  );

  setPeriod(choice: PeriodChoice): void {
    if (choice !== 'custom') {
      this.navigate({ period: choice });
      return;
    }
    // A custom range starts from the dates in effect, or the default ones.
    const { from, to } = this.params();
    const fallback = this.range(this.screenDefault());
    this.navigate({ from: from ?? fallback.from, to: to ?? fallback.to });
  }

  /** Sets a custom range; an empty string leaves that end open. */
  setRange(from: string, to: string): void {
    this.navigate({ from, to });
  }

  setIds(dimension: Dimension, ids: number[]): void {
    this.navigate({ [dimension]: ids });
  }

  /** Removes every filter but the period. */
  clear(): void {
    this.navigate({
      accountId: [],
      personId: [],
      categoryId: [],
      merchantId: [],
      tagId: [],
    });
  }

  /**
   * The query params for a link to `/transactions` that keeps the current
   * filter, with `extra` overriding parts of it.
   */
  linkTo(extra: FilterChanges): Params {
    const next = this.merge(extra);
    // The explorer has its own default, so any other period is stated.
    if (!next.period && !next.from && !next.to) {
      next.period = this.screenDefault();
    }
    if (next.period === DEFAULT_PERIOD) delete next.period;
    return { ...next };
  }

  /** The URL's filter with `extra` overriding parts of it. */
  private merge(extra: FilterChanges): FilterChanges {
    const next: FilterChanges = { ...this.query(), ...extra };
    if (extra.period) {
      delete next.from;
      delete next.to;
    } else if ('from' in extra || 'to' in extra) {
      delete next.period;
    }
    return clean(next);
  }

  private navigate(changes: FilterChanges): void {
    // `null` removes a key when merging, so unrelated query params survive.
    const none = Object.fromEntries(
      ['period', 'from', 'to', ...DIMENSIONS].map((key) => [key, null]),
    );
    const next = this.merge(changes);
    if (next.period === this.screenDefault()) delete next.period;
    void this.router.navigate([], {
      queryParams: { ...none, ...next },
      queryParamsHandling: 'merge',
      replaceUrl: true,
    });
  }

  private range(period: PeriodKey): { from?: string; to?: string } {
    if (period === 'all') return {};
    const today = this.today();
    const year = today.getFullYear();
    const month = today.getMonth();
    if (period === 'last-month') {
      return {
        from: iso(new Date(year, month - 1, 1)),
        // Day 0 is the last day of the month before.
        to: iso(new Date(year, month, 0)),
      };
    }
    const start =
      period === 'ytd'
        ? new Date(year, 0, 1)
        : new Date(year, month - MONTHS_BACK[period], 1);
    return { from: iso(start), to: iso(today) };
  }
}

function iso(date: Date): string {
  const two = (value: number) => String(value).padStart(2, '0');
  return `${date.getFullYear()}-${two(date.getMonth() + 1)}-${two(date.getDate())}`;
}

function isoOrNothing(text: string | null): string | undefined {
  if (!text || !/^\d{4}-\d{2}-\d{2}$/.test(text)) return undefined;
  // Parsing rolls 30 February over to March, so compare the text back.
  const date = new Date(text);
  return !Number.isNaN(date.getTime()) && date.toISOString().startsWith(text)
    ? text
    : undefined;
}

function isId(text: string): boolean {
  return /^[1-9]\d*$/.test(text);
}

/** Drops the keys that are unset: `undefined`, an empty string or list. */
function clean<T extends object>(value: T): T {
  return Object.fromEntries(
    Object.entries(value).filter(
      ([, entry]) => entry !== undefined && entry.length !== 0,
    ),
  ) as T;
}

function sameJson(a: unknown, b: unknown): boolean {
  return JSON.stringify(a) === JSON.stringify(b);
}
