import { HttpTestingController } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { answerAll, Answer, Failure } from '../../shared/testing/api-stub';
import {
  hrefOf,
  openPage,
  setUpPage,
  textOf,
} from '../../shared/testing/page-host';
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

const changes = {
  currency: 'USD',
  items: [],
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
    case '/v1/analytics/summary':
      return query.get('from') === '2026-02-01'
        ? {
            currency: 'USD',
            current: metrics({ netSpendMinor: 7000, incomeMinor: 9000 }),
            previous: null,
            previousPeriod: null,
          }
        : {
            currency: 'USD',
            current,
            previous: metrics({
              netSpendMinor: 80000,
              grossSpendMinor: 125000,
              incomeMinor: 200000,
            }),
            previousPeriod,
          };
    case '/v1/analytics/changes':
      return changes;
    case '/v1/analytics/breakdown':
      return {
        currency: 'USD',
        items:
          query.get('dimension') === 'top_category'
            ? [
                ...items(9, 'Category'),
                { key: null, label: 'Uncategorized', amountMinor: 1 },
              ]
            : query.get('dimension') === 'merchant'
              ? items(9, 'Merchant')
              : [{ key: '2026-01-01', label: '2026-01', amountMinor: 1 }],
      };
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

  beforeEach(() => {
    vi.stubGlobal(
      'ResizeObserver',
      class {
        observe = vi.fn();
        unobserve = vi.fn();
        disconnect = vi.fn();
      },
    );
    setUpPage('overview', OverviewPage);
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

  it('says what is waiting', async () => {
    await render();
    expect(hrefOf(region('notice'), '2 suspected duplicates')).toBe(
      '/transactions?period=3m&status=review',
    );
    expect(
      hrefOf(region('notice'), 'Not counted: 3 with no known type'),
    ).toContain('type=other');
  });

  it('asks for each month and links its figures', async () => {
    await render();
    expect(
      seen.filter(
        (url) => url.includes('/summary') && url.includes('from=2026-02-01'),
      ),
    ).toHaveLength(1);
    const months = region('months');
    expect(textOf(months)).toContain('Feb 2026');
    expect(hrefOf(months, '$70.00')).toContain('from=2026-02-01&to=2026-02-28');
    expect(hrefOf(months, '$90.00')).toContain('type=income');
  });

  it('ranks the top eight categories and merchants', async () => {
    await render();
    const categories = region('categories');
    expect(categories.querySelectorAll('li')).toHaveLength(8);
    expect(hrefOf(categories, 'Category 1')).toContain('categoryId=1');
    expect(region('merchants').querySelectorAll('li')).toHaveLength(8);
    expect(hrefOf(region('merchants'), 'Merchant 1')).toContain('merchantId=1');
  });

  it('lists the largest transactions', async () => {
    await render();
    expect(textOf(region('largest'))).toContain('$250.00');
    expect(hrefOf(region('largest'), 'Mart')).toContain('ids=41');
    expect(seen.find((url) => url.startsWith('/v1/transactions'))).toContain(
      'sort=amount',
    );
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
  });

  it('names the chosen category from the category tree', async () => {
    await render('/overview?categoryId=5');
    expect(textOf(el)).toContain('Category: Dining');
  });
});
