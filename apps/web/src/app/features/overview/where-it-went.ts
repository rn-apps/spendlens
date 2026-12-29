import { Component, computed, input } from '@angular/core';
import { Params, RouterLink } from '@angular/router';
import { ChangeRow } from '../../api/client';
import { formatMinor } from '../../shared/money';
import { CardChange } from '../../shared/ui/kpi-card';
import { changeText } from './change';

/** How many categories are listed. */
const LISTED = 8;

export interface WentRow {
  id: string;
  label: string;
  amount: string;
  /** Of net spend, with the width of its bar; `null` when there is none. */
  share: { text: string; width: number } | null;
  change: CardChange | undefined;
  /** The query of the row's transactions. */
  query: Params;
}

export interface Went {
  rows: WentRow[];
  /** Every category with an amount in the period, listed or not. */
  count: number;
}

export interface WentFacts {
  currency: string;
  netSpendMinor: number;
  /** Largest first. */
  items: ChangeRow[];
  query: (key: number | null) => Params;
}

/** The largest categories of the period, and how many there are. */
export function wentRows(facts: WentFacts): Went {
  const spent = facts.items.filter((item) => item.amountMinor !== 0);
  const share = (minor: number) => {
    if (minor < 0 || facts.netSpendMinor <= 0) return null;
    const percent = (minor / facts.netSpendMinor) * 100;
    const whole = Math.round(percent);
    return {
      text: whole === 0 ? '<1%' : `${whole}%`,
      width: Math.min(percent, 100),
    };
  };
  return {
    count: spent.length,
    rows: spent.slice(0, LISTED).map((item) => ({
      id: String(item.key),
      label: item.label,
      amount: formatMinor(item.amountMinor, facts.currency),
      share: share(item.amountMinor),
      change: changeText(item.amountMinor, item.previousMinor ?? undefined),
      query: facts.query(item.key),
    })),
  };
}

/** Each category's amount, share of net spend and change, largest first. */
@Component({
  selector: 'app-where-it-went',
  imports: [RouterLink],
  host: { class: 'block rounded-lg border border-border bg-surface-1 p-4' },
  template: `
    <h2 class="mb-2 text-lg font-semibold">Where it went</h2>
    @if (went().count) {
      <ol class="space-y-2" data-testid="category-rows">
        @for (row of went().rows; track row.id) {
          <li>
            <a
              class="block"
              routerLink="/transactions"
              [queryParams]="row.query">
              <!-- The figures take their own line before a word of the name breaks. -->
              <span class="flex flex-wrap items-baseline gap-x-3">
                <span class="max-w-full grow basis-[min-content] break-words">
                  {{ row.label }}
                </span>
                &ngsp;
                <span class="ms-auto flex items-baseline gap-3">
                  <span class="tabular-nums">{{ row.amount }}</span>
                  &ngsp;
                  @if (row.share; as share) {
                    <span
                      class="min-w-10 text-right text-sm text-subtle tabular-nums"
                      data-testid="share">
                      {{ share.text }}
                      <span class="sr-only">of net spend</span>
                    </span>
                  }
                  &ngsp;
                  @if (row.change; as change) {
                    <span
                      class="min-w-20 text-right text-sm tabular-nums"
                      data-testid="change"
                      [class.text-subtle]="!change.rose"
                      [class.text-(--app-accent-2-text)]="change.rose">
                      @if (change.arrow) {
                        <span aria-hidden="true">{{ change.arrow + ' ' }}</span>
                      }
                      {{ change.text }}
                      @if (change.spoken) {
                        <span class="sr-only">{{ ' ' + change.spoken }}</span>
                      }
                    </span>
                  }
                </span>
              </span>
              @if (row.share; as share) {
                <span
                  class="mt-1 block h-2 rounded-pill bg-surface-2"
                  aria-hidden="true">
                  <span
                    class="block h-full rounded-pill bg-accent"
                    data-testid="bar"
                    [style.width.%]="share.width"></span>
                </span>
              }
            </a>
          </li>
        }
      </ol>
      <p class="mt-3 text-sm">
        <a class="underline" routerLink="/spending" [queryParams]="spending()">
          {{ all() }}
        </a>
      </p>
    } @else {
      <p class="text-subtle">No spending by category.</p>
    }
  `,
})
export class WhereItWent {
  readonly went = input.required<Went>();
  /** The query of the Spending screen under the same filter. */
  readonly spending = input.required<Params>();

  protected readonly all = computed(() => {
    const { count } = this.went();
    return count === 1
      ? 'The 1 category in Spending'
      : `All ${count} categories in Spending`;
  });
}
