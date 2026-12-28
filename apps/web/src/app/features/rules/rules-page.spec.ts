import { HttpTestingController } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { Answer, answerAll, Failure } from '../../shared/testing/api-stub';
import { openPage, setUpPage, textOf } from '../../shared/testing/page-host';
import { RulesPage } from './rules-page';

const rules = [
  {
    id: 1,
    name: 'Lunches',
    priority: 1,
    conditions: { merchantId: 7, amountMaxMinor: 2500 },
    merchantName: 'Distant Deli',
    categoryId: 5,
    active: true,
  },
  {
    id: 2,
    name: null,
    priority: 2,
    conditions: { descriptionContains: 'fuel', accountId: 1 },
    merchantName: null,
    categoryId: 4,
    active: false,
  },
];

describe('RulesPage', () => {
  let fixture: ComponentFixture<unknown>;
  let el: HTMLElement;
  let http: HttpTestingController;
  let items: object[];

  const answer: Answer = (path) => {
    switch (path) {
      case '/v1/rules':
        return { items };
      case '/v1/merchants':
        // The first rule's merchant is beyond what this list returns.
        return { items: [{ id: 8, name: 'Corner Shop', categoryId: null }] };
      case '/v1/accounts':
        return {
          items: [
            { id: 1, name: 'Card', institution: 'Bank', currency: 'USD' },
          ],
        };
      case '/v1/categories':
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
      default:
        return { items: [] };
    }
  };

  beforeEach(() => {
    setUpPage('rules', RulesPage);
    http = TestBed.inject(HttpTestingController);
    items = rules;
  });

  const settle = async (reply = answer) => {
    await answerAll(http, reply);
    await fixture.whenStable();
  };
  const render = async (reply = answer) => {
    fixture = await openPage('/rules');
    el = fixture.nativeElement as HTMLElement;
    await settle(reply);
  };
  const rows = () => [...el.querySelectorAll<HTMLElement>('[data-rule]')];
  const button = (text: string, root: ParentNode = el) =>
    [...root.querySelectorAll('button')].find(
      (b) => b.textContent?.trim() === text,
    ) as HTMLButtonElement;
  const field = (name: string) =>
    el.querySelector(`form [name="${name}"]`) as HTMLInputElement;
  const enter = async (name: string, value: string) => {
    field(name).value = value;
    field(name).dispatchEvent(
      new Event(field(name).tagName === 'SELECT' ? 'change' : 'input'),
    );
    await fixture.whenStable();
  };
  const write = async (method: string, body: object) => {
    await new Promise((resolve) => setTimeout(resolve));
    const request = http.expectOne((r) => r.method === method);
    request.flush(body);
    await settle();
    return request.request;
  };
  const saved = (changed: number) => ({ rule: rules[0], changed });

  it('lists the rules in the order they apply', async () => {
    await render();
    expect(rows()).toHaveLength(2);
    const first = textOf(rows()[0]);
    expect(first).toContain('Lunches');
    expect(first).toContain('Merchant is Distant Deli');
    expect(first).toContain('amount at most $25.00');
    expect(first).toContain('Dining');
    const second = textOf(rows()[1]);
    expect(second).toContain('Description contains “fuel”');
    expect(second).toContain('account is Card');
    expect(second).toContain('Off');
  });

  it('adds a rule and says how many rows changed', async () => {
    await render();
    button('Add rule').click();
    await fixture.whenStable();
    expect(button('Save rule').disabled).toBe(true);
    await enter('name', 'Fuel');
    await enter('descriptionContains', 'pump');
    await enter('amountMin', '2.5');
    el.querySelectorAll<HTMLInputElement>(
      'form input[type="radio"]',
    )[1].click();
    await fixture.whenStable();
    button('Save rule').click();
    const sent = await write('POST', saved(3));
    expect(sent.body).toEqual({
      name: 'Fuel',
      categoryId: 5,
      conditions: { descriptionContains: 'pump', amountMinMinor: 250 },
    });
    expect(textOf(el)).toContain('3 rows changed');
    expect(el.querySelector('form')).toBeNull();
  });

  it('refuses an amount it cannot read', async () => {
    await render();
    button('Add rule').click();
    await fixture.whenStable();
    el.querySelectorAll<HTMLInputElement>(
      'form input[type="radio"]',
    )[1].click();
    await enter('amountMax', '1.234');
    expect(button('Save rule').disabled).toBe(true);
    expect(textOf(el)).toContain('Enter an amount');
  });

  it('edits a rule, replacing its conditions', async () => {
    await render();
    button('Edit', rows()[0]).click();
    await fixture.whenStable();
    expect(field('amountMax').value).toBe('25.00');
    expect(field('merchantId').value).toBe('7');
    expect(textOf(field('merchantId'))).toContain('Distant Deli');
    await enter('amountMax', '');
    button('Save rule').click();
    const sent = await write('PATCH', saved(1));
    expect(sent.url).toContain('/v1/rules/1');
    expect(sent.body).toEqual({
      name: 'Lunches',
      categoryId: 5,
      conditions: { merchantId: 7 },
    });
    expect(textOf(el)).toContain('1 row changed');
  });

  it('switches a rule off and on', async () => {
    await render();
    button('Switch off', rows()[0]).click();
    expect((await write('PATCH', saved(2))).body).toEqual({ active: false });
    expect(textOf(el)).toContain('2 rows changed');
    button('Switch on', rows()[1]).click();
    expect((await write('PATCH', saved(0))).body).toEqual({ active: true });
  });

  it('deletes a rule once confirmed', async () => {
    await render();
    button('Delete', rows()[1]).click();
    await fixture.whenStable();
    const confirm = document.querySelector('rnf-modal') as HTMLElement;
    button('Delete', confirm).click();
    await fixture.whenStable();
    items = [rules[0]];
    const sent = await write('DELETE', { changed: 4 });
    expect(sent.url).toContain('/v1/rules/2');
    expect(rows()).toHaveLength(1);
    expect(textOf(el)).toContain('4 rows changed');
  });

  it('says what to do when there is no rule', async () => {
    items = [];
    await render();
    expect(textOf(el)).toContain('No rules yet');
    expect(button('Add rule')).toBeDefined();
  });

  it('shows a problem and retries', async () => {
    await render((path, query) =>
      path === '/v1/rules'
        ? new Failure('database is away')
        : answer(path, query),
    );
    expect(el.querySelector('[role="alert"]')?.textContent).toContain(
      'database is away',
    );
    button('Retry').click();
    await settle();
    expect(rows()).toHaveLength(2);
  });
});
