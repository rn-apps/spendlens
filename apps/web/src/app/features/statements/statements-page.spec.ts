import { HttpTestingController } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { answerAll, Answer, Failure } from '../../shared/testing/api-stub';
import {
  hrefOf,
  openPage,
  setUpPage,
  textOf,
} from '../../shared/testing/page-host';
import { StatementsPage } from './statements-page';

const statement = {
  accountId: 1,
  accountName: 'Card',
  openingBalanceMinor: 0,
  closingBalanceMinor: 500,
  exceptions: [],
};
const statements = [
  {
    ...statement,
    id: 1,
    periodStart: '2025-12-05',
    periodEnd: '2026-01-04',
    state: 'reconciled',
  },
  {
    ...statement,
    id: 2,
    periodStart: '2026-02-05',
    periodEnd: '2026-03-04',
    state: 'exception',
    closingBalanceMinor: null,
    exceptions: [
      {
        id: 7,
        term: 'cash_advances',
        expectedMinor: 500,
        actualMinor: 200,
        status: 'open',
        resolutionNote: null,
      },
    ],
  },
  {
    ...statement,
    id: 3,
    accountId: 2,
    accountName: 'Checking',
    periodStart: '2026-01-01',
    periodEnd: '2026-01-31',
    state: 'awaiting_rows',
  },
];
const coverage = [
  {
    accountId: 1,
    accountName: 'Card',
    months: [
      { month: '2026-01', covered: true },
      { month: '2026-02', covered: false },
      { month: '2026-03', covered: true },
    ],
  },
  { accountId: 3, accountName: 'Unused', months: [] },
];
const answer: Answer = (path) =>
  path === '/v1/statements/coverage'
    ? { items: coverage }
    : { currency: 'USD', items: statements };

describe('StatementsPage', () => {
  let fixture: ComponentFixture<unknown>;
  let el: HTMLElement;
  let http: HttpTestingController;

  beforeEach(() => {
    setUpPage('statements', StatementsPage);
    http = TestBed.inject(HttpTestingController);
  });

  const settle = async (reply = answer) => {
    await answerAll(http, reply);
    await fixture.whenStable();
  };
  const render = async (reply = answer, url = '/statements') => {
    fixture = await openPage(url);
    el = fixture.nativeElement as HTMLElement;
    await settle(reply);
  };
  const cells = () => [
    ...el.querySelectorAll('[data-testid="coverage"] tbody td'),
  ];
  const rows = () => [
    ...el.querySelectorAll('[data-testid="list"] > tbody > tr'),
  ];
  const choose = async (name: string, value: string) => {
    const select = el.querySelector(
      `select[name="${name}"]`,
    ) as HTMLSelectElement;
    select.value = value;
    select.dispatchEvent(new Event('change'));
    await fixture.whenStable();
  };

  it('has a row per account and year and labels every month', async () => {
    await render();
    expect(
      el.querySelectorAll('[data-testid="coverage"] tbody tr'),
    ).toHaveLength(1);
    expect(cells()).toHaveLength(12);
    expect(textOf(cells()[0])).toContain('● OK');
    expect(textOf(cells()[1])).toContain('○ Gap');
    expect(cells()[1].querySelector('a')).toBeNull();
    expect(textOf(cells()[2])).toContain('▲ Check');
    expect(textOf(cells()[3]).trim()).toBe('–');
    const link = hrefOf(cells()[0], 'OK');
    expect(link).toContain('accountId=1');
    expect(link).toContain('from=2025-12-05&to=2026-01-04');
  });

  it('lists statements, latest first, with exceptions and transactions', async () => {
    await render();
    expect(rows()).toHaveLength(3);
    const latest = textOf(rows()[0]);
    expect(latest).toContain('Feb 5, 2026');
    expect(latest).toContain('Does not match');
    expect(latest).toContain('Cash advances');
    expect(latest).toContain('$5.00');
    expect(latest).toContain('$2.00');
    expect(hrefOf(rows()[0], 'Transactions')).toContain(
      'from=2026-02-05&to=2026-03-04&accountId=1',
    );
  });

  it('links to a statement without the tag filter', async () => {
    await render(answer, '/statements?tagId=1');
    for (const link of [
      hrefOf(cells()[0], 'OK'),
      hrefOf(rows()[0], 'Transactions'),
    ]) {
      expect(link).toContain('accountId=');
      expect(link).not.toContain('tagId');
    }
  });

  it('shows the first statements until asked for all', async () => {
    const items = Array.from({ length: 30 }, (_, i) => ({
      ...statements[0],
      id: i + 1,
    }));
    await render((path) =>
      path === '/v1/statements/coverage'
        ? { items: coverage }
        : { currency: 'USD', items },
    );
    expect(rows()).toHaveLength(24);
    [...el.querySelectorAll('button')]
      .find((b) => b.textContent?.trim() === 'Show all 30')
      ?.click();
    await fixture.whenStable();
    expect(rows()).toHaveLength(30);
  });

  it('filters the table by account and state', async () => {
    await render();
    await choose('account', '2');
    expect(rows()).toHaveLength(1);
    await choose('state', 'exception');
    expect(rows()).toHaveLength(0);
    expect(textOf(el)).toContain('No statement matches');
    await choose('account', '');
    expect(rows()).toHaveLength(1);
  });

  it('says what to do when there is nothing', async () => {
    await render((path) =>
      path === '/v1/statements/coverage'
        ? { items: [] }
        : { currency: 'USD', items: [] },
    );
    expect(textOf(el)).toContain('Import a statement');
  });

  it('shows a problem and retries', async () => {
    await render(() => new Failure('database is away'));
    expect(el.querySelector('[role="alert"]')?.textContent).toContain(
      'database is away',
    );
    [...el.querySelectorAll('button')]
      .find((b) => b.textContent?.trim() === 'Retry')
      ?.click();
    await settle();
    expect(rows()).toHaveLength(3);
  });
});
