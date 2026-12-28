import { DIALOG_DATA, DialogRef } from '@angular/cdk/dialog';
import { BreakpointObserver } from '@angular/cdk/layout';
import { Component, computed, inject, Signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { RouterLink, RouterLinkActive } from '@angular/router';
import { ColorModeService } from '@rn-forge/ng/core';
import {
  RnfModal,
  RnfModalTitle,
  RnfStatusBadge,
  RnfThemeToggle,
} from '@rn-forge/ng-tailwind';
import { ReviewCount } from '../shared/review-count';
import { Icon } from '../shared/ui/icon';
import { ApiState } from './api-state';
import { GROUPS, PAGES } from './navigation';

const BADGES = {
  checking: { tone: 'neutral', label: 'Checking API' },
  up: { tone: 'success', label: 'API connected' },
  down: { tone: 'danger', label: 'API unavailable' },
} as const;

export interface MenuDrawerData {
  /** The signal, so that the drawer follows the state while it is open. */
  apiState: Signal<ApiState>;
}

/**
 * The narrow screen's navigation: the pages under their group names, with the
 * theme and the API's state below them.
 */
@Component({
  selector: 'app-menu-drawer',
  imports: [
    Icon,
    RnfModal,
    RnfModalTitle,
    RnfStatusBadge,
    RnfThemeToggle,
    RouterLink,
    RouterLinkActive,
  ],
  templateUrl: './menu-drawer.html',
})
export class MenuDrawer {
  private readonly input = inject<MenuDrawerData>(DIALOG_DATA);
  private readonly dialog = inject(DialogRef);
  protected readonly groups = GROUPS.map((group) => ({
    ...group,
    pages: PAGES.filter((page) => page.group === group.id),
  }));
  protected readonly colorMode = inject(ColorModeService);
  protected readonly reviewCount = inject(ReviewCount).total;
  protected readonly badge = computed(
    () => BADGES[this.input.apiState().status],
  );
  protected readonly problem = computed(() => {
    const state = this.input.apiState();
    return state.status === 'down' ? state.message : null;
  });

  constructor() {
    // A wide window has the rail instead.
    inject(BreakpointObserver)
      .observe('(min-width: 820px)')
      .pipe(takeUntilDestroyed())
      .subscribe(({ matches }) => {
        if (matches) this.close();
      });
  }

  protected close(): void {
    this.dialog.close();
  }
}
