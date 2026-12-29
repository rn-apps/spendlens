import { HttpTestingController } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { RnfToasts } from '@rn-forge/ng-tailwind';
import { Answer, answerAll } from '../../shared/testing/api-stub';
import { openPage, setUpPage, textOf } from '../../shared/testing/page-host';
import { TransactionsPage } from './transactions-page';

const row = (changes: object = {}) => ({
  id: 1,
  date: '2026-02-03',
  postingDate: '2026-02-03',
  txnDate: null,
  amountMinor: -1250,
  currency: 'USD',
  transactionType: 'purchase',
  status: 'posted',
  description: 'SHOP 1',
  note: null as string | null,
  tags: [] as { id: number; name: string }[],
  accountId: 1,
  accountName: 'Everyday',
  merchantId: 7,
  merchantName: 'Shop 1',
  categoryId: 4 as number | null,
  categoryName: 'Food' as string | null,
  categorySource: 'rule',
  isSplit: false,
  matchingMinor: -1250,
  ...changes,
});

const part = (changes: object = {}) => ({
  id: 10,
  amountMinor: -750,
  categoryId: 4,
  categoryName: 'Food',
  personId: 2 as number | null,
  personName: 'Sam',
  memo: 'cake' as string | null,
  tags: [] as { id: number; name: string }[],
  ...changes,
});

const two = [
  part(),
  part({
    id: 11,
    amountMinor: -500,
    categoryId: 6,
    categoryName: 'Travel',
    personId: null,
    personName: 'Alex',
    memo: null,
  }),
];

const detail = (
  transaction: object = {},
  allocations: object[] = [],
  history: object[] = [],
) => ({
  currency: 'USD',
  transaction: row({ isSplit: allocations.length > 0, ...transaction }),
  allocations,
  provenance: [],
  transfer: null,
  history,
});

const alps = { id: 1, name: 'Alps' };
const beach = { id: 2, name: 'beach' };

/** The server, whose one transaction is `current`. */
const server =
  (
    current: () => ReturnType<typeof detail>,
    others: () => object[],
    tags: () => { id: number; name: string }[],
  ): Answer =>
  (path) => {
    switch (path) {
      case '/v1/tags':
        return {
          items: tags().map((tag) => ({
            ...tag,
            slug: tag.name.toLowerCase(),
            transactionCount: 1,
          })),
        };
      case '/v1/people':
        return { items: [{ id: 2, name: 'Sam' }] };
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
          items: [current().transaction, ...others()],
          nextPageToken: null,
          totalCount: 1,
          sumMinor: -1250,
        };
      case '/v1/transactions/1':
        return current();
      default:
        return { items: [] };
    }
  };

describe('Splitting a transaction', () => {
  let fixture: ComponentFixture<unknown>;
  let el: HTMLElement;
  let http: HttpTestingController;
  let seen: string[];
  let current: ReturnType<typeof detail>;

  let others: object[];
  let tags: { id: number; name: string }[];
  let toast: unknown;

  beforeEach(() => {
    current = detail();
    others = [];
    tags = [alps, beach];
    setUpPage('transactions', TransactionsPage);
    http = TestBed.inject(HttpTestingController);
    // The toasts are drawn by the app's shell, which a page test leaves out.
    toast = vi.spyOn(TestBed.inject(RnfToasts), 'show');
  });

  afterEach(() => TestBed.resetTestingModule());

  const settle = async () => {
    seen = await answerAll(
      http,
      server(
        () => current,
        () => others,
        () => tags,
      ),
    );
    await fixture.whenStable();
  };
  const render = async (url = '/transactions?tx=1') => {
    fixture = await openPage(url);
    el = fixture.nativeElement as HTMLElement;
    await settle();
  };
  const tick = () => new Promise((resolve) => setTimeout(resolve));
  const panel = () => document.querySelector('rnf-modal') as HTMLElement;
  const rows = () => [...el.querySelectorAll('[data-testid="rows"] tbody tr')];
  const listRequests = () =>
    seen.filter((u) => u.startsWith('/v1/transactions?'));
  const button = (text: string, root: ParentNode = panel()) =>
    [...root.querySelectorAll('button')].find(
      (b) =>
        (b.getAttribute('aria-label') ?? b.textContent?.trim() ?? '') === text,
    );
  const press = async (text: string, root?: ParentNode) => {
    const found = button(text, root);
    expect(found, text).toBeDefined();
    found?.click();
    await settle();
  };
  const field = <T extends HTMLElement = HTMLInputElement>(name: string) =>
    panel().querySelector(`[aria-label="${name}"]`) as T;
  const type = async (name: string, value: string) => {
    const input = field<HTMLInputElement | HTMLTextAreaElement>(name);
    input.value = value;
    input.dispatchEvent(new Event('input'));
    await settle();
  };
  const choose = async (name: string, value: string) => {
    const select = field<HTMLSelectElement>(name);
    select.value = value;
    select.dispatchEvent(new Event('change'));
    await settle();
  };
  const note = () => panel().querySelector('textarea') as HTMLTextAreaElement;
  const typeNote = async (value: string) => {
    note().value = value;
    note().dispatchEvent(new Event('input'));
    await settle();
  };
  const typeSelect = () =>
    [...panel().querySelectorAll('label')]
      .find((label) => textOf(label).trim().startsWith('Type'))
      ?.querySelector('select');
  const editor = () => panel().querySelector('app-split-editor') as HTMLElement;
  const status = () =>
    textOf(editor().querySelector('[role="status"]') as Element).trim();
  const save = () => button('Save split') as HTMLButtonElement;
  /** Presses `name` and returns the request it sends, still unanswered. */
  const send = async (name: string, method: 'PUT' | 'PATCH') => {
    button(name)?.click();
    await tick();
    return http.expectOne((r) => r.method === method);
  };

  it('splits a transaction into two parts', async () => {
    await render();
    await press('Split');
    await type('Amount of part 1', '7.50');
    await press('Add part');
    expect(field('Amount of part 2').value).toBe('5.00');
    await choose('Category of part 2', '6');
    await choose('For, part 1', '2');
    await type('Memo of part 1', 'cake');
    const request = await send('Save split', 'PUT');
    expect(request.request.url).toContain('/v1/transactions/1/allocations');
    expect(request.request.body).toEqual({
      allocations: [
        {
          amountMinor: -750,
          categoryId: 4,
          personId: 2,
          memo: 'cake',
          tagIds: [],
        },
        {
          amountMinor: -500,
          categoryId: 6,
          personId: null,
          memo: null,
          tagIds: [],
        },
      ],
    });
    current = detail({}, two);
    request.flush(current);
    await settle();
    const text = textOf(panel());
    for (const shown of ['Parts', '-$7.50', 'Food', 'Sam', 'cake', '-$5.00']) {
      expect(text).toContain(shown);
    }
    expect(editor()).toBeNull();
    expect(typeSelect()).toBeUndefined();
    expect(panel().querySelector('app-category-picker')).toBeNull();
    expect(toast).toHaveBeenCalledWith({ message: 'Split saved.' });
    expect(listRequests()).toHaveLength(1);
  });

  it('starts with one part for the whole amount in its category', async () => {
    await render();
    await press('Split');
    expect(field('Amount of part 1').value).toBe('12.50');
    expect(field<HTMLSelectElement>('Category of part 1').value).toBe('4');
    expect(field<HTMLSelectElement>('For, part 1').value).toBe('');
    expect(field('Memo of part 1').value).toBe('');
    expect(textOf(editor())).toContain('Account owner');
    expect(textOf(editor())).not.toContain('Choose a category');
    expect(button('Remove part 1')).toBeUndefined();
  });

  it('starts with no category for a transaction that has none', async () => {
    current = detail({ categoryId: null, categoryName: null });
    await render();
    await press('Split');
    const select = field<HTMLSelectElement>('Category of part 1');
    expect(select.value).toBe('');
    expect(select.selectedOptions[0].textContent?.trim()).toBe(
      'Choose a category',
    );
  });

  it('saves only when nothing is left and every part has a category', async () => {
    await render();
    await press('Split');
    expect(status()).toBe('Nothing left to assign');
    expect(save().disabled).toBe(false);
    await type('Amount of part 1', '10');
    expect(status()).toBe('$2.50 left to assign');
    expect(save().disabled).toBe(true);
    await type('Amount of part 1', '15.00');
    expect(status()).toBe('$2.50 too much');
    expect(save().disabled).toBe(true);
    await type('Amount of part 1', '10.00');
    await press('Add part');
    expect(status()).toBe('Nothing left to assign');
    expect(save().disabled).toBe(true);
    await choose('Category of part 2', '6');
    expect(save().disabled).toBe(false);
    await press('Add part');
    expect(field('Amount of part 3').value).toBe('');
    await choose('Category of part 3', '6');
    await type('Amount of part 3', '0');
    expect(status()).toBe('Nothing left to assign');
    expect(save().disabled).toBe(true);
    await type('Amount of part 3', 'ten');
    expect(status()).toBe('Nothing left to assign');
    expect(save().disabled).toBe(true);
    const amount = field('Amount of part 3');
    expect(textOf(editor())).not.toContain('Enter an amount such as 12.50.');
    amount.dispatchEvent(new Event('blur'));
    await settle();
    expect(amount.getAttribute('aria-invalid')).toBe('true');
    const described = amount.getAttribute('aria-describedby') ?? '';
    expect(document.getElementById(described)?.textContent?.trim()).toBe(
      'Enter an amount such as 12.50.',
    );
    await press('Remove part 3');
    expect(save().disabled).toBe(false);
  });

  it('types the amounts of a refund without a sign', async () => {
    current = detail({ amountMinor: 1250, transactionType: 'refund' });
    await render();
    await press('Split');
    expect(field('Amount of part 1').value).toBe('12.50');
    await type('Amount of part 1', '10.00');
    await press('Add part');
    await choose('Category of part 2', '6');
    const request = await send('Save split', 'PUT');
    expect(
      (
        request.request.body as { allocations: { amountMinor: number }[] }
      ).allocations.map((sent) => sent.amountMinor),
    ).toEqual([1000, 250]);
    request.flush(detail({}, two));
    await settle();
  });

  it('offers no split for a type that has no category', async () => {
    await render();
    expect(button('Split')).toBeDefined();
    const select = typeSelect() as HTMLSelectElement;
    select.value = 'transfer';
    select.dispatchEvent(new Event('change'));
    await settle();
    expect(button('Split')).toBeUndefined();
  });

  it('never offers to split a transfer', async () => {
    current = detail({ transactionType: 'transfer' });
    await render();
    expect(button('Split')).toBeUndefined();
  });

  it('edits a split', async () => {
    current = detail({}, two);
    await render();
    await press('Edit split');
    expect(field('Amount of part 1').value).toBe('7.50');
    expect(field<HTMLSelectElement>('Category of part 1').value).toBe('4');
    expect(field<HTMLSelectElement>('For, part 1').value).toBe('2');
    expect(field('Memo of part 1').value).toBe('cake');
    expect(field('Amount of part 2').value).toBe('5.00');
    expect(field<HTMLSelectElement>('For, part 2').value).toBe('');
    await press('Remove part 1');
    expect(field('Amount of part 1').value).toBe('5.00');
    expect(field<HTMLSelectElement>('Category of part 1').value).toBe('6');
    expect(field('Amount of part 2')).toBeNull();
    expect(button('Remove part 1')).toBeUndefined();
    expect(document.activeElement).toBe(button('Add part'));
  });

  it('keeps what was typed when a split is refused', async () => {
    await render();
    await press('Split');
    await type('Memo of part 1', 'cake');
    const request = await send('Save split', 'PUT');
    expect(save().disabled).toBe(true);
    request.flush(
      {
        title: 'Unprocessable',
        status: 422,
        detail: 'The parts do not add up.',
      },
      {
        status: 422,
        statusText: 'Unprocessable',
        headers: { 'Content-Type': 'application/problem+json' },
      },
    );
    await settle();
    expect(
      textOf(editor().querySelector('[role="alert"]') as Element),
    ).toContain('The parts do not add up.');
    expect(field('Memo of part 1').value).toBe('cake');
    expect(field('Amount of part 1').value).toBe('12.50');
    expect(save().disabled).toBe(false);
  });

  it('removes a split after asking', async () => {
    current = detail({}, two);
    await render();
    await typeNote('mine');
    await press('Remove split');
    expect(textOf(document.body)).toContain('Remove this split?');
    expect(textOf(document.body)).toContain(
      'The transaction goes back to Food.',
    );
    await press('Cancel', document.body);
    expect(seen).toEqual([]);
    expect(button('Remove split')).toBeDefined();

    await press('Remove split');
    button('Remove', document.body)?.click();
    await tick();
    const request = http.expectOne((r) => r.method === 'PUT');
    expect(request.request.body).toEqual({ allocations: [] });
    current = detail();
    request.flush(current);
    await settle();
    expect(toast).toHaveBeenCalledWith({ message: 'Split removed.' });
    expect(panel().querySelector('app-category-picker')).not.toBeNull();
    expect(typeSelect()).toBeDefined();
    expect(note().value).toBe('mine');
    expect(listRequests()).toHaveLength(1);
  });

  it('says that a split with no category goes back to none', async () => {
    current = detail({ categoryId: null, categoryName: null }, two);
    await render();
    await press('Remove split');
    expect(textOf(document.body)).toContain(
      'The transaction goes back to having no category.',
    );
    await press('Cancel', document.body);
  });

  it('keeps a changed note when a split is saved', async () => {
    await render();
    await typeNote('mine');
    await press('Split');
    const request = await send('Save split', 'PUT');
    current = detail({}, [part({ amountMinor: -1250 })]);
    request.flush(current);
    await settle();
    expect(note().value).toBe('mine');
    expect(button('Save')?.disabled).toBe(false);
  });

  it('keeps the editor when a note is saved', async () => {
    await render();
    const select = typeSelect() as HTMLSelectElement;
    select.value = 'fee';
    select.dispatchEvent(new Event('change'));
    select.value = 'purchase';
    select.dispatchEvent(new Event('change'));
    await settle();
    await press('Split');
    await type('Memo of part 1', 'cake');
    await typeNote('mine');
    const request = await send('Save', 'PATCH');
    expect(request.request.body).toEqual({ note: 'mine' });
    current = detail({ note: 'mine' });
    request.flush({ transaction: current.transaction, reclassified: 0 });
    await settle();
    expect(field('Memo of part 1').value).toBe('cake');
  });

  it('puts an unsaved category back when the editor opens', async () => {
    await render();
    panel().querySelector<HTMLInputElement>('input[value="merchant"]')?.click();
    await settle();
    expect(button('Save')?.disabled).toBe(false);
    await press('Split');
    expect(button('Save')?.disabled).toBe(true);
  });

  it('writes a split in the history as words', async () => {
    current = detail({}, two, [
      {
        actor: 'web',
        entityType: 'transaction',
        before: { allocations: [] },
        after: {
          allocations: [
            { amount_minor: -750, category_id: 4, person_id: 2, memo: 'cake' },
            {
              amount_minor: -250,
              category_id: 99,
              person_id: null,
              memo: null,
            },
          ],
        },
        reason: null,
        occurredAt: '2026-02-04T10:00:00Z',
      },
    ]);
    await render();
    expect(textOf(panel())).toContain(
      'Split: none → $7.50 Food for Sam “cake”; $2.50 #99',
    );
  });

  it('marks a split row and shows what matches the filter', async () => {
    current = detail({ matchingMinor: -500 }, two);
    others = [row({ id: 2, merchantName: 'Shop 2' })];
    await render('/transactions');
    const unsplit = textOf(rows()[1]);
    expect(unsplit).toContain('Food');
    expect(unsplit).toContain('-$12.50');
    expect(unsplit).not.toContain('of -$');
    const text = textOf(rows()[0]);
    expect(text).toContain('Split');
    expect(text).not.toContain('Food');
    expect(text).toContain('-$5.00');
    expect(text).toContain('of -$12.50');
  });

  it('asks for the list again when a split row is saved', async () => {
    current = detail({}, two);
    await render();
    await typeNote('mine');
    const request = await send('Save', 'PATCH');
    request.flush({ transaction: current.transaction, reclassified: 0 });
    await settle();
    expect(listRequests()).toHaveLength(1);
  });

  it('moves the focus when the editor opens and closes', async () => {
    await render();
    await press('Split');
    expect(document.activeElement).toBe(field('Amount of part 1'));
    await press('Cancel');
    expect(seen).toEqual([]);
    expect(document.activeElement).toBe(button('Split'));
    await press('Split');
    await type('Amount of part 1', '7.50');
    await press('Add part');
    expect(document.activeElement).toBe(field('Amount of part 2'));
    await choose('Category of part 2', '6');
    const request = await send('Save split', 'PUT');
    current = detail({}, two);
    request.flush(current);
    await settle();
    expect(document.activeElement).toBe(button('Edit split'));
    await press('Edit split');
    await press('Cancel');
    expect(document.activeElement).toBe(button('Edit split'));
    await press('Remove split');
    button('Remove', document.body)?.click();
    await tick();
    current = detail();
    http.expectOne((r) => r.method === 'PUT').flush(current);
    await settle();
    expect(document.activeElement).toBe(button('Split'));
  });

  const tagIdsOf = (request: { request: { body: unknown } }) =>
    (
      request.request.body as { allocations: { tagIds: number[] }[] }
    ).allocations.map((sent) => sent.tagIds);

  it('tags a part and saves it with the split', async () => {
    await render();
    await press('Split');
    await type('Amount of part 1', '7.50');
    await press('Add part');
    await choose('Category of part 2', '6');
    await type('Add a tag to part 2', 'alp');
    await press('Add Alps to part 2');
    expect(button('Remove Alps from part 2')).toBeDefined();
    const request = await send('Save split', 'PUT');
    expect(tagIdsOf(request)).toEqual([[], [1]]);
    current = detail({}, [part(), part({ id: 11, tags: [alps] })]);
    request.flush(current);
    await settle();
    const shown = [...panel().querySelectorAll('li [data-tag]')].map((tag) =>
      textOf(tag).trim(),
    );
    expect(shown).toEqual(['Alps']);
  });

  it('creates a tag in a part and offers it to the next', async () => {
    await render();
    await press('Split');
    await press('Add part');
    await type('Add a tag to part 1', 'Road trip');
    button('Create “Road trip” for part 1')?.click();
    await tick();
    const post = http.expectOne((r) => r.method === 'POST');
    expect(post.request.body).toEqual({ name: 'Road trip' });
    const made = { id: 3, name: 'Road trip' };
    tags = [...tags, made];
    post.flush({ ...made, slug: 'road-trip', transactionCount: 0 });
    await settle();
    expect(button('Remove Road trip from part 1')).toBeDefined();
    await type('Add a tag to part 2', 'road');
    expect(button('Add Road trip to part 2')).toBeDefined();
    expect(button('Create “road” for part 2')).toBeDefined();
  });

  it('starts from the stored tags of each part', async () => {
    current = detail({}, [
      part({ tags: [alps, beach] }),
      part({ id: 11, amountMinor: -500, tags: [beach] }),
    ]);
    await render();
    await press('Edit split');
    expect(button('Remove Alps from part 1')).toBeDefined();
    expect(button('Remove Alps from part 2')).toBeUndefined();
    expect(button('Remove beach from part 2')).toBeDefined();
    await press('Remove Alps from part 1');
    const request = await send('Save split', 'PUT');
    expect(tagIdsOf(request)).toEqual([[2], [2]]);
    request.flush(current);
    await settle();
  });

  it('names the part in each tag control', async () => {
    current = detail({ tags: [beach] }, [
      part(),
      part({ id: 11, amountMinor: -500, tags: [alps] }),
    ]);
    await render();
    await press('Edit split');
    await type('Add a tag to part 2', 'bea');
    expect(button('Add beach to part 2')?.textContent?.trim()).toBe('beach');
    expect(button('Create “bea” for part 2')?.textContent?.trim()).toBe(
      'Create “bea”',
    );
    expect(button('Remove Alps from part 2')).toBeDefined();
    expect(field('Add a tag to part 1')).not.toBeNull();
    // The panel's own controls keep their names.
    expect(field('Add a tag')).not.toBeNull();
    expect(button('Remove beach')).toBeDefined();
  });

  it('writes the tags of a part in the history', async () => {
    const stored = { category_id: 4, person_id: null, memo: null };
    current = detail({}, two, [
      {
        actor: 'web',
        entityType: 'transaction',
        before: { allocations: [{ ...stored, amount_minor: -750 }] },
        after: {
          allocations: [
            {
              ...stored,
              amount_minor: -750,
              person_id: 2,
              memo: 'cake',
              tags: ['Alps', 'beach'],
            },
            { ...stored, amount_minor: -500, tags: [] },
          ],
        },
        reason: null,
        occurredAt: '2026-02-04T10:00:00Z',
      },
    ]);
    await render();
    expect(textOf(panel())).toContain(
      'Split: $7.50 Food → $7.50 Food for Sam “cake” (Alps, beach); $5.00 Food',
    );
  });
});
