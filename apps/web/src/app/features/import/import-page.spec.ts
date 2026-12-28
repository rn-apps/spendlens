import { HttpTestingController } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { Answer, answerAll, Failure } from '../../shared/testing/api-stub';
import { openPage, setUpPage, textOf } from '../../shared/testing/page-host';
import { ImportPage } from './import-page';

const account = (id: number, name: string) => ({
  id,
  name,
  institution: 'Bank A',
  accountType: 'checking',
});
const job = {
  id: 9,
  fileName: 'jan.csv',
  accountName: 'Everyday',
  status: 'succeeded',
  rowsRead: 4,
  rowsNew: 3,
  rowsMatched: 1,
  rowsDuplicate: 0,
  rowsSkipped: 0,
  startedAt: '2026-01-31T10:00:00Z',
};
const outcome = (changes: object = {}) => ({
  outcome: 'imported',
  importJobId: 10,
  rowsRead: 12,
  rowsNew: 8,
  rowsMatched: 1,
  rowsDuplicate: 2,
  rowsSkipped: 1,
  rowsReview: 0,
  ...changes,
});

const answer: Answer = (path) => {
  switch (path) {
    case '/v1/accounts':
      return { items: [account(1, 'Everyday'), account(2, 'Card')] };
    case '/v1/imports':
      return { items: [job], nextPageToken: null };
    default:
      return { items: [] };
  }
};

describe('ImportPage', () => {
  let fixture: ComponentFixture<unknown>;
  let el: HTMLElement;
  let http: HttpTestingController;

  beforeEach(() => {
    setUpPage('import', ImportPage);
    http = TestBed.inject(HttpTestingController);
  });

  const settle = async (reply = answer) => {
    const seen = await answerAll(http, reply);
    await fixture.whenStable();
    return seen;
  };
  const render = async (reply = answer) => {
    fixture = await openPage('/import');
    el = fixture.nativeElement as HTMLElement;
    await settle(reply);
  };
  const tick = () => new Promise((resolve) => setTimeout(resolve));
  const files = () =>
    [...el.querySelectorAll('[data-testid="files"] li')].map(textOf);
  const chooseAccount = async (id: string) => {
    const select = el.querySelector('select') as HTMLSelectElement;
    select.value = id;
    select.dispatchEvent(new Event('change'));
    await fixture.whenStable();
  };
  const drop = async (...names: string[]) => {
    const event = new Event('drop', { bubbles: true, cancelable: true });
    Object.defineProperty(event, 'dataTransfer', {
      value: { files: names.map((name) => new File(['a'], name)) },
    });
    el.querySelector('[data-testid="drop"]')?.dispatchEvent(event);
    await tick();
    await fixture.whenStable();
  };
  /** The next request of `method`, once the app has made it. */
  const next = async (method: string) => {
    for (let i = 0; i < 20; i++) {
      const [found] = http.match((r) => r.method === method);
      if (found) return found;
      await tick();
    }
    throw new Error(`no ${method} request`);
  };

  it('takes several files once an account is chosen', async () => {
    await render();
    const input = el.querySelector('input[type=file]') as HTMLInputElement;
    expect(input.multiple).toBe(true);
    expect(input.disabled).toBe(true);
    await drop('a.csv');
    expect(files()).toEqual([]);
    await chooseAccount('2');
    expect(input.disabled).toBe(false);
  });

  it('uploads one at a time and shows each outcome', async () => {
    await render();
    await chooseAccount('2');
    await drop('a.csv', 'b.csv', 'c.csv');
    expect(files()[0]).toContain('Uploading');
    expect(files()[1]).toContain('Waiting');

    const first = await next('POST');
    const body = first.request.body as FormData;
    expect(body.get('accountId')).toBe('2');
    expect((body.get('file') as File).name).toBe('a.csv');
    first.flush(outcome({ rowsReview: 2 }));
    await tick();
    // The history is asked for again after each file.
    const history = await next('GET');
    expect(history.request.url).toBe('/v1/imports');
    history.flush({ items: [job], nextPageToken: null });
    await tick();
    expect(files()[0]).toContain(
      'Imported: 8 new, 1 matched, 2 duplicate, 1 skipped, 2 to review',
    );

    (await next('POST')).flush(
      { title: 'Bad', status: 422, detail: 'no parser reads this file' },
      {
        status: 422,
        statusText: 'Unprocessable',
        headers: { 'Content-Type': 'application/problem+json' },
      },
    );
    (await next('GET')).flush({ items: [job], nextPageToken: null });
    (await next('POST')).flush(
      outcome({ outcome: 'already_imported', importJobId: null }),
    );
    await settle();
    expect(files()[1]).toContain('Failed: no parser reads this file');
    expect(files()[2]).toContain('Already imported');
  });

  it('says how to add an account when there is none', async () => {
    await render((path, query) =>
      path === '/v1/accounts' ? { items: [] } : answer(path, query),
    );
    expect(textOf(el)).toContain('spendlens account add');
    expect(el.querySelector('input[type=file]')).toBeNull();
  });

  it('lists the history and loads more of it', async () => {
    await render((path, query) =>
      path === '/v1/imports'
        ? {
            items: [
              { ...job, fileName: query.get('pageToken') ? 'old' : 'new' },
            ],
            nextPageToken: query.get('pageToken') ? null : 'p2',
          }
        : answer(path, query),
    );
    expect(textOf(el)).toContain('new');
    expect(textOf(el)).toContain('3 new');
    [...el.querySelectorAll('button')]
      .find((b) => b.textContent?.trim() === 'Load more')
      ?.click();
    const seen = await settle((path, query) =>
      path === '/v1/imports'
        ? {
            items: [{ ...job, id: 8, fileName: 'older.csv' }],
            nextPageToken: null,
          }
        : answer(path, query),
    );
    expect(seen[0]).toContain('pageToken=p2');
    expect(textOf(el)).toContain('older.csv');
  });

  it('says what to do when nothing was imported', async () => {
    await render((path, query) =>
      path === '/v1/imports'
        ? { items: [], nextPageToken: null }
        : answer(path, query),
    );
    expect(textOf(el)).toContain('Choose an account and add a statement');
  });

  it('shows a history problem and retries', async () => {
    await render((path, query) =>
      path === '/v1/imports'
        ? new Failure('database is away')
        : answer(path, query),
    );
    expect(el.querySelector('[role="alert"]')?.textContent).toContain(
      'database is away',
    );
    [...el.querySelectorAll('button')]
      .find((b) => b.textContent?.trim() === 'Retry')
      ?.click();
    await settle();
    expect(textOf(el)).toContain('jan.csv');
  });
});
