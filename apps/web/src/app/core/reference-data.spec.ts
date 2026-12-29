import { provideHttpClient, withFetch } from '@angular/common/http';
import {
  HttpTestingController,
  provideHttpClientTesting,
} from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { Answer, answerAll, Failure } from '../shared/testing/api-stub';
import { provideApiClient } from './api-client';
import { ReferenceData } from './reference-data';

describe('ReferenceData', () => {
  const start = () => {
    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(withFetch()),
        provideHttpClientTesting(),
        ...provideApiClient(),
      ],
    });
    const data = TestBed.inject(ReferenceData);
    TestBed.tick();
    return { data, http: TestBed.inject(HttpTestingController) };
  };
  const tagged: Answer = (path) =>
    path === '/v1/tags'
      ? { items: [{ id: 9, name: 'Alps', slug: 'alps', transactionCount: 1 }] }
      : path === '/v1/people'
        ? { items: [{ id: 3, name: 'Sam' }] }
        : { items: [] };

  it('loads the accounts, people and categories once, as filter options', async () => {
    const { data, http } = start();
    const seen = await answerAll(http, (path) =>
      path === '/v1/accounts'
        ? {
            items: [
              {
                id: 1,
                name: 'Everyday',
                institution: 'Bank A',
                accountType: 'checking',
              },
              {
                id: 2,
                name: 'Card',
                institution: 'Bank B',
                accountType: 'credit_card',
              },
            ],
          }
        : path === '/v1/categories'
          ? {
              items: [
                {
                  id: 4,
                  name: 'Food',
                  children: [{ id: 5, name: 'Dining' }],
                },
              ],
            }
          : tagged(path, new URLSearchParams()),
    );

    expect(seen.sort()).toEqual([
      '/v1/accounts',
      '/v1/categories',
      '/v1/people',
      '/v1/tags',
    ]);
    expect(data.tags()).toEqual([{ id: 9, label: 'Alps' }]);
    expect(data.categories()).toEqual([
      { id: 4, label: 'Food', group: 'Food' },
      { id: 5, label: 'Dining', group: 'Food' },
    ]);
    expect(data.accounts()).toEqual([
      { id: 1, label: 'Everyday', group: 'Bank A' },
      { id: 2, label: 'Card', group: 'Bank B' },
    ]);
    expect(data.people()).toEqual([{ id: 3, label: 'Sam' }]);
    expect([...data.creditCardIds()]).toEqual([2]);
  });

  it('keeps the other lists when the tags fail', async () => {
    const { data, http } = start();
    await answerAll(http, (path, query) =>
      path === '/v1/tags'
        ? new Failure('database is away')
        : tagged(path, query),
    );

    expect(data.tags()).toEqual([]);
    expect(data.people()).toEqual([{ id: 3, label: 'Sam' }]);
    expect(data.problem()).toBeNull();
    expect(data.loading()).toBe(false);
  });

  it('reloads only the tags', async () => {
    const { data, http } = start();
    await answerAll(http, tagged);
    data.reloadTags();
    TestBed.tick();

    expect(await answerAll(http, tagged)).toEqual(['/v1/tags']);
  });
});
