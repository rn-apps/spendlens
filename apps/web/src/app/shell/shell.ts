import { Component, computed, inject, input } from '@angular/core';
import { RouterLink, RouterLinkActive } from '@angular/router';
import { ColorModeService } from '@rn-forge/ng/core';
import {
  RnfButton,
  RnfMenu,
  RnfMenuItem,
  RnfMenuTrigger,
  RnfStatusBadge,
  RnfThemeToggle,
} from '@rn-forge/ng-tailwind';
import { ApiState } from './api-state';
import { PAGES } from './navigation';

const BADGES = {
  checking: { tone: 'neutral', label: 'Checking API' },
  up: { tone: 'success', label: 'API connected' },
  down: { tone: 'danger', label: 'API unavailable' },
} as const;

/**
 * The frame around every page: a side navigation from 820 px up, a top bar with
 * a menu button below that, the theme toggle and the API's state.
 */
@Component({
  selector: 'app-shell',
  imports: [
    RnfButton,
    RnfMenu,
    RnfMenuItem,
    RnfMenuTrigger,
    RnfStatusBadge,
    RnfThemeToggle,
    RouterLink,
    RouterLinkActive,
  ],
  templateUrl: './shell.html',
})
export class Shell {
  readonly apiState = input.required<ApiState>();
  protected readonly pages = PAGES;
  protected readonly colorMode = inject(ColorModeService);
  protected readonly badge = computed(() => BADGES[this.apiState().status]);
  protected readonly problem = computed(() => {
    const state = this.apiState();
    return state.status === 'down' ? state.message : null;
  });

  /** Focuses the content; following the fragment would leave the current page. */
  protected skip(event: Event, content: HTMLElement): void {
    event.preventDefault();
    content.focus();
  }
}
