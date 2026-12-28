import { HttpTestingController } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { Router } from '@angular/router';
import { Answer, answerAll, Failure } from '../../shared/testing/api-stub';
import {
  hrefOf,
  openPage,
  setUpPage,
  textOf,
} from '../../shared/testing/page-host';
import { TransactionsPage } from './transactions-page';

const row = (id: number, changes: object = {}) => ({
  id,
  date: '2026-02-03',
  postingDate: '2026-02-03',
  txnDate: null,
  amountMinor: -1250,
  currency: 'USD',
  transactionType: 'purchase',
  status: 'posted',
  description: `SHOP ${id}`,
  note: null,
  accountId: 1,
  accountName: 'Everyday',
  merchantId: 7,
  merchantName: `Shop ${id}`,
  categoryId: 4,
  categoryName: 'Food',
  categorySource: 'rule',
  ...changes,
});

const detail = {
  currency: 'USD',
  transaction: row(1),
  provenance: [
    {
      fileName: 'feb.csv',
      importJobId: 3,
      sourceFormat: 'csv',
      rowRef: 'line 12',
      columns: { Memo: 'card ****1234' },
    },
  ],
  transfer: null,
  history: [
    {
      actor: 'web',
      entityType: 'transaction',
      before: { category_id: null },
      after: { category_id: 4 },
      reason: null,
      occurredAt: '2026-02-04T10:00:00Z',
    },
  ],
};

let reclassified = 0;

const answer: Answer = (path, query) => {
  switch (path) {
    case '/v1/accounts':
      return { items: [{ id: 1, name: 'Everyday', institution: 'Bank A' }] };
    case '/v1/people':
      return { items: [] };
    case '/v1/categories':
      return {
        items: [
          { id: 4, name: 'Food', children: [{ id: 5, name: 'Dining' }] },
          { id: 6, name: 'Travel', children: [] },
        ],
      };
    case '/v1/transactions':
      return {
        currency: 'USD',
        items: query.get('pageToken') ? [row(3)] : [row(1), row(2)],
        nextPageToken: query.get('pageToken') ? null : 'next',
        totalCount: 3,
        sumMinor: -9999,
      };
    case '/v1/transactions/1':
      // The PATCH shares this path; its answer is told apart by its shape.
      return {
        ...detail,
        transaction: row(1, { categoryId: 5, categoryName: 'Dining' }),
        reclassified,
      };
    default:
      return { items: [] };
  }
};

describe('TransactionsPage', () => {
  let fixture: ComponentFixture<unknown>;
  let el: HTMLElement;
  let http: HttpTestingController;
  let seen: string[];

  beforeEach(() => {
    reclassified = 0;
    setUpPage('transactions', TransactionsPage);
    http = TestBed.inject(HttpTestingController);
  });

  afterEach(() => TestBed.resetTestingModule());

  const settle = async (reply = answer) => {
    seen = await answerAll(http, reply);
    await fixture.whenStable();
  };
  const render = async (url = '/transactions', reply = answer) => {
    fixture = await openPage(url);
    el = fixture.nativeElement as HTMLElement;
    await settle(reply);
  };
  const url = () => decodeURIComponent(TestBed.inject(Router).url);
  const rows = () => [...el.querySelectorAll('[data-testid="rows"] tbody tr')];
  const button = (text: string, root: ParentNode = el) =>
    [...root.querySelectorAll('button')].find(
      (b) => b.textContent?.trim() === text,
    );
  const panel = () => document.querySelector('rnf-modal') as HTMLElement;
  const listRequests = () =>
    seen.filter((u) => u.startsWith('/v1/transactions?'));
  const choose = (select: HTMLSelectElement, value: string) => {
    select.value = value;
    select.dispatchEvent(new Event('change'));
  };
  const type = (
    input: HTMLInputElement | HTMLTextAreaElement,
    value: string,
  ) => {
    input.value = value;
    input.dispatchEvent(new Event('input'));
  };

  it('lists rows with the count and total of the whole filter', async () => {
    await render();
    expect(rows()).toHaveLength(2);
    const first = textOf(rows()[0]);
    for (const text of [
      'Shop 1',
      '-$12.50',
      'Feb 3, 2026',
      'Food',
      'Everyday',
    ]) {
      expect(first).toContain(text);
    }
    expect(textOf(el)).toContain('3 transactions');
    expect(textOf(el)).toContain('-$99.99');
    // Every status is asked for unless the URL names some.
    expect(listRequests()[0]).not.toContain('status=');
  });

  it('passes a drill-down link to the API and shows it as chips', async () => {
    await render(
      '/transactions?type=fee&type=interest&status=posted&status=unassigned' +
        '&uncategorized=true&ids=1&ids=2&accountId=1&period=all',
    );
    const request = listRequests()[0];
    for (const part of [
      'type=fee',
      'type=interest',
      'status=posted',
      'status=unassigned',
      'uncategorized=true',
      'ids=1',
      'ids=2',
      'accountId=1',
    ]) {
      expect(request).toContain(part);
    }
    for (const label of [
      'Type: Fee',
      'Type: Interest',
      'Status: Posted',
      'Status: Unassigned',
      'Uncategorized only',
      '2 chosen rows',
    ]) {
      expect(
        el.querySelector(`button[aria-label="Remove ${label}"]`),
      ).not.toBeNull();
    }
    el.querySelector<HTMLButtonElement>(
      'button[aria-label="Remove Type: Fee"]',
    )?.click();
    await settle();
    expect(url()).not.toContain('type=fee');
    expect(url()).toContain('type=interest');
    el.querySelector<HTMLButtonElement>(
      'button[aria-label="Remove 2 chosen rows"]',
    )?.click();
    await settle();
    expect(url()).not.toContain('ids=');
  });

  it('sets type, uncategorized and sort in the URL', async () => {
    await render();
    choose(el.querySelector('select') as HTMLSelectElement, 'refund');
    await settle();
    expect(url()).toContain('type=refund');
    el.querySelector<HTMLInputElement>(
      '[data-testid="uncategorized"]',
    )?.click();
    await settle();
    expect(url()).toContain('uncategorized=true');
    [...el.querySelectorAll('rnf-segmented-control label')]
      .find((label) => label.textContent?.trim() === 'Amount')
      ?.querySelector('input')
      ?.click();
    await settle();
    expect(url()).toContain('sort=amount');
    expect(listRequests().slice(-1)[0]).toContain('sort=amount');
  });

  it('searches 300 ms after typing stops', async () => {
    await render();
    type(el.querySelector('input[type=search]') as HTMLInputElement, 'sho');
    await settle();
    expect(url()).not.toContain('q=');
    await new Promise((resolve) => setTimeout(resolve, 350));
    await settle();
    expect(url()).toContain('q=sho');
    expect(listRequests()[0]).toContain('q=sho');
  });

  it('appends the next page', async () => {
    await render();
    button('Load more')?.click();
    await settle();
    expect(rows()).toHaveLength(3);
    expect(listRequests()[0]).toContain('pageToken=next');
    expect(button('Load more')).toBeUndefined();
  });

  it('exports the current filter as CSV', async () => {
    await render('/transactions?type=fee&q=shop&period=all');
    const href = hrefOf(el, 'Export CSV');
    expect(href).toContain('/v1/transactions/export.csv?');
    expect(href).toContain('type=fee');
    expect(href).toContain('q=shop');
  });

  it('says what to do when there is nothing', async () => {
    await render('/transactions', (path, query) =>
      path === '/v1/transactions'
        ? {
            currency: 'USD',
            items: [],
            nextPageToken: null,
            totalCount: 0,
            sumMinor: 0,
          }
        : answer(path, query),
    );
    expect(textOf(el)).toContain('Import a statement');
  });

  it('shows a problem and retries', async () => {
    await render('/transactions', (path, query) =>
      path === '/v1/transactions'
        ? new Failure('database is away')
        : answer(path, query),
    );
    expect(el.querySelector('[role="alert"]')?.textContent).toContain(
      'database is away',
    );
    button('Retry')?.click();
    await settle();
    expect(rows()).toHaveLength(2);
  });

  it('opens a row in a panel with its source and history', async () => {
    await render();
    rows()[0].querySelector<HTMLAnchorElement>('a')?.click();
    await settle();
    expect(url()).toContain('tx=1');
    const text = textOf(panel());
    expect(text).toContain('feb.csv');
    expect(text).toContain('line 12');
    expect(text).toContain('card ****1234');
    expect(text).toContain('Category: none → Food');
    button('Close', panel())?.click();
    await settle();
    expect(url()).not.toContain('tx=');
    expect(panel()).toBeNull();
  });

  it('saves a category for the merchant and updates the row', async () => {
    await render('/transactions?tx=1');
    type(
      panel().querySelector('input[type=search]') as HTMLInputElement,
      'din',
    );
    await settle();
    const options = [...panel().querySelectorAll('[name="category"]')];
    expect(options).toHaveLength(1);
    (options[0] as HTMLInputElement).click();
    await settle();
    panel().querySelector<HTMLInputElement>('input[value="merchant"]')?.click();
    await settle();
    const sent: unknown[] = [];
    reclassified = 2;
    button('Save', panel())?.click();
    await new Promise((resolve) => setTimeout(resolve));
    const patch = http.expectOne((r) => r.method === 'PATCH');
    sent.push(patch.request.body);
    patch.flush({
      transaction: row(1, { categoryId: 5, categoryName: 'Dining' }),
      reclassified,
    });
    await settle((path, query) =>
      path === '/v1/transactions'
        ? {
            currency: 'USD',
            items: [row(1, { categoryName: 'Dining' }), row(2)],
            nextPageToken: null,
            totalCount: 2,
            sumMinor: -2500,
          }
        : answer(path, query),
    );
    expect(sent).toEqual([{ categoryId: 5, applyTo: 'merchant' }]);
    expect(textOf(rows()[0])).toContain('Dining');
    // Other rows changed too, so the list is asked for again.
    expect(listRequests()).toHaveLength(1);
  });

  it('saves a type and note in place', async () => {
    await render('/transactions?tx=1');
    choose(panel().querySelector('select') as HTMLSelectElement, 'fee');
    type(panel().querySelector('textarea') as HTMLTextAreaElement, 'late');
    await settle();
    button('Save', panel())?.click();
    await new Promise((resolve) => setTimeout(resolve));
    const patch = http.expectOne((r) => r.method === 'PATCH');
    expect(patch.request.body).toEqual({
      transactionType: 'fee',
      note: 'late',
    });
    patch.flush({
      transaction: row(1, { merchantName: 'Renamed' }),
      reclassified: 0,
    });
    await settle();
    expect(textOf(rows()[0])).toContain('Renamed');
    expect(listRequests()).toHaveLength(0);
  });
});
