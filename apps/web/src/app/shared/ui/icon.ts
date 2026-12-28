import { Component, computed, input } from '@angular/core';

/** Each icon's outline, drawn in a 16 × 16 box; `solid` is a filled part. */
const ICONS = {
  overview: { line: 'M2 2h5v5H2zM9 2h5v5H9zM2 9h5v5H2zM9 9h5v5H9z' },
  spending: { line: 'M14 8A6 6 0 1 1 2 8a6 6 0 0 1 12 0zM8 2v6h6' },
  recurring: {
    line: 'M3 8a5 5 0 0 1 9-3M13 8a5 5 0 0 1-9 3M12 2v3H9M4 14v-3h3',
  },
  savings: { line: 'M2 12l4-4 3 3 5-6M10 5h4v4' },
  transactions: { line: 'M2 4h12M2 8h12M2 12h12' },
  statements: { line: 'M4 2h6l3 3v9H4zM10 2v3h3' },
  review: { line: 'M14 8A6 6 0 1 1 2 8a6 6 0 0 1 12 0zM5.5 8l2 2 3-4' },
  import: { line: 'M8 2v8M5 7l3 3 3-3M3 13h10' },
  rules: {
    line: 'M2 5h8M13 5h1M2 11h1M6 11h8M13 5a1.5 1.5 0 1 1-3 0 1.5 1.5 0 0 1 3 0zM6 11a1.5 1.5 0 1 1-3 0 1.5 1.5 0 0 1 3 0z',
  },
  menu: { line: 'M2 4h12M2 8h12M2 12h12' },
  close: { line: 'M4 4l8 8M12 4l-8 8' },
  search: { line: 'M11 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0zM10 10l4 4' },
  theme: {
    line: 'M14 8A6 6 0 1 1 2 8a6 6 0 0 1 12 0z',
    solid: 'M8 2a6 6 0 0 1 0 12z',
  },
} as const;

export type IconName = keyof typeof ICONS;

/** A decorative line icon. The host's classes set its size. */
@Component({
  selector: 'app-icon',
  host: { class: 'inline-block', 'aria-hidden': 'true' },
  template: `
    <svg
      class="block size-full"
      viewBox="0 0 16 16"
      fill="none"
      stroke="currentColor"
      stroke-width="1.5"
      stroke-linecap="round"
      stroke-linejoin="round"
      focusable="false">
      <path [attr.d]="icon().line" />
      @if (solid(); as path) {
        <path [attr.d]="path" fill="currentColor" />
      }
    </svg>
  `,
})
export class Icon {
  readonly name = input.required<IconName>();
  protected readonly icon = computed(() => ICONS[this.name()]);
  protected readonly solid = computed(() => {
    const icon = this.icon();
    return 'solid' in icon ? icon.solid : null;
  });
}
