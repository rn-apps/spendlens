import { HttpTestingController } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { Answer, answerAll, Failure } from '../../shared/testing/api-stub';
import {
  hrefOf,
  openPage,
  setUpPage,
  textOf,
} from '../../shared/testing/page-host';
import { RulesPage } from './rules-page';

const tag = (id: number, name: string, transactionCount: number) => ({
  id,
  name,
  slug: name.toLowerCase(),
  transactionCount,
});

describe('the tags of the Rules page', () => {
  let fixture: ComponentFixture<unknown>;
  let el: HTMLElement;
  let http: HttpTestingController;
  let items: object[];
  let seen: string[];

  const answer: Answer = (path) =>
    path === '/v1/tags'
      ? { items }
      : path === '/v1/rules'
        ? {
            items: [
              {
                id: 1,
                name: 'Lunches',
                priority: 1,
                conditions: { descriptionContains: 'deli' },
                merchantName: null,
                categoryId: 4,
                active: true,
              },
            ],
          }
        : { items: [] };

  beforeEach(() => {
    setUpPage('rules', RulesPage);
    http = TestBed.inject(HttpTestingController);
    items = [tag(1, 'Alps', 12), tag(2, 'beach', 1), tag(3, 'car', 0)];
  });

  const settle = async (reply = answer) => {
    seen = await answerAll(http, reply);
    await fixture.whenStable();
  };
  const render = async (reply = answer) => {
    fixture = await openPage('/rules');
    el = fixture.nativeElement as HTMLElement;
    await settle(reply);
  };
  const section = () => el.querySelector('app-tags-section') as HTMLElement;
  const rows = () => [
    ...section().querySelectorAll<HTMLElement>('[data-tag-row]'),
  ];
  const button = (text: string, root: ParentNode = section()) =>
    [...root.querySelectorAll('button')].find(
      (b) => (b.getAttribute('aria-label') ?? b.textContent?.trim()) === text,
    ) as HTMLButtonElement;
  const name = () => section().querySelector('input') as HTMLInputElement;
  const enter = async (value: string) => {
    name().value = value;
    name().dispatchEvent(new Event('input'));
    await fixture.whenStable();
  };
  const tick = () => new Promise((resolve) => setTimeout(resolve));
  const status = () =>
    textOf(section().querySelector('[role="status"]') as Element).trim();

  it('lists the tags with counts that link to their rows', async () => {
    await render();
    expect(rows()).toHaveLength(3);
    expect(textOf(rows()[0])).toContain('Alps');
    expect(hrefOf(rows()[0], '12 transactions')).toBe(
      '/transactions?tagId=1&period=all',
    );
    expect(hrefOf(rows()[1], '1 transaction')).toBe(
      '/transactions?tagId=2&period=all',
    );
    expect(textOf(rows()[2])).toContain('0 transactions');
  });

  it('renames a tag', async () => {
    await render();
    button('Rename Alps').click();
    await fixture.whenStable();
    expect(name().value).toBe('Alps');
    await enter('Dolomites');
    button('Save').click();
    await tick();
    const patch = http.expectOne((r) => r.method === 'PATCH');
    expect(patch.request.url).toContain('/v1/tags/1');
    expect(patch.request.body).toEqual({ name: 'Dolomites' });
    items = [tag(1, 'Dolomites', 12)];
    patch.flush(tag(1, 'Dolomites', 12));
    await settle();
    expect(status()).toBe('Renamed.');
    expect(textOf(rows()[0])).toContain('Dolomites');
    expect(section().querySelector('form')).toBeNull();
    // Once for the section and once for the filter's options.
    expect(seen.filter((url) => url === '/v1/tags')).toHaveLength(2);
  });

  it('keeps a refused name and says why', async () => {
    await render();
    button('Rename Alps').click();
    await fixture.whenStable();
    await enter('beach');
    button('Save').click();
    await tick();
    http
      .expectOne((r) => r.method === 'PATCH')
      .flush(
        {
          title: 'Unprocessable',
          status: 422,
          detail: 'A tag of that name exists.',
        },
        {
          status: 422,
          statusText: 'Unprocessable',
          headers: { 'Content-Type': 'application/problem+json' },
        },
      );
    await settle();
    expect(
      textOf(section().querySelector('[role="alert"]') as Element),
    ).toContain('A tag of that name exists.');
    expect(name().value).toBe('beach');
    button('Cancel').click();
    await fixture.whenStable();
    expect(section().querySelector('form')).toBeNull();
    expect(section().querySelector('[role="alert"]')).toBeNull();
  });

  it('deletes a tag after stating how many rows have it', async () => {
    await render();
    const confirm = () => document.querySelector('rnf-modal') as HTMLElement;
    button('Delete Alps').click();
    await fixture.whenStable();
    expect(textOf(confirm())).toContain('Alps is taken off 12 transactions.');
    button('Cancel', confirm()).click();
    await settle();
    http.expectNone((r) => r.method === 'DELETE');
    button('Delete car').click();
    await fixture.whenStable();
    expect(textOf(confirm())).toContain('car is on no transaction.');
    button('Delete', confirm()).click();
    await fixture.whenStable();
    await tick();
    const sent = http.expectOne((r) => r.method === 'DELETE');
    expect(sent.request.url).toContain('/v1/tags/3');
    items = items.slice(0, 2);
    sent.flush(null, { status: 204, statusText: 'No Content' });
    await settle();
    expect(status()).toBe('Deleted.');
    expect(rows()).toHaveLength(2);
    expect(seen.filter((url) => url === '/v1/tags')).toHaveLength(2);
  });

  it('says what to do when there is no tag', async () => {
    items = [];
    await render();
    expect(textOf(section())).toContain('No tags yet');
    expect(textOf(section())).toContain('Add one from a transaction.');
  });

  it('shows a problem with the tags and keeps the rules', async () => {
    await render((path, query) =>
      path === '/v1/tags'
        ? new Failure('database is away')
        : answer(path, query),
    );
    expect(
      textOf(section().querySelector('[role="alert"]') as Element),
    ).toContain('database is away');
    expect(el.querySelectorAll('[data-rule]')).toHaveLength(1);
    button('Retry').click();
    await settle();
    expect(rows()).toHaveLength(3);
  });
});
