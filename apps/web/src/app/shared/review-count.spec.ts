import { provideHttpClient, withFetch } from '@angular/common/http';
import {
  HttpTestingController,
  provideHttpClientTesting,
} from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { createImport } from '../api/client';
import { provideApiClient } from '../core/api-client';
import { ReviewCount } from './review-count';
import { answerAll, Failure } from './testing/api-stub';

const review = {
  currency: 'USD',
  items: [],
  counts: { unclassified: 7, import_collision: 2 },
};
const tick = () => new Promise((resolve) => setTimeout(resolve));

describe('ReviewCount', () => {
  let http: HttpTestingController;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(withFetch()),
        provideHttpClientTesting(),
        ...provideApiClient(),
      ],
    });
    http = TestBed.inject(HttpTestingController);
  });

  afterEach(() => http.verify());

  it('loads the sum of the open items at start', async () => {
    const count = TestBed.inject(ReviewCount);
    expect(count.total()).toBeNull();
    await answerAll(http, () => review);
    expect(count.total()).toBe(9);
  });

  it('shows no count after a failure', async () => {
    const count = TestBed.inject(ReviewCount);
    await answerAll(http, () => review);
    void count.refresh();
    await answerAll(http, () => new Failure('away'));
    expect(count.total()).toBeNull();
  });

  it('keeps the counts by kind, and their sum', async () => {
    const count = TestBed.inject(ReviewCount);
    expect(count.counts()).toBeNull();
    await answerAll(http, () => review);
    expect(count.counts()).toEqual({ unclassified: 7, import_collision: 2 });
    expect(count.total()).toBe(9);
    void count.refresh();
    await answerAll(http, () => new Failure('away'));
    expect(count.counts()).toBeNull();
    expect(count.total()).toBeNull();
  });

  it('loads again after an import', async () => {
    TestBed.inject(ReviewCount);
    await answerAll(http, () => review);
    void createImport({
      body: { accountId: 1, file: new File(['x'], 'a.csv') },
    });
    await tick();
    http.expectOne('/v1/imports').flush({ outcome: 'imported' });
    const seen = await answerAll(http, () => review);
    expect(seen).toEqual(['/v1/review?limit=1']);
  });
});
