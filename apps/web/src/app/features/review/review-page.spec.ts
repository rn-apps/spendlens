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
import { ReviewPage } from './review-page';

const row = (id: number, more: object = {}) => ({
  id,
  date: '2026-03-02',
  postingDate: '2026-03-02',
  txnDate: null,
  amountMinor: -1000 - id,
  currency: 'USD',
  transactionType: 'purchase',
  status: 'posted',
  description: `ROW ${id}`,
  note: null,
  accountId: 1,
  accountName: 'Card',
  merchantId: 7,
  merchantName: 'Corner Shop',
  categoryId: null,
  categoryName: null,
  categorySource: null,
  ...more,
});
const item = (kind: string, key: string, more: object = {}) => ({
  kind,
  key,
  reason: `reason of ${key}`,
  transactions: [],
  merchantId: null,
  merchantName: null,
  rowCount: null,
  totalMinor: null,
  exception: null,
  ...more,
});
const group = (merchantId: number | null, name: string | null) =>
  item('unclassified', `unclassified:merchant:${merchantId ?? 'none'}`, {
    merchantId,
    merchantName: name,
    rowCount: 12,
    totalMinor: -45600,
    transactions: [row(1, { merchantId, merchantName: name }), row(2)],
  });
const held = item('import_collision', 'import_collision:3', {
  transactions: [row(3, { status: 'review', date: '2026-03-02' })],
});
const exception = item(
  'reconciliation_exception',
  'reconciliation_exception:9',
  {
    exception: {
      id: 9,
      statementId: 2,
      accountId: 1,
      accountName: 'Card',
      periodStart: '2026-02-05',
      periodEnd: '2026-03-04',
      term: 'cash_advances',
      expectedMinor: 500,
      actualMinor: 200,
      status: 'open',
      resolutionNote: null,
    },
  },
);
const transfer = item('unmatched_card_payment', 'unmatched_card_payment:4', {
  transactions: [row(4, { transactionType: 'card_payment' })],
});

describe('ReviewPage', () => {
  let fixture: ComponentFixture<unknown>;
  let el: HTMLElement;
  let http: HttpTestingController;
  let queue: Record<string, object[]>;
  let asked: string[];

  const answer: Answer = (path, query) => {
    if (path === '/v1/categories') {
      return {
        items: [
          {
            id: 4,
            name: 'Food',
            slug: 'food',
            kind: 'spend',
            children: [
              { id: 5, name: 'Dining', slug: 'dining', kind: 'spend' },
            ],
          },
        ],
      };
    }
    if (path !== '/v1/review') return { items: [] };
    asked.push(query.toString());
    const kind = query.get('kind');
    return {
      currency: 'USD',
      counts: Object.fromEntries(
        Object.entries(queue).map(([name, items]) => [name, items.length]),
      ),
      items: kind
        ? (queue[kind] ?? []).slice(0, Number(query.get('limit')))
        : [],
    };
  };

  beforeEach(() => {
    setUpPage('review', ReviewPage);
    http = TestBed.inject(HttpTestingController);
    asked = [];
    queue = {
      unclassified: [group(7, 'Corner Shop'), group(8, 'Book Stall')],
      import_collision: [held],
      reconciliation_exception: [exception],
      unmatched_card_payment: [transfer],
      ambiguous_transfer: [],
    };
  });

  afterEach(() => (fixture.nativeElement as HTMLElement).remove());

  const settle = async (reply = answer) => {
    await answerAll(http, reply);
    await fixture.whenStable();
  };
  const render = async (reply = answer, url = '/review') => {
    fixture = await openPage(url);
    el = fixture.nativeElement as HTMLElement;
    document.body.appendChild(el);
    await settle(reply);
  };
  const go = async (url: string) => {
    await TestBed.inject(Router).navigateByUrl(url);
    await settle();
  };
  const selected = () =>
    textOf(el.querySelector('[role="tab"][aria-selected="true"]') as Node);
  const items = () => [...el.querySelectorAll<HTMLElement>('[data-item]')];
  const tab = (text: string) =>
    [...el.querySelectorAll<HTMLButtonElement>('[role="tab"]')].find((b) =>
      textOf(b).includes(text),
    ) as HTMLButtonElement;
  const button = (text: string, root: ParentNode = el) =>
    [...root.querySelectorAll('button')].find(
      (b) => b.textContent?.trim() === text,
    ) as HTMLButtonElement;
  const open = async (text: string) => {
    tab(text).click();
    await settle();
  };
  const tick = () => new Promise((resolve) => setTimeout(resolve));
  /** The one write that was sent, answered with `body`. */
  const write = async (method: string, body: object | null) => {
    await tick();
    const request = http.expectOne((r) => r.method === method);
    request.flush(body);
    return request.request;
  };

  it('shows a tab per kind with its count and the first kind open', async () => {
    await render();
    expect(
      [...el.querySelectorAll('[role="tab"]')].map((t) => textOf(t).trim()),
    ).toEqual([
      'Unclassified 2',
      'Unclear transfers 0',
      'Card payments 1',
      'Possible duplicates 1',
      'Statement differences 1',
    ]);
    expect(tab('Unclassified').getAttribute('aria-selected')).toBe('true');
    // The other request is the navigation's count.
    expect(asked.filter((query) => query !== 'limit=1')).toEqual([
      'kind=unclassified&limit=50',
    ]);
    expect(items()).toHaveLength(2);
  });

  it('opens the first kind that has items', async () => {
    queue['unclassified'] = [];
    await render();
    expect(tab('Card payments').getAttribute('aria-selected')).toBe('true');
    expect(items()).toHaveLength(1);
  });

  it('shows a merchant group with links to its rows', async () => {
    await render();
    const text = textOf(items()[0]);
    expect(text).toContain('Corner Shop');
    expect(text).toContain('12 rows');
    expect(text).toContain('-$456.00');
    expect(el.querySelector('app-category-picker')).toBeNull();
    const all = hrefOf(items()[0], '12 rows') as string;
    expect(all).toContain('merchantId=7');
    expect(all).toContain('uncategorized=true');
    expect(all).toContain('period=all');
    expect(all).not.toContain('status=');
    expect(hrefOf(items()[0], '-$10.01')).toContain('ids=1');
  });

  it('links to rows without the tag filter', async () => {
    await render(answer, '/review?tagId=1');
    const links = [hrefOf(items()[0], '12 rows')];
    await open('Possible duplicates');
    links.push(hrefOf(items()[0], 'Compare'));
    await open('Statement differences');
    links.push(hrefOf(items()[0], 'Transactions'));
    for (const link of links) {
      expect(link).toContain('/transactions?');
      expect(link).not.toContain('tagId');
    }
  });

  const pick = async (index: number, onlyOne = false) => {
    button('Pick category', items()[index]).click();
    await fixture.whenStable();
    items()
      [index].querySelectorAll<HTMLInputElement>('input[type="radio"]')[1]
      .click();
    if (onlyOne) {
      items()
        [index].querySelector<HTMLInputElement>('input[type="checkbox"]')
        ?.click();
    }
    await fixture.whenStable();
    button('Save', items()[index]).click();
  };

  it('picks a category for the merchant and moves to the next item', async () => {
    await render();
    await pick(0);
    queue['unclassified'] = [group(8, 'Book Stall')];
    const sent = await write('PATCH', {
      transaction: row(1),
      reclassified: 11,
    });
    expect(sent.url).toContain('/v1/transactions/1');
    expect(sent.body).toEqual({ categoryId: 5, applyTo: 'merchant' });
    await settle();
    expect(items()).toHaveLength(1);
    expect(textOf(tab('Unclassified'))).toContain('1');
    expect(document.activeElement).toBe(items()[0]);
    // Once as the count starts, and again after the action.
    expect(asked.filter((query) => query === 'limit=1')).toHaveLength(2);
  });

  it('can limit a category to one row', async () => {
    await render();
    await pick(0, true);
    const sent = await write('PATCH', { transaction: row(1), reclassified: 0 });
    expect(sent.body).toEqual({ categoryId: 5, applyTo: 'transaction' });
    await settle();
  });

  it('applies to one row when there is no merchant', async () => {
    queue['unclassified'] = [group(null, null)];
    await render();
    expect(textOf(items()[0])).toContain('No merchant');
    await pick(0);
    const sent = await write('PATCH', { transaction: row(1), reclassified: 0 });
    expect(sent.body).toEqual({ categoryId: 5, applyTo: 'transaction' });
    await settle();
  });

  it('keeps the item and says why when an action fails', async () => {
    await render();
    await pick(0);
    await tick();
    http
      .expectOne((r) => r.method === 'PATCH')
      .flush(
        { title: 'Conflict', status: 409, detail: 'already changed' },
        {
          status: 409,
          statusText: 'Conflict',
          headers: { 'Content-Type': 'application/problem+json' },
        },
      );
    await settle();
    expect(items()).toHaveLength(2);
    expect(textOf(items()[0])).toContain('already changed');
  });

  it('accepts a held row and compares it with nearby rows', async () => {
    await render();
    await open('Possible duplicates');
    const link = hrefOf(items()[0], 'Compare') as string;
    expect(link).toContain('accountId=1&from=2026-02-27&to=2026-03-05');
    expect(link).not.toContain('status=');
    button('Keep it', items()[0]).click();
    queue['import_collision'] = [];
    const sent = await write('POST', row(3));
    expect(sent.url).toContain('/v1/transactions/3/accept');
    await settle();
    expect(items()).toHaveLength(0);
    expect(textOf(el)).toContain('Nothing of this kind is left.');
    expect(textOf(tab('Possible duplicates'))).toContain('0');
  });

  it('removes a held row only once confirmed', async () => {
    await render();
    await open('Possible duplicates');
    const confirm = () => document.querySelector('rnf-modal') as HTMLElement;
    button('Remove it', items()[0]).click();
    await fixture.whenStable();
    button('Cancel', confirm()).click();
    await settle();
    http.expectNone((r) => r.method === 'POST');
    button('Remove it', items()[0]).click();
    await fixture.whenStable();
    button('Remove', confirm()).click();
    await fixture.whenStable();
    queue['import_collision'] = [];
    const sent = await write('POST', null);
    expect(sent.url).toContain('/v1/transactions/3/discard');
    await settle();
    expect(items()).toHaveLength(0);
  });

  it('resolves an exception with a note', async () => {
    await render();
    await open('Statement differences');
    const text = textOf(items()[0]);
    expect(text).toContain('Cash advances');
    expect(text).toContain('$5.00');
    expect(text).toContain('$2.00');
    expect(text).toContain('-$3.00');
    expect(hrefOf(items()[0], 'Transactions')).toContain(
      'from=2026-02-05&to=2026-03-04&accountId=1',
    );
    expect(button('Accept difference').disabled).toBe(true);
    const note = items()[0].querySelector('textarea') as HTMLTextAreaElement;
    note.value = ' bank error ';
    note.dispatchEvent(new Event('input'));
    await fixture.whenStable();
    button('Accept difference').click();
    queue['reconciliation_exception'] = [];
    const sent = await write('POST', {
      id: 9,
      status: 'resolved',
      resolutionNote: 'bank error',
    });
    expect(sent.url).toContain('/v1/exceptions/9/resolve');
    expect(sent.body).toEqual({ note: 'bank error' });
    await settle();
    expect(items()).toHaveLength(0);
  });

  it('links a card payment to its rows', async () => {
    await render();
    await open('Card payments');
    expect(textOf(items()[0])).toContain('Reason of unmatched_card_payment:4');
    const link = hrefOf(items()[0], '-$10.04') as string;
    expect(link).toContain('ids=4');
    expect(link).toContain('tx=4');
  });

  it('asks for more items of the kind, up to the limit', async () => {
    queue['unclassified'] = Array.from({ length: 60 }, (_, i) =>
      group(i + 1, `Shop ${i + 1}`),
    );
    await render();
    expect(items()).toHaveLength(50);
    button('Show more').click();
    await settle();
    expect(asked[asked.length - 1]).toBe('kind=unclassified&limit=200');
    expect(items()).toHaveLength(60);
    expect(button('Show more')).toBeUndefined();
  });

  it('says what to do when the queue is empty', async () => {
    queue = { unclassified: [] };
    await render();
    expect(textOf(el)).toContain('Nothing to review');
    expect(textOf(el)).toContain('Import a statement');
  });

  it('shows a problem and retries', async () => {
    await render((path, query) =>
      path === '/v1/review'
        ? new Failure('database is away')
        : answer(path, query),
    );
    expect(el.querySelector('[role="alert"]')?.textContent).toContain(
      'database is away',
    );
    button('Retry').click();
    await settle();
    expect(items()).toHaveLength(2);
  });

  it('opens the kind in the URL', async () => {
    await render(answer, '/review?kind=import_collision');
    expect(selected()).toContain('Possible duplicates');
    expect(asked.filter((query) => query !== 'limit=1')).toEqual([
      'kind=import_collision&limit=50',
    ]);
  });

  it('writes the chosen kind to the URL', async () => {
    await render(answer, '/review?period=3m');
    const navigate = vi.spyOn(TestBed.inject(Router), 'navigate');
    await open('Possible duplicates');
    expect(TestBed.inject(Router).url).toBe(
      '/review?period=3m&kind=import_collision',
    );
    expect(navigate.mock.calls[0][1]?.replaceUrl).toBe(true);
  });

  it('an unknown kind opens the first with items', async () => {
    queue['unclassified'] = [];
    await render(answer, '/review?kind=nothing');
    expect(selected()).toContain('Card payments');
  });

  it('the plain link opens the first with items again', async () => {
    await render(answer, '/review?kind=import_collision');
    expect(selected()).toContain('Possible duplicates');
    await go('/review');
    expect(selected()).toContain('Unclassified');
    expect(items()).toHaveLength(2);
    expect(TestBed.inject(Router).url).toBe('/review');
  });

  it('a link to another kind closes the picker', async () => {
    await render();
    button('Pick category', items()[0]).click();
    await fixture.whenStable();
    expect(el.querySelector('app-category-picker')).not.toBeNull();
    await go('/review?kind=import_collision');
    expect(selected()).toContain('Possible duplicates');
    await go('/review?kind=unclassified');
    expect(el.querySelector('app-category-picker')).toBeNull();
  });
});
