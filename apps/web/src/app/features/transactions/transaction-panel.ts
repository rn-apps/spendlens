import { DIALOG_DATA, DialogRef } from '@angular/cdk/dialog';
import {
  Component,
  computed,
  effect,
  ElementRef,
  inject,
  linkedSignal,
  resource,
  signal,
  untracked,
  viewChild,
} from '@angular/core';
import { Params, RouterLink } from '@angular/router';
import { problemMessage } from '@rn-forge/ng/core';
import {
  RnfButton,
  RnfConfirm,
  RnfModal,
  RnfModalActions,
  RnfModalTitle,
  RnfToasts,
} from '@rn-forge/ng-tailwind';
import {
  AuditEvent,
  getTransaction,
  splitTransaction,
  Transaction,
  TransactionDetail,
  TransactionPatch,
  TransactionTag,
  updateTransaction,
} from '../../api/client';
import { ReferenceData } from '../../core/reference-data';
import { formatDate } from '../../shared/date';
import { transactionsQuery } from '../../shared/drill-down';
import { FilterState } from '../../shared/filter-state';
import { formatMinor } from '../../shared/money';
import { CategoryPicker } from '../../shared/ui/category-picker';
import { FilterOption } from '../../shared/ui/filter-bar';
import { LoadState } from '../../shared/ui/load-state';
import { SplitEditor, SplitPart } from './split-editor';
import { TagEditor } from './tag-editor';
import { TransactionType, TYPES, wordsOf } from './transaction-query';

export interface TransactionPanelData {
  id: number;
  /** Told of each save: the row as it now is, and how many others changed. */
  saved: (row: Transaction, reclassified: number) => void;
  /** Told that the split changed, which can move the row in or out. */
  splitChanged: () => void;
}

/** The types that take a category, and so can be split. */
const SPLITTABLE: readonly string[] = [
  'purchase',
  'refund',
  'fee',
  'interest',
  'cash_advance',
  'income',
];

/**
 * One transaction: change its category, type, tags or note, or split it; see its
 * source.
 */
@Component({
  selector: 'app-transaction-panel',
  imports: [
    CategoryPicker,
    LoadState,
    RnfButton,
    RnfModal,
    RnfModalActions,
    RnfModalTitle,
    RouterLink,
    SplitEditor,
    TagEditor,
  ],
  templateUrl: './transaction-panel.html',
})
export class TransactionPanel {
  private readonly input = inject<TransactionPanelData>(DIALOG_DATA);
  private readonly dialog = inject(DialogRef);
  private readonly toasts = inject(RnfToasts);
  private readonly confirm = inject(RnfConfirm);
  private readonly filter = inject(FilterState);
  protected readonly reference = inject(ReferenceData);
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
  protected readonly type = linkedSignal(
    () => this.row()?.transactionType ?? '',
  );
  protected readonly note = linkedSignal(() => this.row()?.note ?? '');
  protected readonly tags = linkedSignal<TransactionTag[]>(
    () => this.row()?.tags ?? [],
  );
  protected readonly forMerchant = linkedSignal(() => {
    this.row();
    return false;
  });
  protected readonly saving = signal(false);
  protected readonly saveProblem = signal<string | null>(null);

  /** What the split editor starts with; `null` while it is closed. */
  protected readonly editing = signal<SplitPart[] | null>(null);
  /** The button to focus once it is on screen. */
  private readonly focusOn = signal<'split' | 'edit' | null>(null);
  private readonly splitButton = viewChild('splitButton', {
    read: ElementRef,
  });
  private readonly editButton = viewChild('editButton', { read: ElementRef });

  constructor() {
    effect(() => {
      const wanted = this.focusOn();
      if (!wanted) return;
      const button =
        wanted === 'split' ? this.splitButton() : this.editButton();
      if (!button) return;
      button.nativeElement.focus();
      untracked(() => this.focusOn.set(null));
    });
  }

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
    const tagIds = this.tags().map((tag) => tag.id);
    if (
      tagIds.length !== row.tags.length ||
      row.tags.some((tag) => !tagIds.includes(tag.id))
    ) {
      patch.tagIds = tagIds;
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
    const { currency } = transaction;
    return {
      id: transaction.id,
      amountMinor: transaction.amountMinor,
      currency,
      splittable:
        SPLITTABLE.includes(transaction.transactionType) &&
        this.type() === transaction.transactionType,
      parts: detail.allocations.map((part) => ({
        id: part.id,
        amount: formatMinor(part.amountMinor, currency),
        category: part.categoryName,
        person: part.personName,
        memo: part.memo,
        tags: part.tags,
      })),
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
        changes: this.changes(event, currency),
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

  protected split(): void {
    const row = this.row();
    if (!row) return;
    this.edit([
      {
        amountMinor: Math.abs(row.amountMinor),
        categoryId: row.categoryId,
        personId: null,
        memo: null,
        tags: [],
      },
    ]);
  }

  protected editSplit(): void {
    this.edit(
      (this.detail()?.allocations ?? []).map((part) => ({
        amountMinor: Math.abs(part.amountMinor),
        categoryId: part.categoryId,
        personId: part.personId,
        memo: part.memo,
        tags: part.tags,
      })),
    );
  }

  protected cancelSplit(): void {
    this.editing.set(null);
    this.focusOn.set(this.detail()?.allocations.length ? 'edit' : 'split');
  }

  protected splitSaved(detail: TransactionDetail): void {
    this.editing.set(null);
    this.replace(detail);
    this.focusOn.set('edit');
    this.toasts.show({ message: 'Split saved.' });
  }

  protected async removeSplit(): Promise<void> {
    const category = this.row()?.categoryName;
    const sure = await this.confirm.ask({
      title: 'Remove this split?',
      message: `The transaction goes back to ${category ?? 'having no category'}.`,
      confirmLabel: 'Remove',
      cancelLabel: 'Cancel',
      tone: 'danger',
    });
    if (!sure) return;
    this.saving.set(true);
    this.saveProblem.set(null);
    try {
      const { data } = await splitTransaction({
        path: { transaction_id: this.input.id },
        body: { allocations: [] },
        throwOnError: true,
      });
      this.replace(data);
      this.focusOn.set('split');
      this.toasts.show({ message: 'Split removed.' });
    } catch (error) {
      this.saveProblem.set(problemMessage(error));
    } finally {
      this.saving.set(false);
    }
  }

  /** Opens the editor, dropping changes that would be hidden behind it. */
  private edit(parts: SplitPart[]): void {
    const row = this.row();
    this.categoryId.set(row?.categoryId ?? null);
    this.type.set(row?.transactionType ?? '');
    this.forMerchant.set(false);
    this.editing.set(parts);
  }

  /** Shows what a split call answered, keeping the unsaved note and tags. */
  private replace(detail: TransactionDetail): void {
    const note = this.note();
    const tags = this.tags();
    this.data.set(detail);
    this.note.set(note);
    this.tags.set(tags);
    this.input.splitChanged();
  }

  /** The link to the list of just `row`, whatever the filter is now. */
  private only(row: Transaction): Params {
    return transactionsQuery(this.filter, {
      period: 'all',
      accountId: [],
      personId: [],
      categoryId: [],
      merchantId: [],
      tagId: [],
      status: [row.status],
      ids: [row.id],
    });
  }

  /** Each value an event changed, as `Name: before → after`. */
  private changes({ before, after }: AuditEvent, currency: string): string[] {
    const names = new Set([
      ...Object.keys(before ?? {}),
      ...Object.keys(after ?? {}),
    ]);
    return [...names].map((name) => {
      const text = (value: unknown) => {
        if (value === null || value === undefined) return 'none';
        if (name.endsWith('category_id')) {
          return labelOf(this.reference.categories(), value);
        }
        if (name === 'allocations') {
          return this.partsText(value as PartSnapshot[], currency);
        }
        if (Array.isArray(value)) return value.join(', ') || 'none';
        return typeof value === 'object'
          ? JSON.stringify(value)
          : String(value);
      };
      const label =
        name === 'allocations' ? 'Split' : wordsOf(name.replace(/_id$/, ''));
      return `${label}: ${text(before?.[name])} → ${text(after?.[name])}`;
    });
  }

  /** The parts an event stored, as `$7.50 Food for Sam “cake” (Alps); …`. */
  private partsText(parts: PartSnapshot[], currency: string): string {
    const texts = parts.map((part) => {
      const words = [
        formatMinor(part.amount_minor, currency, { sign: 'never' }),
        labelOf(this.reference.categories(), part.category_id),
      ];
      if (part.person_id !== null) {
        words.push(`for ${labelOf(this.reference.people(), part.person_id)}`);
      }
      if (part.memo) words.push(`“${part.memo}”`);
      if (part.tags?.length) words.push(`(${part.tags.join(', ')})`);
      return words.join(' ');
    });
    return texts.join('; ') || 'none';
  }
}

/** A part as the history stores it. */
interface PartSnapshot {
  amount_minor: number;
  category_id: number;
  person_id: number | null;
  memo: string | null;
  /** Events written before parts had tags lack it. */
  tags?: string[];
}

function labelOf(options: FilterOption[], id: unknown): string {
  return options.find((option) => option.id === id)?.label ?? `#${id}`;
}
