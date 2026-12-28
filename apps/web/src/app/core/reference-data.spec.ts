import { provideHttpClient, withFetch } from '@angular/common/http';
import {
  HttpTestingController,
  provideHttpClientTesting,
} from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { answerAll } from '../shared/testing/api-stub';
import { provideApiClient } from './api-client';
import { ReferenceData } from './reference-data';

describe('ReferenceData', () => {
  it('loads the accounts, people and categories once, as filter options', async () => {
    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(withFetch()),
        provideHttpClientTesting(),
        ...provideApiClient(),
      ],
    });
    const data = TestBed.inject(ReferenceData);
    TestBed.tick();
    const seen = await answerAll(
      TestBed.inject(HttpTestingController),
      (path) =>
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
            : { items: [{ id: 3, name: 'Sam' }] },
    );

    expect(seen.sort()).toEqual([
      '/v1/accounts',
      '/v1/categories',
      '/v1/people',
    ]);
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
});
