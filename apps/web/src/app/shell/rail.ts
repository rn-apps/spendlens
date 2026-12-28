import { ConnectedPosition } from '@angular/cdk/overlay';
import { NgTemplateOutlet } from '@angular/common';
import { Component, computed, inject, input } from '@angular/core';
import { RouterLink, RouterLinkActive } from '@angular/router';
import { ColorModeService } from '@rn-forge/ng/core';
import {
  RnfMenu,
  RnfMenuGroup,
  RnfMenuItemRadio,
  RnfMenuTrigger,
  RnfPopover,
  RnfPopoverTrigger,
} from '@rn-forge/ng-tailwind';
import { ReviewCount } from '../shared/review-count';
import { Icon } from '../shared/ui/icon';
import { ApiState } from './api-state';
import { PAGES } from './navigation';

const STATES = {
  checking: { dot: 'bg-neutral', label: 'Checking' },
  up: { dot: 'bg-success', label: 'Online' },
  down: { dot: 'bg-danger', label: 'Offline' },
} as const;

/**
 * The wide screen's navigation: a narrow column of labelled icons, with the
 * theme menu and the API's state at its foot. It scrolls on its own when the
 * window is shorter than it is.
 */
@Component({
  selector: 'app-rail',
  host: { class: 'contents' },
  imports: [
    Icon,
    NgTemplateOutlet,
    RnfMenu,
    RnfMenuGroup,
    RnfMenuItemRadio,
    RnfMenuTrigger,
    RnfPopover,
    RnfPopoverTrigger,
    RouterLink,
    RouterLinkActive,
  ],
  templateUrl: './rail.html',
})
export class Rail {
  readonly apiState = input.required<ApiState>();
  protected readonly pages = PAGES;
  protected readonly themes = [
    { mode: 'system', label: 'System' },
    { mode: 'light', label: 'Light' },
    { mode: 'dark', label: 'Dark' },
  ] as const;
  /** Beside the rail, bottom edges level. */
  protected readonly beside: ConnectedPosition[] = [
    {
      originX: 'end',
      originY: 'bottom',
      overlayX: 'start',
      overlayY: 'bottom',
      offsetX: 8,
    },
  ];
  protected readonly colorMode = inject(ColorModeService);
  protected readonly reviewCount = inject(ReviewCount).total;
  protected readonly state = computed(() => STATES[this.apiState().status]);
  protected readonly problem = computed(() => {
    const state = this.apiState();
    return state.status === 'down' ? state.message : null;
  });
}
