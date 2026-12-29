import { HttpTestingController } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { By } from '@angular/platform-browser';
import { Router } from '@angular/router';
import { answerAll, Answer, Failure } from '../../shared/testing/api-stub';
import {
  hrefOf,
  openPage,
  setUpPage,
  textOf,
} from '../../shared/testing/page-host';
import { Chart } from '../../shared/ui/chart';
import { SpendingPage } from './spending-page';

// Eleven categories, so four of them make up Other.
const top = Array.from({ length: 11 }, (_, i) => ({
  key: i + 1,
  label: `Category ${i + 1}`,
  amountMinor: 1100 - 100 * i,
}));
const within = [
  { key: 12, label: 'Sub A', amountMinor: 700 },
  { key: 1, label: 'Category 1', amountMinor: 300 },
];

const answer: Answer = (path, query) => {
  const drilled = query.get('dimension') === 'category';
  switch (path) {
    case '/v1/categories':
      return {
        items: [{ id: 4, name: 'Food', children: [{ id: 5, name: 'Dining' }] }],
      };
    case '/v1/analytics/summary':
      return {
        currency: 'USD',
        current: { netSpendMinor: 6600, grossSpendMinor: 13200 },
        previous: null,
      };
    case '/v1/analytics/breakdown':
      return { currency: 'USD', items: drilled ? within : top };
    case '/v1/analytics/trend':
      return {
        currency: 'USD',
        items: (drilled ? within : top).map((row) => ({
          ...row,
          month: '2026-02-01',
        })),
      };
    default:
      return { items: [] };
  }
};

describe('SpendingPage', () => {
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
    setUpPage('spending', SpendingPage);
    http = TestBed.inject(HttpTestingController);
  });

  afterEach(() => vi.unstubAllGlobals());

  const settle = async (reply = answer) => {
    seen = await answerAll(http, reply);
    await fixture.whenStable();
  };
  const render = async (url = '/spending?period=3m', reply = answer) => {
    fixture = await openPage(url);
    el = fixture.nativeElement as HTMLElement;
    await settle(reply);
  };
  const chart = () =>
    fixture.debugElement.query(By.directive(Chart)).componentInstance as Chart;
  const rows = () => [
    ...el.querySelectorAll('[data-testid="ranked"] tbody tr'),
  ];
  const button = (text: string) =>
    [...el.querySelectorAll('button')].find(
      (b) => b.textContent?.trim() === text,
    );
  const radio = (text: string) =>
    [...el.querySelectorAll('rnf-segmented-control label')]
      .find((label) => label.textContent?.trim() === text)
      ?.querySelector('input');
  const url = () => TestBed.inject(Router).url;

  it('ranks top categories with their share of net spend', async () => {
    await render();
    expect(rows()).toHaveLength(11);
    expect(textOf(rows()[0])).toContain('$11.00');
    expect(textOf(rows()[0])).toContain('17%');
    expect(hrefOf(rows()[0], '$11.00')).toContain('categoryId=1');
    expect(seen.some((u) => u.includes('dimension=top_category'))).toBe(true);
  });

  it('filters every figure by the tag in the URL', async () => {
    await render('/spending?period=3m&tagId=1');
    const asked = seen.filter((u) => u.startsWith('/v1/analytics/'));
    expect(asked.length).toBeGreaterThan(0);
    for (const request of asked) expect(request).toContain('tagId=1');
    expect(button('Tags')).toBeDefined();
  });

  it('stacks the top seven and Other by month', async () => {
    await render();
    const series = chart().series();
    expect(series.map((s) => s.label)).toEqual([
      ...top.slice(0, 7).map((row) => row.label),
      'Other',
    ]);
    expect(series[7].values).toEqual([1000]);
    const months = el.querySelector('[data-testid="months"]') as HTMLElement;
    expect(hrefOf(months, '$11.00')).toContain('categoryId=1&');
    expect(hrefOf(months, '$11.00')).toContain('from=2026-02-01&to=2026-02-28');
    const other = [...months.querySelectorAll('tbody td')].pop() as Element;
    expect(textOf(other).trim()).toBe('$10.00');
    expect(other.querySelector('a')).toBeNull();
  });

  it('opens a segment, but not Other', async () => {
    await render();
    const router = TestBed.inject(Router);
    chart().datumClick.emit({
      categoryKey: '2026-02-01',
      seriesKey: 'other',
    });
    await fixture.whenStable();
    expect(router.url).toBe('/spending?period=3m');
    chart().datumClick.emit({ categoryKey: '2026-02-01', seriesKey: 'k2' });
    await fixture.whenStable();
    expect(router.url).toContain('/transactions?');
    expect(router.url).toContain('categoryId=2');
  });

  it('switches the dimension and the measure in the URL', async () => {
    await render();
    radio('Gross')?.click();
    await settle();
    expect(url()).toContain('measure=gross');
    expect(textOf(rows()[0])).toContain('8%');
    radio('Person')?.click();
    await settle();
    expect(url()).toContain('by=person');
    expect(seen.some((u) => u.includes('dimension=person'))).toBe(true);
    expect(hrefOf(rows()[0], '$11.00')).toContain('personId=1');
    expect(hrefOf(rows()[0], '$11.00')).not.toContain('type=refund');
  });

  it('shows the subcategories of a chosen category', async () => {
    await render();
    button('Category 1')?.click();
    await settle();
    expect(url()).toBe('/spending?period=3m&within=1');
    expect(seen.find((u) => u.includes('dimension=category'))).toContain(
      'categoryId=1',
    );
    expect(textOf(el)).toContain('Subcategories of Category 1');
    expect(hrefOf(rows()[0], '$7.00')).toContain('categoryId=12');
    // Spend filed on the parent itself has no filter of its own.
    expect(textOf(rows()[1])).toContain('(no subcategory)');
    expect(rows()[1].querySelector('a')).toBeNull();
    button('All categories')?.click();
    await settle();
    expect(url()).toBe('/spending?period=3m');
  });

  it('says what to do when there is nothing', async () => {
    await render('/spending', (path, query) =>
      path === '/v1/analytics/breakdown' || path === '/v1/analytics/trend'
        ? { currency: 'USD', items: [] }
        : answer(path, query),
    );
    expect(textOf(el)).toContain('Import a statement');
  });

  it('shows a problem and retries', async () => {
    await render('/spending', (path, query) =>
      path === '/v1/analytics/trend'
        ? new Failure('database is away')
        : answer(path, query),
    );
    expect(el.querySelector('[role="alert"]')?.textContent).toContain(
      'database is away',
    );
    button('Retry')?.click();
    await settle();
    expect(rows()).toHaveLength(11);
  });

  it('names the chosen category from the category tree', async () => {
    await render('/spending?categoryId=5');
    expect(textOf(el)).toContain('Category: Dining');
  });
});
