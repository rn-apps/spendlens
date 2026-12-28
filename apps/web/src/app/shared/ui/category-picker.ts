import { Component, computed, input, model, signal } from '@angular/core';
import { FilterOption } from './filter-bar';

/** One category out of many, found by searching, under its top category. */
@Component({
  selector: 'app-category-picker',
  host: { class: 'block' },
  template: `
    <fieldset>
      <legend class="font-semibold">Category: {{ name() ?? 'none' }}</legend>
      <input
        type="search"
        class="my-1 w-full rounded-control border border-border-strong bg-surface-1 px-2 py-1"
        aria-label="Search categories"
        placeholder="Search categories"
        [value]="search()"
        (input)="searchFor($event)" />
      <div class="max-h-48 overflow-y-auto">
        @for (group of groups(); track group.name) {
          <p class="mt-1 text-sm text-muted">{{ group.name }}</p>
          @for (option of group.options; track option.id) {
            <label class="flex items-center gap-2 py-1">
              <input
                type="radio"
                [name]="radioGroup()"
                [checked]="selected() === option.id"
                (change)="selected.set(option.id)" />
              {{ option.label }}
            </label>
          }
        } @empty {
          <p class="text-muted">No category matches.</p>
        }
      </div>
    </fieldset>
  `,
})
export class CategoryPicker {
  readonly options = input.required<FilterOption[]>();
  readonly selected = model<number | null>(null);
  /** The radio group's name; give each picker on one page its own. */
  readonly radioGroup = input('category');
  protected readonly search = signal('');

  protected readonly name = computed(
    () => this.options().find((option) => option.id === this.selected())?.label,
  );

  /** The categories that match the search, under their top category. */
  protected readonly groups = computed(() => {
    const text = this.search().trim().toLowerCase();
    const matches = this.options().filter((option) =>
      option.label.toLowerCase().includes(text),
    );
    return [...new Set(matches.map((option) => option.group ?? ''))].map(
      (name) => ({
        name,
        options: matches.filter((option) => (option.group ?? '') === name),
      }),
    );
  });

  protected searchFor(event: Event): void {
    this.search.set((event.target as HTMLInputElement).value);
  }
}
