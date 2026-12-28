import { DIALOG_DATA, DialogRef } from '@angular/cdk/dialog';
import {
  Component,
  computed,
  inject,
  linkedSignal,
  resource,
  signal,
} from '@angular/core';
import { Params, RouterLink } from '@angular/router';
import { problemMessage } from '@rn-forge/ng/core';
import {
  RnfButton,
  RnfModal,
  RnfModalActions,
  RnfModalTitle,
  RnfToasts,
} from '@rn-forge/ng-tailwind';
import {
  AuditEvent,
  getTransaction,
  Transaction,
  TransactionPatch,
  updateTransaction,
} from '../../api/client';
import { ReferenceData } from '../../core/reference-data';
import { formatDate } from '../../shared/date';
import { transactionsQuery } from '../../shared/drill-down';
import { FilterState } from '../../shared/filter-state';
import { formatMinor } from '../../shared/money';
import { LoadState } from '../../shared/ui/load-state';
import { TransactionType, TYPES, wordsOf } from './transaction-query';

export interface TransactionPanelData {
  id: number;
  /** Told of each save: the row as it now is, and how many others changed. */
  saved: (row: Transaction, reclassified: number) => void;
}

/** One transaction: change its category, type or note, and see its source. */
@Component({
  selector: 'app-transaction-panel',
  imports: [
    LoadState,
    RnfButton,
    RnfModal,
    RnfModalActions,
    RnfModalTitle,
    RouterLink,
  ],
  templateUrl: './transaction-panel.html',
})
export class TransactionPanel {
  private readonly input = inject<TransactionPanelData>(DIALOG_DATA);
  private readonly dialog = inject(DialogRef);
  private readonly toasts = inject(RnfToasts);
  private readonly filter = inject(FilterState);
  private readonly reference = inject(ReferenceData);
  protected readonly types = TYPES.map((value) => ({
    value,
    label: wordsOf(value),
  }));

  protected readonly data = resource({
    loader: async () =>
      (
        await getTransaction({
          path: { transaction_id: this.input.id },
          throwOnError: true,
        })
      ).data,
  });

  private readonly detail = computed(() =>
    this.data.hasValue() ? this.data.value() : undefined,
  );
  private readonly row = computed(() => this.detail()?.transaction);

  protected readonly problem = computed(() => {
    const error = this.data.error();
    return error ? problemMessage(error) : null;
  });

  // The form starts from the row, and again from each reload of it.
  protected readonly categoryId = linkedSignal(
    () => this.row()?.categoryId ?? null,
  );
  protected readonly categoryName = computed(
    () =>
      this.reference
        .categories()
        .find((option) => option.id === this.categoryId())?.label,
  );
  protected readonly type = linkedSignal(
    () => this.row()?.transactionType ?? '',
  );
  protected readonly note = linkedSignal(() => this.row()?.note ?? '');
  protected readonly forMerchant = linkedSignal(() => {
    this.row();
    return false;
  });
  protected readonly categorySearch = signal('');
  protected readonly saving = signal(false);
  protected readonly saveProblem = signal<string | null>(null);

  /** The categories that match the search, under their top category. */
  protected readonly groups = computed(() => {
    const text = this.categorySearch().trim().toLowerCase();
    const matches = this.reference
      .categories()
      .filter((option) => option.label.toLowerCase().includes(text));
    return [...new Set(matches.map((option) => option.group ?? ''))].map(
      (name) => ({
        name,
        options: matches.filter((option) => (option.group ?? '') === name),
      }),
    );
  });

  private readonly patch = computed<TransactionPatch>(() => {
    const row = this.row();
    if (!row) return {};
    const patch: TransactionPatch = {};
    const categoryId = this.categoryId();
    if (categoryId !== null && this.forMerchant()) {
      patch.categoryId = categoryId;
      patch.applyTo = 'merchant';
    } else if (categoryId !== null && categoryId !== row.categoryId) {
      patch.categoryId = categoryId;
    }
    if (this.type() !== row.transactionType) {
      patch.transactionType = this.type() as TransactionType;
    }
    if (this.note().trim() !== (row.note ?? '')) {
      patch.note = this.note().trim() || null;
    }
    return patch;
  });
  protected readonly changed = computed(
    () => Object.keys(this.patch()).length > 0,
  );

  protected readonly view = computed(() => {
    const detail = this.detail();
    if (!detail) return null;
    const { transaction, transfer } = detail;
    return {
      name: transaction.merchantName ?? transaction.description,
      merchant: transaction.merchantName,
      description: transaction.description,
      amount: formatMinor(transaction.amountMinor, transaction.currency),
      date: formatDate(transaction.date),
      account: transaction.accountName,
      provenance: detail.provenance.map((source) => ({
        ...source,
        columns: Object.entries(source.columns).map(([name, value]) => ({
          name,
          value: String(value ?? ''),
        })),
      })),
      transfer: transfer && {
        method: wordsOf(transfer.matchMethod),
        account: transfer.transaction.accountName,
        date: formatDate(transfer.transaction.date),
        amount: formatMinor(
          transfer.transaction.amountMinor,
          transfer.transaction.currency,
        ),
        query: this.only(transfer.transaction),
      },
      history: detail.history.map((event) => ({
        when: formatDate(event.occurredAt.slice(0, 10)),
        who: event.actor,
        what: wordsOf(event.entityType),
        reason: event.reason,
        changes: this.changes(event),
      })),
    };
  });

  protected valueOf(event: Event): string {
    return (event.target as HTMLInputElement).value;
  }

  protected close(): void {
    this.dialog.close();
  }

  protected async save(): Promise<void> {
    this.saving.set(true);
    this.saveProblem.set(null);
    try {
      const { data } = await updateTransaction({
        path: { transaction_id: this.input.id },
        body: this.patch(),
        throwOnError: true,
      });
      this.input.saved(data.transaction, data.reclassified);
      const others = data.reclassified;
      this.toasts.show({
        message: others
          ? `Saved. ${others} other ${others === 1 ? 'row' : 'rows'} changed category.`
          : 'Saved.',
      });
      this.data.reload();
    } catch (error) {
      this.saveProblem.set(problemMessage(error));
    } finally {
      this.saving.set(false);
    }
  }

  /** The link to the list of just `row`, whatever the filter is now. */
  private only(row: Transaction): Params {
    return transactionsQuery(this.filter, {
      period: 'all',
      accountId: [],
      personId: [],
      categoryId: [],
      merchantId: [],
      status: [row.status],
      ids: [row.id],
    });
  }

  /** Each value an event changed, as `Name: before → after`. */
  private changes({ before, after }: AuditEvent): string[] {
    const names = new Set([
      ...Object.keys(before ?? {}),
      ...Object.keys(after ?? {}),
    ]);
    return [...names].map((name) => {
      const text = (value: unknown) => {
        if (value === null || value === undefined) return 'none';
        if (name.endsWith('category_id')) {
          const found = this.reference
            .categories()
            .find((option) => option.id === value);
          return found?.label ?? `#${value}`;
        }
        return typeof value === 'object'
          ? JSON.stringify(value)
          : String(value);
      };
      const label = wordsOf(name.replace(/_id$/, ''));
      return `${label}: ${text(before?.[name])} → ${text(after?.[name])}`;
    });
  }
}
