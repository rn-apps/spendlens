import { booleanAttribute, Component, input } from '@angular/core';

/** How a figure moved, as a card words it. */
export interface CardChange {
  text: string;
  arrow?: '↑' | '↓';
  /** Words for screen readers only, after the text. */
  spoken?: string;
  /** Draws the line as a warning, such as for spend that rose. */
  rose: boolean;
}

/** One headline figure. The caller formats the value. */
@Component({
  selector: 'app-kpi-card',
  host: {
    class: 'block rounded-lg border border-border bg-surface-1',
    '[class.p-4]': '!compact()',
    '[class.p-2]': 'compact()',
    // A compact card sizes its amount to its own width.
    '[class.@container]': 'compact()',
  },
  template: `
    <p class="text-sm text-subtle">{{ label() }}</p>
    <p
      class="font-semibold tabular-nums"
      [class]="
        compact()
          ? 'text-lg whitespace-nowrap @[10rem]:text-xl @[12rem]:text-2xl'
          : 'text-2xl'
      "
      data-testid="kpi-value">
      {{ value() }}
    </p>
    @if (hint(); as text) {
      <p class="text-sm text-subtle">{{ text }}</p>
    }
    @if (change(); as change) {
      <p
        class="text-sm"
        [class.text-subtle]="!change.rose"
        [class.text-(--app-accent-2-text)]="change.rose">
        @if (change.arrow) {
          <span aria-hidden="true">{{ change.arrow + ' ' }}</span>
        }
        {{ change.text }}
        @if (change.spoken) {
          <span class="sr-only">{{ ' ' + change.spoken }}</span>
        }
      </p>
    }
  `,
})
export class KpiCard {
  readonly label = input.required<string>();
  readonly value = input.required<string>();
  readonly hint = input<string>();
  readonly change = input<CardChange>();
  /** Less padding, and a smaller amount where the card is narrow. */
  readonly compact = input(false, { transform: booleanAttribute });
}
