import {
  Component,
  computed,
  inject,
  linkedSignal,
  resource,
  signal,
} from '@angular/core';
import { problemMessage } from '@rn-forge/ng/core';
import { RnfButton } from '@rn-forge/ng-tailwind';
import {
  createImport,
  ImportOutcome,
  listImports,
  PageImportJob,
} from '../../api/client';
import { ReferenceData } from '../../core/reference-data';
import { formatDate } from '../../shared/date';
import { LoadState } from '../../shared/ui/load-state';
import { PageHeader } from '../../shared/ui/page-header';

interface Upload {
  key: number;
  file: File;
  accountId: number;
  state: 'waiting' | 'uploading' | 'done' | 'failed';
  text: string;
}

/** Uploads statement files into one account and lists what was imported. */
@Component({
  selector: 'app-import-page',
  imports: [LoadState, PageHeader, RnfButton],
  templateUrl: './import-page.html',
})
export class ImportPage {
  protected readonly reference = inject(ReferenceData);
  protected readonly formatDate = formatDate;

  /** The only account, until another is chosen. */
  protected readonly accountId = linkedSignal<number | null>(() => {
    const accounts = this.reference.accounts();
    return accounts.length === 1 ? accounts[0].id : null;
  });

  protected readonly uploads = signal<Upload[]>([]);
  protected readonly dragging = signal(false);
  private uploading = false;
  private keys = 0;

  protected readonly history = resource({
    loader: async () => (await listImports({ throwOnError: true })).data,
  });
  private readonly shown = linkedSignal<PageImportJob | undefined>(() =>
    this.history.hasValue() ? this.history.value() : undefined,
  );
  protected readonly jobs = computed(() => this.shown()?.items ?? []);
  protected readonly more = computed(() => !!this.shown()?.nextPageToken);
  protected readonly moreProblem = signal<string | null>(null);
  protected readonly historyProblem = computed(() => {
    const error = this.history.error();
    return error ? problemMessage(error) : null;
  });

  protected choose(event: Event): void {
    const value = Number((event.target as HTMLSelectElement).value);
    this.accountId.set(value || null);
  }

  protected pick(input: HTMLInputElement): void {
    this.add([...(input.files ?? [])]);
    // So that choosing the same file again is noticed.
    input.value = '';
  }

  protected drop(event: DragEvent): void {
    event.preventDefault();
    this.dragging.set(false);
    this.add(Array.from(event.dataTransfer?.files ?? []));
  }

  protected dragOver(event: DragEvent): void {
    // Without this the browser opens a dropped file instead.
    event.preventDefault();
    this.dragging.set(true);
  }

  protected async loadMore(): Promise<void> {
    const pageToken = this.shown()?.nextPageToken;
    if (!pageToken) return;
    this.moreProblem.set(null);
    try {
      const { data } = await listImports({
        query: { pageToken },
        throwOnError: true,
      });
      this.shown.update(
        (page) => page && { ...data, items: [...page.items, ...data.items] },
      );
    } catch (error) {
      this.moreProblem.set(problemMessage(error));
    }
  }

  private add(files: File[]): void {
    const accountId = this.accountId();
    if (accountId === null) return;
    this.uploads.update((uploads) => [
      ...uploads,
      ...files.map((file) => ({
        key: this.keys++,
        file,
        accountId,
        state: 'waiting' as const,
        text: 'Waiting',
      })),
    ]);
    void this.uploadWaiting();
  }

  /** Uploads the waiting files one at a time; a failure does not stop it. */
  private async uploadWaiting(): Promise<void> {
    if (this.uploading) return;
    this.uploading = true;
    let next: Upload | undefined;
    while ((next = this.uploads().find((item) => item.state === 'waiting'))) {
      const { key, file, accountId } = next;
      this.mark(key, 'uploading', 'Uploading');
      try {
        const { data } = await createImport({
          body: { accountId, file },
          throwOnError: true,
        });
        this.mark(key, 'done', outcomeText(data));
      } catch (error) {
        this.mark(key, 'failed', `Failed: ${problemMessage(error)}`);
      }
      this.history.reload();
    }
    this.uploading = false;
  }

  private mark(key: number, state: Upload['state'], text: string): void {
    this.uploads.update((uploads) =>
      uploads.map((item) =>
        item.key === key ? { ...item, state, text } : item,
      ),
    );
  }
}

function outcomeText(outcome: ImportOutcome): string {
  if (outcome.outcome === 'already_imported') return 'Already imported';
  if (outcome.outcome === 'restored') {
    return 'Already imported; the stored file was restored';
  }
  const review = outcome.rowsReview ? `, ${outcome.rowsReview} to review` : '';
  return (
    `Imported: ${outcome.rowsNew} new, ${outcome.rowsMatched} matched, ` +
    `${outcome.rowsDuplicate} duplicate, ${outcome.rowsSkipped} skipped` +
    review
  );
}
