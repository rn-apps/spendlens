import { Component, inject, input, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { RnfModals } from '@rn-forge/ng-tailwind';
import { ReviewCount } from '../shared/review-count';
import { Icon } from '../shared/ui/icon';
import { ApiState } from './api-state';
import { MenuDrawer, MenuDrawerData } from './menu-drawer';
import { Rail } from './rail';

/**
 * The frame around every page: the rail from 820 px up, and below that a top
 * bar whose menu button opens the drawer. The navigation shows the open review
 * count.
 */
@Component({
  selector: 'app-shell',
  imports: [Icon, Rail, RouterLink],
  templateUrl: './shell.html',
})
export class Shell {
  readonly apiState = input.required<ApiState>();
  private readonly modals = inject(RnfModals);
  protected readonly reviewCount = inject(ReviewCount).total;
  protected readonly menuOpen = signal(false);

  protected openMenu(button: HTMLElement): void {
    // Safari does not focus a button on a tap, and focus returns to what had it.
    button.focus();
    const ref = this.modals.open<MenuDrawer, MenuDrawerData>(MenuDrawer, {
      size: 'drawer',
      side: 'start',
      data: { apiState: this.apiState },
    });
    this.menuOpen.set(true);
    ref.closed.subscribe(() => this.menuOpen.set(false));
  }

  /** Focuses the content; following the fragment would leave the current page. */
  protected skip(event: Event, content: HTMLElement): void {
    event.preventDefault();
    content.focus();
  }
}
