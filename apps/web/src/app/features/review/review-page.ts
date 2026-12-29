import {
  afterRenderEffect,
  Component,
  computed,
  ElementRef,
  inject,
  input,
  linkedSignal,
  resource,
  signal,
  untracked,
  viewChild,
} from '@angular/core';
import { ActivatedRoute, Params, Router, RouterLink } from '@angular/router';
import { problemMessage } from '@rn-forge/ng/core';
import {
  RnfButton,
  RnfConfirm,
  RnfTab,
  RnfTabContent,
  RnfTabList,
  RnfTabPanel,
  RnfTabs,
  RnfToasts,
} from '@rn-forge/ng-tailwind';
import {
  acceptTransaction,
  discardTransaction,
  getReview,
  resolveException,
  Review,
  ReviewItem,
  Transaction,
  updateTransaction,
} from '../../api/client';
import { ReferenceData } from '../../core/reference-data';
import { formatDate } from '../../shared/date';
import { DrillDown, transactionsQuery } from '../../shared/drill-down';
import { FilterState } from '../../shared/filter-state';
import { formatMinor } from '../../shared/money';
import { REVIEW_KINDS, ReviewCount } from '../../shared/review-count';
import { CategoryPicker } from '../../shared/ui/category-picker';
import { LoadState } from '../../shared/ui/load-state';
import { PageHeader } from '../../shared/ui/page-header';

type Kind = ReviewItem['kind'];

/** The transaction types the API counts as having no category. */
const CLASSIFIABLE = [
  'purchase',
  'refund',
  'fee',
  'interest',
  'cash_advance',
  'income',
];
/** Items asked for at first, and by `Show more`, which is the API's limit. */
const FIRST = 50;
const MOST = 200;
/** How far around a held row's date `Compare` looks. */
const COMPARE_DAYS = 3;

interface Loaded {
  kind: Kind;
  review: Review;
}

/** The items that need a person, by kind, each resolved in place. */
@Component({
  selector: 'app-review-page',
  imports: [
    CategoryPicker,
    LoadState,
    PageHeader,
    RnfButton,
    RnfTab,
    RnfTabContent,
    RnfTabList,
    RnfTabPanel,
    RnfTabs,
    RouterLink,
  ],
  templateUrl: './review-page.html',
})
export class ReviewPage {
  private readonly filter = inject(FilterState);
  private readonly toasts = inject(RnfToasts);
  private readonly confirm = inject(RnfConfirm);
  private readonly count = inject(ReviewCount);
  private readonly host = inject<ElementRef<HTMLElement>>(ElementRef);
  private readonly content = viewChild<ElementRef<HTMLElement>>('content');
  private readonly router = inject(Router);
  private readonly route = inject(ActivatedRoute);
  protected readonly reference = inject(ReferenceData);

  /** From the query: the tab to show. */
  readonly kind = input<string>();
  /** The chosen tab; `null` when the URL names none. */
  private readonly chosen = computed<Kind | null>(
    () =>
      REVIEW_KINDS.find(({ value }) => value === this.kind())?.value ?? null,
  );
  private readonly limit = linkedSignal({
    source: this.chosen,
    computation: () => FIRST,
  });
  /** The kind shown when none was chosen, which a reload keeps. */
  private first: Kind | null = null;

  protected readonly data = resource({
    params: () => ({ kind: this.chosen(), limit: this.limit() }),
    loader: async ({ params }): Promise<Loaded> => {
      const ask = async (kind: Kind) =>
        (
          await getReview({
            query: { kind, limit: params.limit },
            throwOnError: true,
          })
        ).data;
      let kind = params.kind ?? this.first ?? 'unclassified';
      let review = await ask(kind);
      if (!params.kind && !this.first && !review.counts[kind]) {
        const other = REVIEW_KINDS.find(({ value }) => review.counts[value]);
        if (other) {
          kind = other.value;
          review = await ask(kind);
        }
      }
      // A chosen kind is forgotten, so the plain link starts anew.
      this.first = params.kind ? null : kind;
      return { kind, review };
    },
  });

  /** The last answer, kept while another kind or a longer list is loading. */
  private readonly loaded = linkedSignal<
    Loaded | undefined,
    Loaded | undefined
  >({
    source: () => (this.data.hasValue() ? this.data.value() : undefined),
    computation: (value, previous) => value ?? previous?.value,
  });

  protected readonly shownKind = computed(
    () => this.chosen() ?? this.loaded()?.kind ?? 'unclassified',
  );
  protected readonly loading = computed(
    () => !this.loaded() && this.data.isLoading(),
  );
  protected readonly problem = computed(() => {
    const error = this.data.error();
    return error ? problemMessage(error) : null;
  });
  protected readonly empty = computed(() => {
    const loaded = this.loaded();
    return (
      !!loaded && Object.values(loaded.review.counts).every((count) => !count)
    );
  });

  protected readonly tabs = computed(() =>
    REVIEW_KINDS.map((kind) => ({
      ...kind,
      count: this.loaded()?.review.counts[kind.value] ?? 0,
    })),
  );

  /** The shown kind's items, or `null` while they are on their way. */
  protected readonly view = computed(() => {
    const loaded = this.loaded();
    if (!loaded || loaded.kind !== this.shownKind()) return null;
    const { kind, review } = loaded;
    const total = review.counts[kind] ?? 0;
    return {
      items: review.items.map((item) => this.itemView(item, review.currency)),
      more: total > review.items.length && review.items.length < MOST,
      capped: total > review.items.length && review.items.length >= MOST,
    };
  });

  /** The key of the item whose category picker is open. */
  protected readonly picking = linkedSignal<Kind | null, string | null>({
    source: this.chosen,
    computation: () => null,
  });
  protected readonly categoryId = signal<number | null>(null);
  protected readonly onlyOne = signal(false);
  protected readonly notes = signal<Record<string, string>>({});
  /** The key of the item an action is running on. */
  protected readonly busy = signal<string | null>(null);
  protected readonly failed = linkedSignal<
    Kind | null,
    { key: string; message: string } | null
  >({ source: this.chosen, computation: () => null });
  /** Where to put the focus once the list has been loaded again. */
  private readonly focusAt = signal<number | null>(null);

  constructor() {
    afterRenderEffect(() => {
      const at = this.focusAt();
      if (at === null || this.data.isLoading()) return;
      untracked(() => {
        const items =
          this.host.nativeElement.querySelectorAll<HTMLElement>('[data-item]');
        const next = items[Math.min(at, items.length - 1)];
        (next ?? this.content()?.nativeElement)?.focus();
        this.focusAt.set(null);
      });
    });
  }

  protected choose(value: string): void {
    const kind = REVIEW_KINDS.find((entry) => entry.value === value)?.value;
    if (!kind || kind === this.shownKind()) return;
    void this.router.navigate([], {
      relativeTo: this.route,
      queryParams: { kind },
      queryParamsHandling: 'merge',
      replaceUrl: true,
    });
  }

  protected showMore(): void {
    this.limit.set(MOST);
  }

  protected togglePicker(key: string): void {
    this.categoryId.set(null);
    this.onlyOne.set(false);
    this.picking.update((open) => (open === key ? null : key));
  }

  protected tick(event: Event): void {
    this.onlyOne.set((event.target as HTMLInputElement).checked);
  }

  protected write(key: string, event: Event): void {
    const text = (event.target as HTMLTextAreaElement).value;
    this.notes.update((notes) => ({ ...notes, [key]: text }));
  }

  protected save(index: number, key: string, row: Transaction): Promise<void> {
    const categoryId = this.categoryId();
    if (categoryId === null) return Promise.resolve();
    const applyTo =
      this.onlyOne() || row.merchantId === null ? 'transaction' : 'merchant';
    return this.act(index, key, async () => {
      const { data } = await updateTransaction({
        path: { transaction_id: row.id },
        body: { categoryId, applyTo },
        throwOnError: true,
      });
      const others = data.reclassified;
      return others
        ? `Saved. ${others} other ${others === 1 ? 'row' : 'rows'} changed category.`
        : 'Saved.';
    });
  }

  protected keep(index: number, key: string, id: number): Promise<void> {
    return this.act(index, key, async () => {
      await acceptTransaction({
        path: { transaction_id: id },
        throwOnError: true,
      });
      return 'Kept.';
    });
  }

  protected async remove(
    index: number,
    key: string,
    id: number,
  ): Promise<void> {
    const sure = await this.confirm.ask({
      title: 'Remove this transaction?',
      message: 'It is deleted as a duplicate. This cannot be undone.',
      confirmLabel: 'Remove',
      cancelLabel: 'Cancel',
      tone: 'danger',
    });
    if (!sure) return;
    await this.act(index, key, async () => {
      await discardTransaction({
        path: { transaction_id: id },
        throwOnError: true,
      });
      return 'Removed.';
    });
  }

  protected resolve(index: number, key: string, id: number): Promise<void> {
    const note = (this.notes()[key] ?? '').trim();
    return this.act(index, key, async () => {
      await resolveException({
        path: { exception_id: id },
        body: { note },
        throwOnError: true,
      });
      return 'Difference accepted.';
    });
  }

  /** Runs one action, then loads the list and the counts again. */
  private async act(
    index: number,
    key: string,
    run: () => Promise<string>,
  ): Promise<void> {
    this.busy.set(key);
    this.failed.set(null);
    try {
      this.toasts.show({ message: await run() });
      this.picking.set(null);
      this.data.reload();
      this.focusAt.set(index);
      void this.count.refresh();
    } catch (error) {
      this.failed.set({ key, message: problemMessage(error) });
    } finally {
      this.busy.set(null);
    }
  }

  private itemView(item: ReviewItem, currency: string) {
    const format = (minor: number) => formatMinor(minor, currency);
    const rows = item.transactions.map((row) => ({
      id: row.id,
      date: formatDate(row.date),
      account: row.accountName,
      description: row.description,
      amount: formatMinor(row.amountMinor, row.currency),
      query: {
        ...this.only({ ids: [row.id] }),
        // A transfer is resolved by changing the type, in the row's panel.
        ...(item.kind !== 'unclassified' &&
          item.kind !== 'import_collision' && { tx: row.id }),
      } as Params,
    }));
    const row = item.transactions[0];
    const exception = item.exception;
    return {
      key: item.key,
      kind: item.kind,
      reason: item.reason.charAt(0).toUpperCase() + item.reason.slice(1),
      row,
      rows,
      group:
        item.kind === 'unclassified'
          ? {
              name: item.merchantName ?? 'No merchant',
              count: item.rowCount ?? 0,
              total: format(item.totalMinor ?? 0),
              merchant: item.merchantId !== null,
              // The API cannot filter to the rows that have no merchant.
              query:
                item.merchantId === null
                  ? null
                  : this.only({
                      merchantId: [item.merchantId],
                      uncategorized: true,
                      type: CLASSIFIABLE,
                    }),
            }
          : null,
      pair:
        item.transactions.length > 1
          ? this.only({ ids: item.transactions.map((each) => each.id) })
          : null,
      compare:
        item.kind === 'import_collision' && row
          ? this.only({
              accountId: [row.accountId],
              from: daysFrom(row.date, -COMPARE_DAYS),
              to: daysFrom(row.date, COMPARE_DAYS),
            })
          : null,
      exception: exception && {
        id: exception.id,
        account: exception.accountName,
        term: termName(exception.term),
        period: `${formatDate(exception.periodStart)} to ${formatDate(exception.periodEnd)}`,
        expected: format(exception.expectedMinor),
        actual: format(exception.actualMinor),
        difference: formatMinor(
          exception.actualMinor - exception.expectedMinor,
          currency,
          { sign: 'always' },
        ),
        query: transactionsQuery(this.filter, {
          from: exception.periodStart,
          to: exception.periodEnd,
          accountId: [exception.accountId],
          personId: [],
          categoryId: [],
          merchantId: [],
          tagId: [],
        }),
      },
    };
  }

  /** The link to exactly the rows of `drill`, of any status. */
  private only(drill: DrillDown): Params {
    return transactionsQuery(this.filter, {
      ...('from' in drill ? {} : { period: 'all' as const }),
      accountId: [],
      personId: [],
      categoryId: [],
      merchantId: [],
      tagId: [],
      status: [],
      ...drill,
    });
  }
}

/** The ISO date `days` after `iso`. */
function daysFrom(iso: string, days: number): string {
  const date = new Date(iso);
  date.setUTCDate(date.getUTCDate() + days);
  return date.toISOString().slice(0, 10);
}

function termName(term: string): string {
  if (term === 'equation') return 'Balance equation';
  const words = term.replace(/_/g, ' ');
  return words.charAt(0).toUpperCase() + words.slice(1);
}
