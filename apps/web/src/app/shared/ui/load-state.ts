import { booleanAttribute, Component, input, output } from '@angular/core';
import {
  RnfButton,
  RnfEmptyState,
  RnfPageSkeleton,
  RnfStateActions,
  RnfStateBlock,
  RnfStateHeading,
} from '@rn-forge/ng-tailwind';

/**
 * Shows loading, a problem with a retry button, or an empty state, in that
 * order of precedence; otherwise the projected content. Projected content is
 * created even while hidden, so it must cope with data that has not arrived.
 */
@Component({
  selector: 'app-load-state',
  imports: [
    RnfButton,
    RnfEmptyState,
    RnfPageSkeleton,
    RnfStateActions,
    RnfStateBlock,
    RnfStateHeading,
  ],
  host: { class: 'block' },
  template: `
    @if (loading()) {
      <rnf-page-skeleton [lines]="4" label="Loading" />
    } @else if (problem(); as message) {
      <rnf-state-block tone="danger" live="assertive">
        <h2 rnfStateHeading>Something went wrong</h2>
        <p>{{ message }}</p>
        <div rnfStateActions>
          <button rnfButton type="button" (click)="retry.emit()">Retry</button>
        </div>
      </rnf-state-block>
    } @else if (empty()) {
      <rnf-empty-state>
        <h2 rnfStateHeading>{{ emptyHeading() }}</h2>
        <p>{{ emptyText() }}</p>
      </rnf-empty-state>
    } @else {
      <ng-content />
    }
  `,
})
export class LoadState {
  readonly loading = input(false, { transform: booleanAttribute });
  readonly problem = input<string | null>(null);
  readonly empty = input(false, { transform: booleanAttribute });
  readonly emptyHeading = input('Nothing here yet');
  readonly emptyText = input('');
  readonly retry = output<void>();
}
