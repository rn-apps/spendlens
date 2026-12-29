import {
  Component,
  computed,
  DestroyRef,
  effect,
  inject,
  linkedSignal,
  resource,
  signal,
  untracked,
} from '@angular/core';
import { DialogRef } from '@angular/cdk/dialog';
import { toSignal } from '@angular/core/rxjs-interop';
import { ActivatedRoute, Params, Router, RouterLink } from '@angular/router';
import { problemMessage } from '@rn-forge/ng/core';
import {
  RnfButton,
  RnfModals,
  RnfSegment,
  RnfSegmentedControl,
  RnfSelectionChip,
} from '@rn-forge/ng-tailwind';
import {
  listTransactions,
  Transaction,
  TransactionPage,
} from '../../api/client';
import { client } from '../../api/client/client.gen';
import { ReferenceData } from '../../core/reference-data';
import { formatDate } from '../../shared/date';
import { FilterState } from '../../shared/filter-state';
import { formatMinor } from '../../shared/money';
import { FilterBar, FilterOption } from '../../shared/ui/filter-bar';
import { LoadState } from '../../shared/ui/load-state';
import { PageHeader } from '../../shared/ui/page-header';
import { TransactionPanel, TransactionPanelData } from './transaction-panel';
import { ListQuery, listQuery, TYPES, wordsOf } from './transaction-query';

type Sort = 'date' | 'amount';

const SORTS: readonly RnfSegment<Sort>[] = [
  { value: 'date', label: 'Date' },
  { value: 'amount', label: 'Amount' },
];
const SEARCH_DELAY_MS = 300;

interface Chip {
  label: string;
  remove: Params;
}

/** Every transaction of the filter, kept in the URL, a page at a time. */
@Component({
  selector: 'app-transactions-page',
  imports: [
    FilterBar,
    LoadState,
    PageHeader,
    RnfButton,
    RnfSegmentedControl,
    RnfSelectionChip,
    RouterLink,
  ],
  templateUrl: './transactions-page.html',
})
export class TransactionsPage {
  private readonly filter = inject(FilterState);
  private readonly router = inject(Router);
  private readonly modals = inject(RnfModals);
  private readonly url = toSignal(inject(ActivatedRoute).queryParamMap, {
    requireSync: true,
  });
  protected readonly reference = inject(ReferenceData);
  protected readonly sorts = SORTS;
  protected readonly types = TYPES.map((value) => ({
    value,
    label: wordsOf(value),
  }));
  protected readonly formatDate = formatDate;
  protected readonly wordsOf = wordsOf;

  private readonly query = computed<ListQuery>(
    () => listQuery(this.filter.params(), this.url()),
    { equal: (a, b) => JSON.stringify(a) === JSON.stringify(b) },
  );

  protected readonly data = resource({
    params: () => this.query(),
    loader: async ({ params }) =>
      (await listTransactions({ query: params, throwOnError: true })).data,
  });

  /** The pages loaded so far, as one; starts over with each first page. */
  private readonly page = linkedSignal<TransactionPage | undefined>(() =>
    this.data.hasValue() ? this.data.value() : undefined,
  );

  protected readonly loadingMore = signal(false);
  /** Why the next page failed; forgotten when the filter changes. */
  protected readonly moreProblem = linkedSignal<ListQuery, string | null>({
    source: () => this.query(),
    computation: () => null,
  });

  protected readonly problem = computed(() => {
    const error = this.data.error();
    return error ? problemMessage(error) : null;
  });
  protected readonly empty = computed(() => this.page()?.items.length === 0);

  protected readonly view = computed(() => {
    const page = this.page();
    if (!page) return null;
    const count = page.totalCount;
    return {
      summary: `${count.toLocaleString('en-US')} ${
        count === 1 ? 'transaction' : 'transactions'
      }`,
      total: formatMinor(page.sumMinor, page.currency),
      more: page.nextPageToken !== null,
      rows: page.items.map((row) => ({
        ...row,
        name: row.merchantName ?? row.description,
        amount: formatMinor(row.matchingMinor, row.currency),
        // Only a split row can match by less than its amount.
        outOf:
          row.matchingMinor === row.amountMinor
            ? null
            : formatMinor(row.amountMinor, row.currency),
      })),
    };
  });

  protected readonly merchants = computed<FilterOption[]>(() => {
    const names = new Map(
      (this.page()?.items ?? []).flatMap((row) =>
        row.merchantId !== null && row.merchantName !== null
          ? [[row.merchantId, row.merchantName] as const]
          : [],
      ),
    );
    return [...names].map(([id, label]) => ({ id, label }));
  });

  protected readonly search = computed(() => this.url().get('q') ?? '');
  protected readonly uncategorized = computed(
    () => !!this.query().uncategorized,
  );
  protected readonly sort = computed<Sort>(() => this.query().sort ?? 'date');
  /** The type the list shows: `''` for all, `several` when more than one. */
  protected readonly type = computed(() => {
    const types = this.query().type ?? [];
    return types.length > 1 ? 'several' : (types[0] ?? '');
  });

  protected readonly chips = computed<Chip[]>(() => {
    const { type = [], status = [], uncategorized, ids } = this.query();
    const chips: Chip[] = [
      ...type.map((value) => ({
        label: `Type: ${wordsOf(value)}`,
        remove: { type: type.filter((other) => other !== value) },
      })),
      ...status.map((value) => ({
        label: `Status: ${wordsOf(value)}`,
        remove: { status: status.filter((other) => other !== value) },
      })),
    ];
    if (uncategorized) {
      chips.push({
        label: 'Uncategorized only',
        remove: { uncategorized: null },
      });
    }
    if (ids) {
      chips.push({
        label: `${ids.length} chosen ${ids.length === 1 ? 'row' : 'rows'}`,
        remove: { ids: null },
      });
    }
    return chips;
  });

  /** The download of every row of the filter, not only the loaded ones. */
  protected readonly exportUrl = computed(() =>
    client.buildUrl({
      url: '/v1/transactions/export.csv',
      query: { ...this.query() },
    }),
  );

  private timer?: ReturnType<typeof setTimeout>;
  private panel?: { id: number; ref: DialogRef<unknown, TransactionPanel> };

  constructor() {
    const id = computed(() => {
      const value = Number(this.url().get('tx'));
      return Number.isSafeInteger(value) && value > 0 ? value : null;
    });
    effect(() => {
      const wanted = id();
      untracked(() => this.showPanel(wanted));
    });
    inject(DestroyRef).onDestroy(() => {
      clearTimeout(this.timer);
      this.showPanel(null);
    });
  }

  protected show(changes: Params): void {
    void this.router.navigate([], {
      queryParams: changes,
      queryParamsHandling: 'merge',
      replaceUrl: true,
    });
  }

  protected searchFor(event: Event): void {
    const text = (event.target as HTMLInputElement).value;
    clearTimeout(this.timer);
    this.timer = setTimeout(
      () => this.show({ q: text || null }),
      SEARCH_DELAY_MS,
    );
  }

  protected showType(event: Event): void {
    const value = (event.target as HTMLSelectElement).value;
    this.show({ type: value || null });
  }

  protected showUncategorized(event: Event): void {
    const checked = (event.target as HTMLInputElement).checked;
    this.show({ uncategorized: checked || null });
  }

  protected showSort(sort: Sort): void {
    this.show({ sort: sort === 'date' ? null : sort });
  }

  protected open(id: number): void {
    void this.router.navigate([], {
      queryParams: { tx: id },
      queryParamsHandling: 'merge',
    });
  }

  protected async loadMore(): Promise<void> {
    const shown = this.page();
    const query = this.query();
    if (!shown?.nextPageToken) return;
    this.loadingMore.set(true);
    this.moreProblem.set(null);
    try {
      const { data } = await listTransactions({
        query: { ...query, pageToken: shown.nextPageToken },
        throwOnError: true,
      });
      // The filter may have changed while the page was on its way.
      if (query === this.query()) {
        this.page.update(
          (page) => page && { ...data, items: [...page.items, ...data.items] },
        );
      }
    } catch (error) {
      this.moreProblem.set(problemMessage(error));
    } finally {
      this.loadingMore.set(false);
    }
  }

  private saved(row: Transaction, reclassified: number): void {
    const wanted = this.query().tagId;
    const left = wanted && !row.tags.some((tag) => wanted.includes(tag.id));
    // Other rows changed category too, this one no longer belongs in the list,
    // or what a split row matches by is not in the answer; only the API knows
    // what the list and its total now are.
    if (reclassified || left || row.isSplit) {
      this.data.reload();
      return;
    }
    this.page.update(
      (page) =>
        page && {
          ...page,
          items: page.items.map((item) => (item.id === row.id ? row : item)),
        },
    );
  }

  /** Makes the open panel match the `tx` of the URL. */
  private showPanel(id: number | null): void {
    if (this.panel?.id === id) return;
    const previous = this.panel;
    this.panel = undefined;
    previous?.ref.close();
    if (id === null) return;
    const ref = this.modals.open<TransactionPanel, TransactionPanelData>(
      TransactionPanel,
      {
        size: 'drawer',
        data: {
          id,
          saved: (row, reclassified) => this.saved(row, reclassified),
          splitChanged: () => this.data.reload(),
        },
      },
    );
    this.panel = { id, ref };
    ref.closed.subscribe(() => {
      // Closed by the user rather than by the URL.
      if (this.panel?.ref !== ref) return;
      this.panel = undefined;
      this.show({ tx: null });
    });
  }
}
