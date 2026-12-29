import { BreakpointObserver } from '@angular/cdk/layout';
import { HttpTestingController } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { By } from '@angular/platform-browser';
import { Router } from '@angular/router';
import { of } from 'rxjs';
import { answerAll, Answer, Failure } from '../../shared/testing/api-stub';
import {
  hrefOf,
  openPage,
  setUpPage,
  textOf,
} from '../../shared/testing/page-host';
import { Chart } from '../../shared/ui/chart';
import { OverviewPage } from './overview-page';

const metrics = (values: Record<string, number> = {}) => ({
  grossSpendMinor: 0,
  refundsMinor: 0,
  netSpendMinor: 0,
  nonSpendActivityMinor: 0,
  incomeMinor: 0,
  financingCostMinor: 0,
  reviewCount: 0,
  otherCount: 0,
  otherOutflowMinor: 0,
  ...values,
});

const current = metrics({
  grossSpendMinor: 110000,
  refundsMinor: 10000,
  netSpendMinor: 100000,
  incomeMinor: 300000,
  financingCostMinor: 1100,
  reviewCount: 2,
  otherCount: 3,
  otherOutflowMinor: 4500,
});

const items = (count: number, name: string) =>
  Array.from({ length: count }, (_, i) => ({
    key: i + 1,
    label: `${name} ${i + 1}`,
    amountMinor: 1000 * (count - i),
  }));

const previousPeriod = { from: '2025-09-16', to: '2025-12-15' };

const category = (
  key: number | null,
  label: string,
  amountMinor: number,
  previousMinor: number | null,
) => ({ key, label, amountMinor, previousMinor, differenceMinor: null });

const changes = {
  currency: 'USD',
  items: [
    category(6, 'Travel', 40000, 25000),
    category(null, 'Uncategorized', 1000, 4000),
    category(4, 'Food', 9000, 7000),
  ],
  movers: [
    { key: 6, label: 'Travel', amountMinor: 40000, differenceMinor: 15000 },
    {
      key: null,
      label: 'Uncategorized',
      amountMinor: 1000,
      differenceMinor: -3000,
    },
    { key: 4, label: 'Food', amountMinor: 9000, differenceMinor: 2000 },
  ],
  restDifferenceMinor: 6000,
  previousPeriod,
};

/** Days from `from`, each a cumulative `step` above the one before. */
const points = (from: string, days: number, step: number) =>
  Array.from({ length: days }, (_, i) => ({
    date: new Date(Date.parse(from) + i * 86_400_000)
      .toISOString()
      .slice(0, 10),
    amountMinor: step * (i + 1),
  }));

const pace = (current: number, previous: number | null) => ({
  currency: 'USD',
  current: points('2026-03-01', current, 1000),
  previous: previous === null ? null : points('2026-02-01', previous, 500),
});

/** March 2025 to February 2026. */
const monthly = {
  currency: 'USD',
  items: Array.from({ length: 12 }, (_, i) => ({
    month: new Date(Date.UTC(2025, 2 + i, 1)).toISOString().slice(0, 10),
    netSpendMinor: 100 * (i + 1),
    incomeMinor: 100 * (i + 1) + 50,
  })),
};

const answer: Answer = (path, query) => {
  switch (path) {
    case '/v1/categories':
      return {
        items: [{ id: 4, name: 'Food', children: [{ id: 5, name: 'Dining' }] }],
      };
    case '/v1/accounts':
      return {
        items: [
          { id: 1, name: 'Everyday', accountType: 'checking' },
          { id: 2, name: 'Card', accountType: 'credit_card' },
        ],
      };
    case '/v1/people':
      return { items: [] };
    case '/v1/review':
      return {
        currency: 'USD',
        items: [],
        counts: {
          unclassified: 7,
          import_collision: 2,
          ambiguous_transfer: 0,
        },
      };
    case '/v1/analytics/summary':
      return {
        currency: 'USD',
        current,
        previous: metrics({
          netSpendMinor: 80000,
          grossSpendMinor: 125000,
          incomeMinor: 200000,
        }),
        previousPeriod,
      };
    case '/v1/analytics/pace':
      return pace(30, 30);
    case '/v1/analytics/monthly':
      return monthly;
    case '/v1/analytics/changes':
      return changes;
    case '/v1/analytics/breakdown':
      return { currency: 'USD', items: items(9, 'Merchant') };
    case '/v1/analytics/fees':
      return {
        byAccount: [
          { transactionType: 'interest', key: 1, transactionIds: [11] },
          { transactionType: 'fee', key: 1, transactionIds: [12] },
          { transactionType: 'fee', key: 2, transactionIds: [13] },
        ],
      };
    default:
      return {
        currency: 'USD',
        items: [
          {
            id: 41,
            date: '2026-02-03',
            amountMinor: -25000,
            matchingMinor: -25000,
            merchantName: 'Mart',
            description: 'MART 0001',
            accountName: 'Card',
          },
        ],
      };
  }
};

describe('OverviewPage', () => {
  let fixture: ComponentFixture<unknown>;
  let el: HTMLElement;
  let http: HttpTestingController;
  let seen: string[];

  let wide: boolean;

  beforeEach(() => {
    wide = true;
    vi.stubGlobal(
      'ResizeObserver',
      class {
        observe = vi.fn();
        unobserve = vi.fn();
        disconnect = vi.fn();
      },
    );
    setUpPage('overview', OverviewPage);
    TestBed.overrideProvider(BreakpointObserver, {
      useValue: { observe: () => of({ matches: wide }) },
    });
    http = TestBed.inject(HttpTestingController);
  });

  afterEach(() => vi.unstubAllGlobals());

  const render = async (url = '/overview?period=3m', reply = answer) => {
    fixture = await openPage(url);
    el = fixture.nativeElement as HTMLElement;
    seen = await answerAll(http, reply);
    await fixture.whenStable();
  };
  const region = (name: string) =>
    el.querySelector(`[data-testid="${name}"]`) as HTMLElement;

  it('shows five figures from the API with their change', async () => {
    await render();
    const cards = [...region('figures').querySelectorAll('app-kpi-card')].map(
      textOf,
    );
    expect(cards).toHaveLength(5);
    expect(cards[0]).toContain('Net spend');
    expect(cards[0]).toContain('$1,000.00');
    expect(cards[0]).toContain('↑ 25% more than the previous period');
    expect(cards[1]).toContain('↓ 12% less than the previous period');
    expect(cards[2]).toContain('↑ 50% more than the previous period');
    expect(cards[3]).toContain('none before');
    expect(cards[4]).toContain('$11.00');
    expect(
      region('figures').querySelectorAll(
        '[class~="text-(--app-accent-2-text)"]',
      ),
    ).toHaveLength(1);
    expect(region('figures').querySelectorAll('.text-danger')).toHaveLength(0);
  });

  it('links each figure to exactly its transactions', async () => {
    await render();
    expect(hrefOf(el, 'Net spend $1,000.00')).toBe(
      '/transactions?period=3m&type=purchase&type=fee&type=interest&type=cash_advance&type=refund&status=unassigned&status=posted',
    );
    expect(hrefOf(el, 'Income $3,000.00')).toBe(
      '/transactions?period=3m&type=income&status=unassigned&status=posted',
    );
    // Card fees and all interest, not the fee on the checking account.
    expect(hrefOf(el, 'Financing cost')).toBe(
      '/transactions?period=3m&status=unassigned&status=posted&ids=11&ids=13',
    );
  });

  it('filters every figure by the tag in the URL', async () => {
    await render('/overview?period=3m&tagId=1');
    const asked = seen.filter((url) => url.startsWith('/v1/analytics/'));
    expect(asked.length).toBeGreaterThan(0);
    for (const url of asked) expect(url).toContain('tagId=1');
    expect(
      [...el.querySelectorAll('button')].map((b) => b.textContent?.trim()),
    ).toContain('Tags');
  });

  it('states the spend and names what drove it', async () => {
    await render();
    expect(textOf(region('headline')).trim()).toBe(
      'Net spend is $1,000.00, 25% more than in Sep 16, 2025 – Dec 15, 2025. Most of the change is Travel.',
    );
  });

  it('asks for the changes by top category', async () => {
    await render();
    const asked = seen.find((url) => url.startsWith('/v1/analytics/changes'));
    expect(asked).toContain('dimension=top_category');
    expect(asked).toContain('measure=net');
    expect(asked).toContain('movers=3');
    expect(asked).toContain('from=2025-12-01');
  });

  it('links what changed to the transactions behind it', async () => {
    await render();
    const changed = region('changed');
    const net =
      'type=purchase&type=fee&type=interest&type=cash_advance&type=refund&status=unassigned&status=posted';
    expect(hrefOf(changed, 'Previous period')).toBe(
      `/transactions?from=2025-09-16&to=2025-12-15&${net}`,
    );
    expect(hrefOf(changed, 'This period')).toBe(
      `/transactions?period=3m&${net}`,
    );
    expect(hrefOf(changed, 'Travel')).toBe(
      `/transactions?period=3m&categoryId=6&${net}`,
    );
    expect(hrefOf(changed, 'Uncategorized')).toBe(
      `/transactions?period=3m&${net}&uncategorized=true`,
    );
    expect(textOf(changed)).toContain('Everything else');
    expect(hrefOf(changed, 'Everything else')).toBeUndefined();
  });

  it('shows an empty period beside a previous one with figures', async () => {
    await render('/overview', (path, query) =>
      path === '/v1/analytics/summary'
        ? {
            currency: 'USD',
            current: metrics(),
            previous: metrics({ netSpendMinor: 5000, grossSpendMinor: 5000 }),
            previousPeriod,
          }
        : answer(path, query),
    );
    expect(textOf(region('headline'))).toContain('100% less than in');
    expect(region('figures')).not.toBeNull();
    expect(region('changed')).not.toBeNull();
    expect(textOf(el)).not.toContain('Import a statement');
  });

  it('says what is waiting, in place of the notice', async () => {
    await render();
    expect(region('notice')).toBeNull();
    const tile = region('attention');
    expect(hrefOf(tile, 'suspected duplicates')).toBe(
      '/transactions?period=3m&status=review',
    );
    expect(hrefOf(tile, 'no known type')).toContain('period=3m');
    expect(hrefOf(tile, 'no known type')).toContain('type=other');
    expect(hrefOf(tile, 'Unclassified')).toBe('/review?kind=unclassified');
    expect(hrefOf(tile, 'Possible duplicates')).toBe(
      '/review?kind=import_collision',
    );
    expect(hrefOf(tile, 'Unclear transfers')).toBeUndefined();
  });

  const bare: Answer = (path, query) =>
    path === '/v1/analytics/summary'
      ? {
          currency: 'USD',
          current: metrics({ reviewCount: 2 }),
          previous: metrics(),
          previousPeriod,
        }
      : answer(path, query);

  it('is empty without figures, whatever the counts, and keeps the tile', async () => {
    await render('/overview', bare);
    expect(textOf(el)).toContain('Import a statement');
    expect(region('figures')).toBeNull();
    const tiles = el.querySelectorAll('[data-testid="attention"]');
    expect(tiles).toHaveLength(1);
    expect(textOf(tiles[0])).toContain('suspected duplicates');
    expect(textOf(tiles[0])).toContain('Unclassified');
  });

  const NET =
    'type=purchase&type=fee&type=interest&type=cash_advance&type=refund&status=unassigned&status=posted';
  const chart = (name: string) =>
    fixture.debugElement
      .queryAll(By.directive(Chart))
      .find((found) => region(name).contains(found.nativeElement as Node))
      ?.componentInstance as Chart;
  const withPace = (current: number, previous: number | null) =>
    render('/overview', (path, query) =>
      path === '/v1/analytics/pace'
        ? pace(current, previous)
        : answer(path, query),
    );

  it('makes the same requests for every period', async () => {
    const asked = (urls: string[]) =>
      urls
        .map((url) => url.split('?')[0])
        .filter((path) => /analytics|transactions/.test(path))
        .sort();
    const paths = [
      '/v1/analytics/breakdown',
      '/v1/analytics/changes',
      '/v1/analytics/fees',
      '/v1/analytics/monthly',
      '/v1/analytics/pace',
      '/v1/analytics/summary',
      '/v1/transactions',
    ];
    await render('/overview');
    expect(asked(seen)).toEqual(paths);
    await TestBed.inject(Router).navigateByUrl('/overview?period=all');
    const all = await answerAll(http, answer);
    await fixture.whenStable();
    expect(asked(all)).toEqual(paths);
  });

  it('ranks the merchants', async () => {
    await render();
    expect(region('merchants').querySelectorAll('li')).toHaveLength(8);
    expect(hrefOf(region('merchants'), 'Merchant 1')).toContain('merchantId=1');
  });

  it('links each category and all of them to Spending', async () => {
    await render('/overview');
    const categories = region('categories');
    expect(hrefOf(categories, 'Travel')).toBe(
      `/transactions?categoryId=6&period=this-month&${NET}`,
    );
    expect(hrefOf(categories, 'Uncategorized')).toBe(
      `/transactions?period=this-month&${NET}&uncategorized=true`,
    );
    expect(hrefOf(categories, 'All 3 categories in Spending')).toBe(
      '/spending?period=this-month',
    );
  });

  it.each([
    [
      30,
      30,
      '$300.00 by day 30, against $150.00 in the previous period by the same day.',
    ],
    [
      30,
      31,
      '$300.00 by day 30, against $150.00 in the previous period by the same day.',
    ],
    [
      30,
      28,
      '$300.00 by day 30, against $140.00 in the previous period by its last day, day 28.',
    ],
    [30, null, '$300.00 by day 30.'],
  ])('describes a pace of %i days against %s', async (days, before, text) => {
    await withPace(days, before);
    expect(chart('pace').label()).toBe(`Spend pace: ${text}`);
    expect(chart('pace').series()).toHaveLength(before === null ? 1 : 2);
  });

  it('draws both lines from their first day', async () => {
    await withPace(30, 31);
    const drawn = chart('pace');
    expect(drawn.categories()).toHaveLength(31);
    expect(drawn.categories()[0].label).toBe('Day 1');
    expect(
      drawn.series().map((s) => [s.key, s.label, s.values[0], s.values.length]),
    ).toEqual([
      ['current', 'This period', 1000, 30],
      ['previous', 'Previous period', 500, 31],
    ]);
    expect(region('pace').querySelector('table')).toBeNull();
  });

  it('says when there is no pace to draw', async () => {
    await withPace(0, null);
    expect(region('pace').querySelector('app-chart')).toBeNull();
    expect(textOf(region('pace'))).toContain('No spending to draw.');
  });

  it.each([
    ['current', '2026-03-03'],
    ['previous', '2026-02-03'],
  ])('opens the day of a point on the %s line', async (seriesKey, day) => {
    await withPace(30, 28);
    const drawn = chart('pace');
    drawn.datumClick.emit({
      categoryKey: drawn.categories()[2].key,
      seriesKey,
    });
    await fixture.whenStable();
    expect(decodeURIComponent(TestBed.inject(Router).url)).toBe(
      `/transactions?from=${day}&to=${day}&${NET}`,
    );
  });

  it.each([
    [true, 12, 'Mar 2025'],
    [false, 6, 'Sep 2025'],
  ])('draws the months on a wide screen: %s', async (isWide, count, first) => {
    wide = isWide;
    await render('/overview?from=2025-09-10&to=2026-02-20');
    const months = region('months');
    expect(months.querySelectorAll('details tbody tr')).toHaveLength(count);
    expect(textOf(months)).toContain(`The ${count} months to Feb 2026`);
    expect(chart('months').categories()).toHaveLength(count);
    expect(chart('months').categories()[0].label).toBe(first);
    expect(
      chart('months')
        .series()
        .map((s) => s.key),
    ).toEqual(['net', 'income']);
    // The whole month, whatever part of it the period covers.
    expect(hrefOf(months, '$12.00')).toContain('from=2026-02-01&to=2026-02-28');
    expect(hrefOf(months, '$12.50')).toContain('type=income');
    expect(hrefOf(months, '$7.00')).toContain('from=2025-09-01&to=2025-09-30');
  });

  it('opens the month of a clicked bar', async () => {
    await render();
    const drawn = chart('months');
    drawn.datumClick.emit({
      categoryKey: drawn.categories()[11].key,
      seriesKey: 'income',
    });
    await fixture.whenStable();
    expect(decodeURIComponent(TestBed.inject(Router).url)).toBe(
      '/transactions?from=2026-02-01&to=2026-02-28&type=income&status=unassigned&status=posted',
    );
  });

  it('lists the largest transactions', async () => {
    await render();
    expect(textOf(region('largest'))).toContain('$250.00');
    expect(hrefOf(region('largest'), 'Mart')).toContain('ids=41');
    expect(seen.find((url) => url.startsWith('/v1/transactions'))).toContain(
      'sort=amount',
    );
  });

  it('lists the largest transactions by what matches', async () => {
    await render('/overview?period=3m', (path, query) =>
      path === '/v1/transactions'
        ? {
            currency: 'USD',
            items: [
              {
                id: 42,
                date: '2026-02-03',
                amountMinor: -25000,
                matchingMinor: -4000,
                isSplit: true,
                merchantName: 'Depot',
                description: 'DEPOT 0001',
                accountName: 'Card',
              },
            ],
          }
        : answer(path, query),
    );
    expect(textOf(region('largest'))).toContain('$40.00');
    expect(textOf(region('largest'))).not.toContain('$250.00');
  });

  it('says what to do when there is nothing', async () => {
    await render('/overview', (path, query) =>
      path === '/v1/analytics/summary'
        ? {
            currency: 'USD',
            current: metrics(),
            previous: metrics(),
            previousPeriod,
          }
        : path === '/v1/analytics/fees'
          ? { byAccount: [] }
          : path === '/v1/analytics/pace'
            ? pace(0, 0)
            : path === '/v1/analytics/monthly'
              ? monthly
              : path === '/v1/analytics/changes'
                ? { ...changes, movers: [], restDifferenceMinor: 0 }
                : path.startsWith('/v1/analytics')
                  ? { currency: 'USD', items: [] }
                  : answer(path, query),
    );
    expect(textOf(el)).toContain('Import a statement');
    expect(region('figures')).toBeNull();
  });

  it('shows a problem and retries', async () => {
    await render('/overview', (path, query) =>
      path === '/v1/analytics/summary'
        ? new Failure('database is away')
        : answer(path, query),
    );
    expect(el.querySelector('[role="alert"]')?.textContent).toContain(
      'database is away',
    );
    [...el.querySelectorAll('button')]
      .find((b) => b.textContent?.trim() === 'Retry')
      ?.click();
    await answerAll(http, answer);
    await fixture.whenStable();
    expect(region('figures')).not.toBeNull();
    expect(region('attention')).not.toBeNull();
  });

  it('shows no tile after a failure', async () => {
    await render('/overview', (path, query) =>
      path === '/v1/analytics/summary'
        ? new Failure('database is away')
        : answer(path, query),
    );
    expect(region('attention')).toBeNull();
  });

  it('names the chosen category from the category tree', async () => {
    await render('/overview?categoryId=5');
    expect(textOf(el)).toContain('Category: Dining');
  });
});
