import { Component, computed, inject, input, resource } from '@angular/core';
import { Params, Router, RouterLink } from '@angular/router';
import { problemMessage } from '@rn-forge/ng/core';
import { RnfSegment, RnfSegmentedControl } from '@rn-forge/ng-tailwind';
import { ReferenceData } from '../../core/reference-data';
import { formatMonth } from '../../shared/date';
import {
  GROSS_TYPES,
  keyFilter,
  KeyDimension,
  monthRange,
  NET_TYPES,
  transactionsQuery,
} from '../../shared/drill-down';
import { FilterState } from '../../shared/filter-state';
import { formatMinor } from '../../shared/money';
import { Chart, ChartDatum } from '../../shared/ui/chart';
import { FilterBar } from '../../shared/ui/filter-bar';
import { LoadState } from '../../shared/ui/load-state';
import { PageHeader } from '../../shared/ui/page-header';
import { loadSpending, SpendingQuery } from './spending-data';

type Measure = SpendingQuery['measure'];

const DIMENSIONS: readonly RnfSegment<KeyDimension>[] = [
  { value: 'category', label: 'Category' },
  { value: 'merchant', label: 'Merchant' },
  { value: 'person', label: 'Person' },
  { value: 'account', label: 'Account' },
];
const MEASURES: readonly RnfSegment<Measure>[] = [
  { value: 'net', label: 'Net' },
  { value: 'gross', label: 'Gross' },
];
/** How many keys the trend draws on their own; the rest are `Other`. */
const STACKED = 9;

@Component({
  selector: 'app-spending-page',
  imports: [
    Chart,
    FilterBar,
    LoadState,
    PageHeader,
    RnfSegmentedControl,
    RouterLink,
  ],
  templateUrl: './spending-page.html',
})
export class SpendingPage {
  /** From the query: the dimension, the measure and the category opened. */
  readonly by = input<string>();
  readonly measure = input<string>();
  readonly within = input<string>();

  private readonly filter = inject(FilterState);
  private readonly router = inject(Router);
  protected readonly reference = inject(ReferenceData);
  protected readonly dimensions = DIMENSIONS;
  protected readonly measures = MEASURES;

  protected readonly dimension = computed<KeyDimension>(
    () => DIMENSIONS.find((d) => d.value === this.by())?.value ?? 'category',
  );
  protected readonly chosenMeasure = computed<Measure>(() =>
    this.measure() === 'gross' ? 'gross' : 'net',
  );
  protected readonly parent = computed(() => {
    const id = Number(this.within());
    return this.dimension() === 'category' && Number.isSafeInteger(id) && id > 0
      ? id
      : null;
  });

  /** The global filter, narrowed to the opened category. */
  private readonly scope = computed(() => {
    const params = this.filter.params();
    const parent = this.parent();
    return parent === null
      ? params
      : { ...params, ...keyFilter('category', parent, params) };
  });

  protected readonly data = resource({
    params: () => {
      const dimension = this.dimension();
      const parent = this.parent();
      return {
        parent,
        query: {
          ...this.scope(),
          measure: this.chosenMeasure(),
          dimension:
            dimension === 'category' && parent === null
              ? ('top_category' as const)
              : dimension,
        },
      };
    },
    loader: ({ params }) => loadSpending(params.query, params.parent),
  });

  private readonly loaded = computed(() =>
    this.data.hasValue() ? this.data.value() : undefined,
  );

  protected readonly problem = computed(() => {
    const error = this.data.error();
    return error ? problemMessage(error) : null;
  });
  protected readonly empty = computed(() => this.loaded()?.rows.length === 0);

  protected readonly format = computed(() => {
    const currency = this.loaded()?.currency ?? 'USD';
    return (minor: number) => formatMinor(minor, currency);
  });

  protected readonly view = computed(() => {
    const data = this.loaded();
    if (!data) return null;
    const format = this.format();
    const dimension = this.dimension();
    const parent = this.parent();
    const type = this.chosenMeasure() === 'net' ? NET_TYPES : GROSS_TYPES;

    const rows = data.rows.map((row) => {
      const key = row.key as number | null;
      // Spend filed on the parent itself, beside its subcategories: the
      // parent's filter would list those too.
      const own = key !== null && key === parent && data.rows.length > 1;
      // A subcategory is narrower than the opened parent, so it replaces it.
      const drill = own
        ? null
        : parent !== null && key !== null
          ? { categoryId: [key] }
          : keyFilter(dimension, key, this.scope());
      return {
        id: `k${key}`,
        key,
        label: own ? `${row.label} (no subcategory)` : row.label,
        amount: format(row.amountMinor),
        share:
          data.totalMinor > 0
            ? `${Math.round((row.amountMinor / data.totalMinor) * 100)}%`
            : '—',
        opens: dimension === 'category' && parent === null && key !== null,
        drill: drill && { ...drill, type },
        query: drill && transactionsQuery(this.filter, { ...drill, type }),
      };
    });

    const amounts = new Map(
      data.trend.map((row) => [`${row.month} k${row.key}`, row.amountMinor]),
    );
    const months = [...new Set(data.trend.map((row) => row.month))].sort();
    const valuesOf = (id: string) =>
      months.map((month) => amounts.get(`${month} ${id}`) ?? 0);
    const series = rows.slice(0, STACKED).map((row) => ({
      key: row.id,
      label: row.label,
      values: valuesOf(row.id),
    }));
    const rest = rows.slice(STACKED).map((row) => valuesOf(row.id));
    if (rest.length) {
      // The API has no `Other`; this grouping of its amounts is for drawing.
      series.push({
        key: 'other',
        label: 'Other',
        values: months.map((_, i) =>
          rest.reduce((sum, values) => sum + values[i], 0),
        ),
      });
    }

    const query = (month: string, id: string): Params | null => {
      const drill = rows.find((row) => row.id === id)?.drill;
      return drill
        ? transactionsQuery(this.filter, {
            ...drill,
            ...monthRange(month, this.filter.params()),
          })
        : null;
    };

    return {
      rows,
      series,
      months: months.map((month) => ({
        key: month,
        label: formatMonth(month),
      })),
      cells: months.map((month, i) => ({
        key: month,
        label: formatMonth(month),
        values: series.map((item) => ({
          key: item.key,
          amount: format(item.values[i]),
          query: item.values[i] ? query(month, item.key) : null,
        })),
      })),
      query,
    };
  });

  protected readonly parentName = computed(
    () => this.loaded()?.parentName ?? 'this category',
  );

  protected show(changes: Params): void {
    void this.router.navigate([], {
      queryParams: changes,
      queryParamsHandling: 'merge',
    });
  }

  protected showDimension(dimension: KeyDimension): void {
    this.show({
      by: dimension === 'category' ? null : dimension,
      within: null,
    });
  }

  protected showMeasure(measure: Measure): void {
    this.show({ measure: measure === 'net' ? null : measure });
  }

  protected open(datum: ChartDatum): void {
    const query = this.view()?.query(datum.categoryKey, datum.seriesKey);
    if (query) {
      void this.router.navigate(['/transactions'], { queryParams: query });
    }
  }
}
