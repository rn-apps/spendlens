import {
  Component,
  computed,
  ElementRef,
  inject,
  input,
  model,
  signal,
  viewChild,
} from '@angular/core';
import { problemMessage } from '@rn-forge/ng/core';
import { RnfButton } from '@rn-forge/ng-tailwind';
import { createTag, TransactionTag } from '../../api/client';
import { ReferenceData } from '../../core/reference-data';

/** The tags of one transaction or part: remove, add by part of a name, or create. */
@Component({
  selector: 'app-tag-editor',
  imports: [RnfButton],
  host: { class: 'block' },
  template: `
    <fieldset class="min-w-0">
      <legend class="font-semibold">Tags</legend>
      @if (chosen().length) {
        <ul class="my-1 flex flex-wrap gap-2">
          @for (tag of chosen(); track tag.id) {
            <li
              class="flex max-w-full items-center gap-1 rounded-full border border-border-strong pl-3">
              <span class="min-w-0 [overflow-wrap:anywhere]">{{
                tag.name
              }}</span>
              <button
                type="button"
                class="cursor-pointer rounded-full px-2 py-1"
                [attr.aria-label]="
                  'Remove ' + tag.name + (part() ? ' from part ' + part() : '')
                "
                (click)="remove(tag.id)">
                <span aria-hidden="true">×</span>
              </button>
            </li>
          }
        </ul>
      }
      <input
        #field
        class="my-1 w-full rounded-control border border-border-strong bg-surface-1 px-2 py-1"
        [attr.aria-label]="part() ? 'Add a tag to part ' + part() : 'Add a tag'"
        placeholder="Add a tag"
        [value]="text()"
        (input)="type($event)" />
      @if (problem(); as message) {
        <p class="text-danger" role="alert">{{ message }}</p>
      }
      @if (name()) {
        <div class="flex flex-wrap gap-2">
          @for (option of matches(); track option.id) {
            <button
              rnfButton
              type="button"
              variant="secondary"
              class="max-w-full [overflow-wrap:anywhere]"
              [attr.aria-label]="
                part() ? 'Add ' + option.label + ' to part ' + part() : null
              "
              (click)="add({ id: option.id, name: option.label })">
              {{ option.label }}
            </button>
          }
          @if (isNew()) {
            <button
              rnfButton
              type="button"
              variant="ghost"
              class="max-w-full [overflow-wrap:anywhere]"
              [disabled]="creating()"
              [attr.aria-label]="
                part() ? 'Create “' + name() + '” for part ' + part() : null
              "
              (click)="create()">
              Create “{{ name() }}”
            </button>
          }
        </div>
      }
    </fieldset>
  `,
})
export class TagEditor {
  private readonly reference = inject(ReferenceData);
  private readonly field =
    viewChild.required<ElementRef<HTMLInputElement>>('field');

  readonly chosen = model.required<TransactionTag[]>();
  /** The number of the part, which each control's name then says. */
  readonly part = input<number>();
  protected readonly text = signal('');
  protected readonly creating = signal(false);
  protected readonly problem = signal<string | null>(null);

  protected readonly name = computed(() => this.text().trim());

  protected readonly matches = computed(() => {
    const part = this.name().toLowerCase();
    const taken = new Set(this.chosen().map((tag) => tag.id));
    return this.reference
      .tags()
      .filter(
        (tag) => !taken.has(tag.id) && tag.label.toLowerCase().includes(part),
      );
  });

  protected readonly isNew = computed(() => {
    const name = this.name().toLowerCase();
    return ![
      ...this.reference.tags().map((tag) => tag.label),
      ...this.chosen().map((tag) => tag.name),
    ].some((other) => other.toLowerCase() === name);
  });

  protected type(event: Event): void {
    this.text.set((event.target as HTMLInputElement).value);
    this.problem.set(null);
  }

  protected add(tag: TransactionTag): void {
    this.chosen.update((tags) => [...tags, tag]);
    this.text.set('');
    // The button that was pressed is gone, so the focus needs a place.
    this.field().nativeElement.focus();
  }

  protected remove(id: number): void {
    this.chosen.update((tags) => tags.filter((tag) => tag.id !== id));
    this.field().nativeElement.focus();
  }

  protected async create(): Promise<void> {
    this.creating.set(true);
    this.problem.set(null);
    try {
      const { data } = await createTag({
        body: { name: this.name() },
        throwOnError: true,
      });
      this.add({ id: data.id, name: data.name });
      this.reference.reloadTags();
    } catch (error) {
      this.problem.set(problemMessage(error));
    } finally {
      this.creating.set(false);
    }
  }
}
