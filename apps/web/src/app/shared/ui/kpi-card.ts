import { booleanAttribute, Component, input } from '@angular/core';

/** One headline figure. The caller formats the value. */
@Component({
  selector: 'app-kpi-card',
  host: { class: 'block rounded-lg border border-border bg-surface-1 p-4' },
  template: `
    <p class="text-sm text-subtle">{{ label() }}</p>
    <p class="text-2xl font-semibold tabular-nums" data-testid="kpi-value">
      {{ value() }}
    </p>
    @if (hint(); as text) {
      <p
        class="text-sm"
        [class.text-subtle]="!alert()"
        [class.text-(--app-accent-2-text)]="alert()">
        {{ text }}
      </p>
    }
  `,
})
export class KpiCard {
  readonly label = input.required<string>();
  readonly value = input.required<string>();
  readonly hint = input<string>();
  /** Draws the hint as a warning, such as for spend that rose. */
  readonly alert = input(false, { transform: booleanAttribute });
}
