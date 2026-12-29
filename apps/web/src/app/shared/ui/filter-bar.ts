import { Component, computed, inject, input } from '@angular/core';
import {
  RnfButton,
  RnfControl,
  RnfField,
  RnfPopover,
  RnfPopoverTrigger,
  RnfSegment,
  RnfSegmentedControl,
  RnfSelectionChip,
} from '@rn-forge/ng-tailwind';
import { Dimension, FilterState, PeriodChoice } from '../filter-state';

/** One thing to filter by. Options that share a `group` are listed under it. */
export interface FilterOption {
  id: number;
  label: string;
  group?: string;
}

const PERIOD_LABELS: readonly RnfSegment<PeriodChoice>[] = [
  { value: 'this-month', label: 'This month' },
  { value: 'last-month', label: 'Last month' },
  { value: '3m', label: '3M' },
  { value: '6m', label: '6M' },
  { value: '12m', label: '12M' },
  { value: 'ytd', label: 'YTD' },
  { value: 'all', label: 'All' },
  { value: 'custom', label: 'Custom' },
];

/**
 * The global filter bar. It reads and writes `FilterState`, so it only needs
 * the options to choose from.
 */
@Component({
  selector: 'app-filter-bar',
  imports: [
    RnfButton,
    RnfControl,
    RnfField,
    RnfPopover,
    RnfPopoverTrigger,
    RnfSegmentedControl,
    RnfSelectionChip,
  ],
  host: { class: 'flex flex-wrap items-center gap-2' },
  template: `
    <rnf-segmented-control
      label="Period"
      [options]="periods"
      [value]="filter.period()"
      (valueChange)="filter.setPeriod($event)" />
    @if (filter.period() === 'custom') {
      <rnf-field label="From" hideLabel>
        <input
          rnfControl
          type="date"
          class="rounded-control border border-border-strong bg-surface-1 px-2 py-1"
          [value]="filter.params().from ?? ''"
          (change)="setEnd('from', $event)" />
      </rnf-field>
      <rnf-field label="To" hideLabel>
        <input
          rnfControl
          type="date"
          class="rounded-control border border-border-strong bg-surface-1 px-2 py-1"
          [value]="filter.params().to ?? ''"
          (change)="setEnd('to', $event)" />
      </rnf-field>
    }
    @for (menu of menus(); track menu.dimension) {
      <button rnfButton type="button" [rnfPopoverTriggerFor]="list">
        {{ menu.title }}
      </button>
      <ng-template #list>
        <rnf-popover [label]="menu.title">
          @for (group of menu.groups; track group.name) {
            <fieldset>
              @if (group.name) {
                <legend class="font-semibold">{{ group.name }}</legend>
              } @else {
                <legend class="sr-only">{{ menu.title }}</legend>
              }
              @for (option of group.options; track option.id) {
                <label
                  class="flex items-center gap-2 py-1 [overflow-wrap:anywhere]">
                  <input
                    type="checkbox"
                    [checked]="isSet(menu.dimension, option.id)"
                    (change)="toggle(menu.dimension, option.id)" />
                  {{ option.label }}
                </label>
              }
            </fieldset>
          } @empty {
            <p class="text-muted">Nothing to choose from</p>
          }
        </rnf-popover>
      </ng-template>
    }
    @for (chip of chips(); track chip.key) {
      <rnf-selection-chip
        class="max-w-full [overflow-wrap:anywhere]"
        [count]="1"
        [label]="chip.text"
        [clearLabel]="'Remove ' + chip.text"
        (cleared)="toggle(chip.dimension, chip.id)" />
    }
    @if (chips().length) {
      <button rnfButton type="button" variant="ghost" (click)="filter.clear()">
        Clear
      </button>
    }
  `,
})
export class FilterBar {
  readonly accounts = input<FilterOption[]>([]);
  readonly people = input<FilterOption[]>([]);
  readonly categories = input<FilterOption[]>([]);
  readonly tags = input<FilterOption[]>([]);
  /** Names the chips of a merchant filter, which a link sets. */
  readonly merchants = input<FilterOption[]>([]);

  protected readonly filter = inject(FilterState);
  protected readonly periods = PERIOD_LABELS;

  protected readonly menus = computed(() =>
    [
      {
        dimension: 'accountId' as const,
        title: 'Accounts',
        options: this.accounts(),
      },
      {
        dimension: 'personId' as const,
        title: 'People',
        options: this.people(),
      },
      {
        dimension: 'categoryId' as const,
        title: 'Categories',
        options: this.categories(),
      },
      {
        dimension: 'tagId' as const,
        title: 'Tags',
        options: this.tags(),
      },
    ].map(({ options, ...menu }) => ({ ...menu, groups: grouped(options) })),
  );

  protected readonly chips = computed(() => {
    const params = this.filter.params();
    const kinds = [
      ['accountId', 'Account', this.accounts()],
      ['personId', 'Person', this.people()],
      ['categoryId', 'Category', this.categories()],
      ['tagId', 'Tag', this.tags()],
      ['merchantId', 'Merchant', this.merchants()],
    ] as const;
    return kinds.flatMap(([dimension, kind, options]) =>
      (params[dimension] ?? []).map((id) => ({
        key: `${dimension}-${id}`,
        dimension,
        id,
        text: `${kind}: ${options.find((o) => o.id === id)?.label ?? `#${id}`}`,
      })),
    );
  });

  protected isSet(dimension: Dimension, id: number): boolean {
    return this.filter.params()[dimension]?.includes(id) ?? false;
  }

  protected toggle(dimension: Dimension, id: number): void {
    const ids = this.filter.params()[dimension] ?? [];
    this.filter.setIds(
      dimension,
      ids.includes(id) ? ids.filter((other) => other !== id) : [...ids, id],
    );
  }

  protected setEnd(end: 'from' | 'to', event: Event): void {
    const value = (event.target as HTMLInputElement).value;
    const { from = '', to = '' } = this.filter.params();
    this.filter.setRange(
      end === 'from' ? value : from,
      end === 'to' ? value : to,
    );
  }
}

function grouped(options: FilterOption[]) {
  const groups = new Map<string, FilterOption[]>();
  for (const option of options) {
    const name = option.group ?? '';
    groups.set(name, [...(groups.get(name) ?? []), option]);
  }
  return [...groups].map(([name, list]) => ({ name, options: list }));
}
