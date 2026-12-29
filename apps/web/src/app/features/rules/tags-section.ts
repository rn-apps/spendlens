import {
  Component,
  computed,
  effect,
  ElementRef,
  inject,
  resource,
  signal,
  viewChild,
} from '@angular/core';
import { RouterLink } from '@angular/router';
import { problemMessage } from '@rn-forge/ng/core';
import { RnfButton, RnfConfirm } from '@rn-forge/ng-tailwind';
import { deleteTag, listTags, Tag, updateTag } from '../../api/client';
import { ReferenceData } from '../../core/reference-data';
import { LoadState } from '../../shared/ui/load-state';

/** The tags, each with its count, to rename or delete. */
@Component({
  selector: 'app-tags-section',
  imports: [LoadState, RnfButton, RouterLink],
  host: { class: 'block' },
  templateUrl: './tags-section.html',
})
export class TagsSection {
  private readonly confirm = inject(RnfConfirm);
  private readonly reference = inject(ReferenceData);
  private readonly nameField =
    viewChild<ElementRef<HTMLInputElement>>('nameField');

  // Loaded here each time, because counts change on other screens.
  protected readonly data = resource({
    loader: async () => (await listTags({ throwOnError: true })).data.items,
  });

  protected readonly problem = computed(() => {
    const error = this.data.error();
    return error ? problemMessage(error) : null;
  });
  protected readonly rows = computed(() =>
    (this.data.hasValue() ? this.data.value() : []).map((tag) => ({
      ...tag,
      count: transactions(tag.transactionCount),
    })),
  );
  protected readonly empty = computed(
    () => this.data.hasValue() && !this.data.value().length,
  );

  /** The tag being renamed, with the name as typed. */
  protected readonly editing = signal<{ id: number; name: string } | null>(
    null,
  );
  protected readonly saving = signal(false);
  protected readonly outcome = signal<string | null>(null);
  protected readonly saveProblem = signal<string | null>(null);

  constructor() {
    effect(() => this.nameField()?.nativeElement.focus());
  }

  protected rename(tag: Tag): void {
    this.outcome.set(null);
    this.saveProblem.set(null);
    this.editing.set({ id: tag.id, name: tag.name });
  }

  protected typeName(event: Event): void {
    const name = (event.target as HTMLInputElement).value;
    this.editing.update((form) => form && { ...form, name });
    this.saveProblem.set(null);
  }

  protected cancel(): void {
    this.saveProblem.set(null);
    this.editing.set(null);
  }

  protected async save(event: Event): Promise<void> {
    event.preventDefault();
    const form = this.editing();
    if (!form) return;
    await this.apply('Renamed.', async () => {
      await updateTag({
        path: { tag_id: form.id },
        body: { name: form.name.trim() },
        throwOnError: true,
      });
      this.editing.set(null);
    });
  }

  protected async remove(tag: Tag): Promise<void> {
    const count = tag.transactionCount;
    const sure = await this.confirm.ask({
      title: 'Delete this tag?',
      message: count
        ? `${tag.name} is taken off ${transactions(count)}.`
        : `${tag.name} is on no transaction.`,
      confirmLabel: 'Delete',
      cancelLabel: 'Cancel',
      tone: 'danger',
    });
    if (!sure) return;
    await this.apply('Deleted.', async () => {
      await deleteTag({ path: { tag_id: tag.id }, throwOnError: true });
      if (this.editing()?.id === tag.id) this.editing.set(null);
    });
  }

  /** Sends one change, says what was done and reloads the tags. */
  private async apply(done: string, send: () => Promise<void>): Promise<void> {
    this.saving.set(true);
    this.outcome.set(null);
    this.saveProblem.set(null);
    try {
      await send();
      this.outcome.set(done);
      this.data.reload();
      this.reference.reloadTags();
    } catch (error) {
      this.saveProblem.set(problemMessage(error));
    } finally {
      this.saving.set(false);
    }
  }
}

function transactions(count: number): string {
  return `${count} ${count === 1 ? 'transaction' : 'transactions'}`;
}
