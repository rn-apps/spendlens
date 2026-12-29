import { TestBed } from '@angular/core/testing';
import { provideRouter, Router } from '@angular/router';
import {
  idsQuery,
  keyFilter,
  monthRange,
  transactionsQuery,
} from './drill-down';
import { FilterState, TODAY } from './filter-state';

describe('drill-down', () => {
  const open = async (url: string) => {
    TestBed.configureTestingModule({
      providers: [
        provideRouter([{ path: '**', children: [] }]),
        { provide: TODAY, useValue: () => new Date(2026, 2, 15) },
      ],
    });
    await TestBed.inject(Router).navigateByUrl(url);
    return TestBed.inject(FilterState);
  };

  it('lists exactly the given rows, whatever the global filter', async () => {
    const filter = await open('/overview?period=3m&accountId=1');
    expect(idsQuery(filter, [4, 5])).toEqual({
      period: 'all',
      status: ['unassigned', 'posted'],
      ids: [4, 5],
    });
  });

  it('ids links drop a tag filter', async () => {
    const filter = await open('/overview?period=3m&tagId=1');
    expect(idsQuery(filter, [4])).not.toHaveProperty('tagId');
  });

  it('keeps the tag filter in a drill-down from a figure', async () => {
    const filter = await open('/overview?period=3m&tagId=1');
    expect(
      transactionsQuery(filter, keyFilter('merchant', 3, {}) ?? {}),
    ).toEqual({
      period: '3m',
      tagId: [1],
      merchantId: [3],
      status: ['unassigned', 'posted'],
    });
  });

  it('adds the types and the counted statuses to the filter', async () => {
    const filter = await open('/overview?period=3m&accountId=1');
    expect(transactionsQuery(filter, { type: ['income'] })).toEqual({
      period: '3m',
      accountId: [1],
      type: ['income'],
      status: ['unassigned', 'posted'],
    });
    expect(transactionsQuery(filter, { ids: [4], status: ['review'] })).toEqual(
      { period: '3m', accountId: [1], ids: [4], status: ['review'] },
    );
  });

  it('gives the filter of one key', () => {
    expect(keyFilter('category', 7, {})).toEqual({ categoryId: [7] });
    expect(keyFilter('category', 7, { categoryId: [7, 8] })).toEqual({
      categoryId: [7],
    });
    // A filtered subcategory stays, as it is narrower than its parent.
    expect(keyFilter('category', 7, { categoryId: [71] })).toEqual({
      categoryId: [71],
    });
    expect(keyFilter('category', null, { categoryId: [7] })).toEqual({
      categoryId: [],
      uncategorized: true,
    });
    expect(keyFilter('merchant', 3, {})).toEqual({ merchantId: [3] });
    expect(keyFilter('merchant', null, {})).toBeNull();
    expect(keyFilter('person', 2, {})).toEqual({ personId: [2] });
    expect(keyFilter('account', 5, {})).toEqual({ accountId: [5] });
  });

  it('clips a month to the filter range', () => {
    expect(monthRange('2026-02-01', {})).toEqual({
      from: '2026-02-01',
      to: '2026-02-28',
    });
    expect(
      monthRange('2026-02-01', { from: '2026-02-10', to: '2026-02-20' }),
    ).toEqual({ from: '2026-02-10', to: '2026-02-20' });
  });
});
