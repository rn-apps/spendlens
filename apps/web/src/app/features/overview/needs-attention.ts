import { Component, computed, input } from '@angular/core';
import { Params, RouterLink } from '@angular/router';
import { Review, Metrics } from '../../api/client';
import { DrillDown } from '../../shared/drill-down';
import { REVIEW_KINDS } from '../../shared/review-count';

/** One thing that waits for the owner: how many, of what and where. */
export interface AttentionLine {
  count: number;
  text: string;
  path: string;
  query: Params;
}

/** What the period's figures leave out, as lines into the explorer. */
export function periodLines(
  {
    reviewCount,
    otherCount,
    otherOutflowMinor,
  }: Pick<Metrics, 'reviewCount' | 'otherCount' | 'otherOutflowMinor'>,
  format: (minor: number) => string,
  query: (drill: DrillDown) => Params,
): AttentionLine[] {
  const path = '/transactions';
  const lines: AttentionLine[] = [];
  if (reviewCount) {
    const noun = reviewCount === 1 ? 'duplicate' : 'duplicates';
    lines.push({
      count: reviewCount,
      text: `suspected ${noun} left out until reviewed`,
      path,
      query: query({ status: ['review'] }),
    });
  }
  if (otherCount) {
    const one = otherCount === 1;
    const out = otherOutflowMinor
      ? ` (${format(otherOutflowMinor)} paid out)`
      : '';
    lines.push({
      count: otherCount,
      text: `${one ? 'row' : 'rows'} with no known type, such as a deposit, a tax refund or a check, ${one ? 'is' : 'are'} not counted${out}. Set a type to count ${one ? 'it' : 'them'}.`,
      path,
      query: query({ type: ['other'] }),
    });
  }
  return lines;
}

/** The queue's kinds that have items, as lines into Review. */
export function reviewLines(counts: Review['counts']): AttentionLine[] {
  return REVIEW_KINDS.filter(({ value }) => counts[value]).map(
    ({ value, label }) => ({
      count: counts[value],
      text: label,
      path: '/review',
      query: { kind: value },
    }),
  );
}

/** What waits for the owner, in the period and in the Review queue. */
@Component({
  selector: 'app-needs-attention',
  imports: [RouterLink],
  host: { class: 'block rounded-lg border border-border bg-surface-1 p-4' },
  template: `
    <h2 class="mb-2 text-lg font-semibold">Needs attention</h2>
    @for (list of lists(); track list.heading) {
      <h3 class="mt-2 text-sm font-semibold text-subtle">{{ list.heading }}</h3>
      <ul>
        @for (line of list.lines; track line.text) {
          <li>
            <a
              class="flex min-h-11 items-center gap-3 rounded py-1 hover:bg-surface-2"
              [routerLink]="line.path"
              [queryParams]="line.query">
              <span
                class="min-w-7 flex-none rounded-full bg-(--app-accent-2-muted) px-2 text-center font-semibold text-(--app-accent-2-text) tabular-nums">
                {{ line.count }}
              </span>
              &ngsp;
              <span class="min-w-0 break-words">{{ line.text }}</span>
            </a>
          </li>
        }
      </ul>
    }
    @if (nothing()) {
      <p class="text-subtle">Nothing needs attention.</p>
    }
  `,
})
export class NeedsAttention {
  readonly period = input.required<AttentionLine[]>();
  /** `null` while the queue's counts are not known. */
  readonly review = input.required<AttentionLine[] | null>();

  protected readonly lists = computed(() =>
    [
      { heading: 'In this period', lines: this.period() },
      { heading: 'In Review, for all time', lines: this.review() ?? [] },
    ].filter((list) => list.lines.length),
  );
  protected readonly nothing = computed(
    () => this.review() !== null && !this.lists().length,
  );
}
