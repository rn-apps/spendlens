import { DestroyRef, inject, Injectable, signal } from '@angular/core';
import { getReview } from '../api/client';
import { client } from '../api/client/client.gen';

/**
 * How many items wait for review: loaded at start and after each import, and
 * again on `refresh`. `null` while unknown or after a failure.
 */
@Injectable({ providedIn: 'root' })
export class ReviewCount {
  private readonly value = signal<number | null>(null);
  readonly total = this.value.asReadonly();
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
    let total: number | null = null;
    try {
      const { data } = await getReview({
        query: { limit: 1 },
        throwOnError: true,
      });
      total = Object.values(data.counts).reduce((sum, count) => sum + count, 0);
    } catch {
      // The navigation shows no count.
    }
    // An earlier request may answer after a later one.
    if (call === this.latest) this.value.set(total);
  }
}
