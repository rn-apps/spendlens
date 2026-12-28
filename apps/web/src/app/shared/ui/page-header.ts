import { Component, input } from '@angular/core';

/** The page's one `h1`, an optional description and projected actions. */
@Component({
  selector: 'app-page-header',
  host: { class: 'mb-6 flex flex-wrap items-end justify-between gap-3' },
  template: `
    <div>
      <h1 class="text-2xl font-semibold">{{ heading() }}</h1>
      @if (description(); as text) {
        <p class="text-muted">{{ text }}</p>
      }
    </div>
    <div class="flex flex-wrap gap-2"><ng-content /></div>
  `,
})
export class PageHeader {
  readonly heading = input.required<string>();
  readonly description = input<string>();
}
