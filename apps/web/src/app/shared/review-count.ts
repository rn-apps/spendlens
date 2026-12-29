import {
  computed,
  DestroyRef,
  inject,
  Injectable,
  signal,
} from '@angular/core';
import { getReview, Review, ReviewItem } from '../api/client';
import { client } from '../api/client/client.gen';

/** The kinds of item in the queue, in the order they are shown. */
export const REVIEW_KINDS: readonly {
  value: ReviewItem['kind'];
  label: string;
}[] = [
  { value: 'unclassified', label: 'Unclassified' },
  { value: 'ambiguous_transfer', label: 'Unclear transfers' },
  { value: 'unmatched_card_payment', label: 'Card payments' },
  { value: 'import_collision', label: 'Possible duplicates' },
  { value: 'reconciliation_exception', label: 'Statement differences' },
];

/**
 * How many items wait for review: loaded at start and after each import, and
 * again on `refresh`. `null` while unknown or after a failure.
 */
@Injectable({ providedIn: 'root' })
export class ReviewCount {
  private readonly value = signal<Review['counts'] | null>(null);
  /** The items by kind. */
  readonly counts = this.value.asReadonly();
  readonly total = computed(() => {
    const counts = this.value();
    return (
      counts && Object.values(counts).reduce((sum, count) => sum + count, 0)
    );
  });
  private latest = 0;

  constructor() {
    const imported = client.interceptors.response.use((response, request) => {
      // Only a successful response reaches an interceptor.
      if (request.method === 'POST' && request.url.endsWith('/v1/imports')) {
        void this.refresh();
      }
      return response;
    });
    inject(DestroyRef).onDestroy(() =>
      client.interceptors.response.eject(imported),
    );
    void this.refresh();
  }

  async refresh(): Promise<void> {
    const call = ++this.latest;
    let counts: Review['counts'] | null = null;
    try {
      const { data } = await getReview({
        query: { limit: 1 },
        throwOnError: true,
      });
      counts = data.counts;
    } catch {
      // The navigation shows no count.
    }
    // An earlier request may answer after a later one.
    if (call === this.latest) this.value.set(counts);
  }
}
