import {
  afterNextRender,
  Component,
  computed,
  ElementRef,
  inject,
  Injector,
  input,
  OnInit,
  output,
  signal,
  viewChild,
  viewChildren,
} from '@angular/core';
import { problemMessage } from '@rn-forge/ng/core';
import { RnfButton } from '@rn-forge/ng-tailwind';
import {
  splitTransaction,
  TransactionDetail,
  TransactionTag,
} from '../../api/client';
import { decimalOfMinor, formatMinor, parseMinor } from '../../shared/money';
import { FilterOption } from '../../shared/ui/filter-bar';
import { TagEditor } from './tag-editor';

/** A part before it is edited. The amount is unsigned. */
export interface SplitPart {
  amountMinor: number;
  categoryId: number | null;
  /** `null` for the account's owner. */
  personId: number | null;
  memo: string | null;
  tags: TransactionTag[];
}

interface Field {
  key: number;
  amount: string;
  categoryId: number | null;
  personId: number | null;
  memo: string;
  tags: TransactionTag[];
  /** The amount field has been left, so a mistake in it can be named. */
  left: boolean;
}

/** The parts of one transaction, typed until they add up to its amount. */
@Component({
  selector: 'app-split-editor',
  imports: [RnfButton, TagEditor],
  host: { class: 'block' },
  templateUrl: './split-editor.html',
})
export class SplitEditor implements OnInit {
  private readonly injector = inject(Injector);
  private readonly amounts =
    viewChildren<ElementRef<HTMLInputElement>>('amountField');
  private readonly addButton = viewChild.required('addButton', {
    read: ElementRef,
  });

  readonly transactionId = input.required<number>();
  /** The transaction's signed amount, which the parts take their sign from. */
  readonly amountMinor = input.required<number>();
  readonly currency = input.required<string>();
  /** Read once: later changes do not overwrite what was typed. */
  readonly start = input.required<SplitPart[]>();
  readonly categories = input.required<FilterOption[]>();
  readonly people = input.required<FilterOption[]>();

  readonly saved = output<TransactionDetail>();
  readonly cancelled = output<void>();

  private nextKey = 0;
  private readonly fields = signal<Field[]>([]);
  protected readonly saving = signal(false);
  protected readonly problem = signal<string | null>(null);

  protected readonly groups = computed(() => {
    const options = this.categories();
    return [...new Set(options.map((option) => option.group ?? ''))].map(
      (name) => ({
        name,
        options: options.filter((option) => (option.group ?? '') === name),
      }),
    );
  });

  protected readonly parts = computed(() =>
    this.fields().map((field, index) => {
      const minor = parseMinor(field.amount, this.currency()) ?? 0;
      return {
        ...field,
        minor,
        number: index + 1,
        invalid: field.left && minor === 0,
      };
    }),
  );

  private readonly remaining = computed(() =>
    this.parts().reduce(
      (rest, part) => rest - part.minor,
      Math.abs(this.amountMinor()),
    ),
  );

  protected readonly status = computed(() => {
    const rest = this.remaining();
    if (rest === 0) return 'Nothing left to assign';
    const amount = formatMinor(Math.abs(rest), this.currency());
    return rest > 0 ? `${amount} left to assign` : `${amount} too much`;
  });

  protected readonly complete = computed(
    () =>
      this.remaining() === 0 &&
      this.parts().every((part) => part.minor > 0 && part.categoryId !== null),
  );

  ngOnInit(): void {
    this.fields.set(
      this.start().map((part) =>
        this.field(
          decimalOfMinor(part.amountMinor, this.currency()),
          part.categoryId,
          part.personId,
          part.memo ?? '',
          part.tags,
        ),
      ),
    );
    this.focusAmount(0);
  }

  protected valueOf(event: Event): string {
    return (event.target as HTMLInputElement).value;
  }

  protected idOf(event: Event): number | null {
    return Number(this.valueOf(event)) || null;
  }

  protected change(key: number, changes: Partial<Field>): void {
    this.fields.update((fields) =>
      fields.map((field) =>
        field.key === key ? { ...field, ...changes } : field,
      ),
    );
  }

  protected add(): void {
    const rest = this.remaining();
    const amount = rest > 0 ? decimalOfMinor(rest, this.currency()) : '';
    this.fields.update((fields) => [
      ...fields,
      this.field(amount, null, null, '', []),
    ]);
    this.focusAmount(this.fields().length - 1);
  }

  protected remove(key: number): void {
    this.fields.update((fields) => fields.filter((field) => field.key !== key));
    this.addButton().nativeElement.focus();
  }

  protected async save(): Promise<void> {
    const sign = this.amountMinor() < 0 ? -1 : 1;
    this.saving.set(true);
    this.problem.set(null);
    try {
      const { data } = await splitTransaction({
        path: { transaction_id: this.transactionId() },
        body: {
          allocations: this.parts().map((part) => ({
            amountMinor: sign * part.minor,
            // `complete` allows no part without one.
            categoryId: part.categoryId as number,
            personId: part.personId,
            memo: part.memo.trim() || null,
            tagIds: part.tags.map((tag) => tag.id),
          })),
        },
        throwOnError: true,
      });
      this.saved.emit(data);
    } catch (error) {
      this.problem.set(problemMessage(error));
    } finally {
      this.saving.set(false);
    }
  }

  private field(
    amount: string,
    categoryId: number | null,
    personId: number | null,
    memo: string,
    tags: TransactionTag[],
  ): Field {
    const key = this.nextKey++;
    return { key, amount, categoryId, personId, memo, tags, left: false };
  }

  private focusAmount(index: number): void {
    afterNextRender(() => this.amounts()[index]?.nativeElement.focus(), {
      injector: this.injector,
    });
  }
}
