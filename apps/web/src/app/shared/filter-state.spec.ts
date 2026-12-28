import { TestBed } from '@angular/core/testing';
import { provideRouter, Router } from '@angular/router';
import { FilterState, PeriodKey, TODAY } from './filter-state';

describe('FilterState', () => {
  let router: Router;
  let filter: FilterState;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        provideRouter([{ path: '**', children: [] }]),
        { provide: TODAY, useValue: () => new Date(2026, 2, 15) },
      ],
    });
    router = TestBed.inject(Router);
  });

  const open = async (url: string) => {
    await router.navigateByUrl(url);
    filter = TestBed.inject(FilterState);
  };
  const settle = () => new Promise<void>((done) => setTimeout(done));

  it('defaults to the last 12 full months plus this month so far', async () => {
    await open('/overview');
    expect(filter.period()).toBe('12m');
    expect(filter.params()).toEqual({ from: '2025-03-01', to: '2026-03-15' });
  });

  it.each<[PeriodKey, object]>([
    ['this-month', { from: '2026-03-01', to: '2026-03-15' }],
    ['last-month', { from: '2026-02-01', to: '2026-02-28' }],
    ['3m', { from: '2025-12-01', to: '2026-03-15' }],
    ['6m', { from: '2025-09-01', to: '2026-03-15' }],
    ['12m', { from: '2025-03-01', to: '2026-03-15' }],
    ['ytd', { from: '2026-01-01', to: '2026-03-15' }],
    ['all', {}],
  ])('resolves the %s preset', async (period, expected) => {
    await open(`/overview?period=${period}`);
    expect(filter.period()).toBe(period);
    expect(filter.params()).toEqual(expected);
  });

  it('reads a custom range and repeated ids from the query', async () => {
    await open(
      '/overview?from=2026-01-05&to=2026-01-20&accountId=1&accountId=2&personId=3&categoryId=4&merchantId=5',
    );
    expect(filter.period()).toBe('custom');
    expect(filter.params()).toEqual({
      from: '2026-01-05',
      to: '2026-01-20',
      accountId: [1, 2],
      personId: [3],
      categoryId: [4],
      merchantId: [5],
    });
  });

  it('ignores values that are not presets, dates or ids', async () => {
    await open('/overview?period=week&from=2026-02-30&accountId=x&accountId=0');
    expect(filter.period()).toBe('12m');
    expect(filter.params()).toEqual({ from: '2025-03-01', to: '2026-03-15' });
  });

  it('round-trips changes through the URL, keeping the path', async () => {
    await open('/overview?sort=date');
    filter.setPeriod('3m');
    await settle();
    filter.setIds('accountId', [2, 7]);
    await settle();
    expect(router.url).toBe(
      '/overview?sort=date&period=3m&accountId=2&accountId=7',
    );
    expect(filter.params()).toEqual({
      from: '2025-12-01',
      to: '2026-03-15',
      accountId: [2, 7],
    });
    filter.setRange('2026-01-01', '2026-01-31');
    await settle();
    expect(filter.period()).toBe('custom');
    expect(router.url).not.toContain('period=');
    filter.setPeriod('12m');
    await settle();
    expect(router.url).toBe('/overview?sort=date&accountId=2&accountId=7');
  });

  it('starts a custom range from the dates in effect', async () => {
    await open('/overview?period=last-month');
    filter.setPeriod('custom');
    await settle();
    expect(router.url).toBe('/overview?from=2026-02-01&to=2026-02-28');
  });

  it('replaces the history entry', async () => {
    await open('/overview');
    const navigate = vi.spyOn(router, 'navigate');
    filter.setIds('personId', [1]);
    expect(navigate.mock.calls[0][1]?.replaceUrl).toBe(true);
  });

  it('clears everything but the period', async () => {
    await open('/overview?period=6m&accountId=1&merchantId=2');
    filter.clear();
    await settle();
    expect(router.url).toBe('/overview?period=6m');
  });

  it('keeps the same params object when only other query keys change', async () => {
    await open('/overview?accountId=1');
    const before = filter.params();
    await router.navigateByUrl('/overview?accountId=1&page=2');
    expect(filter.params()).toBe(before);
  });

  it('links to the transactions with parts of the filter overridden', async () => {
    await open('/overview?period=6m&accountId=1&categoryId=2');
    expect(filter.linkTo({})).toEqual({
      period: '6m',
      accountId: [1],
      categoryId: [2],
    });
    expect(
      filter.linkTo({
        from: '2026-01-01',
        to: '2026-01-31',
        categoryId: [9],
        accountId: [],
      }),
    ).toEqual({ from: '2026-01-01', to: '2026-01-31', categoryId: [9] });
    expect(filter.linkTo({ merchantId: [4] })['merchantId']).toEqual([4]);
  });
});
