import { NgTemplateOutlet } from '@angular/common';
import { Component, computed, input } from '@angular/core';
import { Params, RouterLink } from '@angular/router';

export interface RankedRow {
  id: string;
  label: string;
  amountMinor: number;
  amount: string;
  /** The query of the row's transactions; `null` when there is no filter. */
  query: Params | null;
}

/** Rows, largest first, each with its amount and a bar in proportion. */
@Component({
  selector: 'app-ranked-bars',
  imports: [NgTemplateOutlet, RouterLink],
  host: { class: 'block' },
  template: `
    <ol class="space-y-2">
      @for (row of bars(); track row.id) {
        <li>
          <ng-template #content>
            <span class="flex justify-between gap-3">
              <span class="min-w-0 break-words">{{ row.label }}</span>
              <span class="tabular-nums">{{ row.amount }}</span>
            </span>
            <span
              class="mt-1 block h-2 rounded-pill bg-surface-2"
              aria-hidden="true">
              <span
                class="block h-full rounded-pill bg-accent"
                [style.width.%]="row.width"></span>
            </span>
          </ng-template>
          @if (row.query) {
            <a
              class="block"
              routerLink="/transactions"
              [queryParams]="row.query">
              <ng-container *ngTemplateOutlet="content" />
            </a>
          } @else {
            <ng-container *ngTemplateOutlet="content" />
          }
        </li>
      }
    </ol>
  `,
})
export class RankedBars {
  readonly rows = input.required<RankedRow[]>();

  protected readonly bars = computed(() => {
    const largest = Math.max(1, ...this.rows().map((row) => row.amountMinor));
    return this.rows().map((row) => ({
      ...row,
      width: Math.max(0, (row.amountMinor / largest) * 100),
    }));
  });
}
