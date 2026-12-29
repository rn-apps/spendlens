import { DOCUMENT } from '@angular/common';
import { inject, InjectionToken } from '@angular/core';

/** The series colours of the theme, in the order used; the last is for Other. */
export const CHART_SERIES_TOKENS = [
  '--app-chart-1',
  '--app-chart-2',
  '--app-chart-3',
  '--app-chart-4',
  '--app-chart-5',
  '--app-chart-6',
  '--app-chart-7',
  '--app-chart-other',
] as const;

export interface ChartColors {
  series: string[];
  text: string;
  line: string;
  surface: string;
  /** The fill of the income series. */
  muted: string;
  /** The line of the previous period. */
  subtle: string;
}

/**
 * Reads the colours in effect. A canvas cannot use CSS variables, so call it
 * again after the colour scheme changes.
 */
export const CHART_COLORS = new InjectionToken<() => ChartColors>(
  'CHART_COLORS',
  {
    providedIn: 'root',
    factory: () => {
      const document = inject(DOCUMENT);
      return () => {
        // The computed `color` of an element resolves `light-dark()`; the
        // custom property itself would come back unresolved.
        const probe = document.body.appendChild(document.createElement('span'));
        const read = (token: string) => {
          probe.style.color = `var(${token})`;
          return getComputedStyle(probe).color;
        };
        const colors = {
          series: CHART_SERIES_TOKENS.map(read),
          text: read('--rnf-text'),
          line: read('--rnf-border'),
          surface: read('--rnf-surface-3'),
          muted: read('--rnf-accent-muted'),
          subtle: read('--rnf-text-subtle'),
        };
        probe.remove();
        return colors;
      };
    },
  },
);
