import { Component, input } from '@angular/core';
import { RnfEmptyState, RnfStateHeading } from '@rn-forge/ng-tailwind';
import { PageHeader } from './page-header';

/** A page that is not built yet: its heading and what will appear there. */
@Component({
  selector: 'app-placeholder-page',
  imports: [PageHeader, RnfEmptyState, RnfStateHeading],
  template: `
    <app-page-header [heading]="heading()" />
    <rnf-empty-state>
      <h2 rnfStateHeading>Nothing here yet</h2>
      <p>{{ message() }}</p>
    </rnf-empty-state>
  `,
})
export class PlaceholderPage {
  readonly heading = input.required<string>();
  readonly message = input.required<string>();
}
