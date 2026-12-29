import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { textOf } from '../../shared/testing/page-host';
import { WhereItWent, wentRows } from './where-it-went';

type Item = [string, number, number | null];

const went = (items: Item[], netSpendMinor = 100000) =>
  wentRows({
    currency: 'USD',
    netSpendMinor,
    items: items.map(([label, amountMinor, previousMinor], key) => ({
      key,
      label,
      amountMinor,
      previousMinor,
      differenceMinor: null,
    })),
    query: (key) => ({ categoryId: [key] }),
  });

/** Ten categories: one with no spend in the period, one negative. */
const ten: Item[] = [
  ...Array.from({ length: 8 }, (_, i): Item => [`Category ${i}`, 9000 - i, 1]),
  ['Nothing', 0, 500],
  ['Refunded', -100, 0],
];

describe('WhereItWent', () => {
  let fixture: ComponentFixture<WhereItWent>;
  let el: HTMLElement;

  const render = async (value: ReturnType<typeof went>) => {
    TestBed.configureTestingModule({ providers: [provideRouter([])] });
    fixture = TestBed.createComponent(WhereItWent);
    fixture.componentRef.setInput('went', value);
    fixture.componentRef.setInput('spending', { period: '3m' });
    await fixture.whenStable();
    el = fixture.nativeElement as HTMLElement;
  };
  const rows = () => [...el.querySelectorAll('li')];
  const share = (row: Element) => row.querySelector('[data-testid="share"]');
  const change = (row: Element) => row.querySelector('[data-testid="change"]');
  const bar = (row: Element) =>
    row.querySelector<HTMLElement>('[data-testid="bar"]');

  it('shows the eight largest and counts those with an amount', async () => {
    await render(went(ten));
    expect(rows()).toHaveLength(8);
    expect(textOf(el)).not.toContain('Nothing');
    expect(textOf(el)).toContain('All 9 categories in Spending');
  });

  it('words one category', async () => {
    await render(went([['Food', 500, null]]));
    expect(textOf(el)).toContain('The 1 category in Spending');
  });

  it('says when there is none, without a link', async () => {
    await render(went([['Nothing', 0, 500]]));
    expect(textOf(el)).toContain('No spending by category.');
    expect(el.querySelector('a')).toBeNull();
  });

  it('draws each share of net spend on a track', async () => {
    await render(
      went([
        ['Over', 150000, null],
        ['Food', 37000, null],
        ['Tiny', 100, null],
      ]),
    );
    expect(rows().map((row) => textOf(share(row) as Node).trim())).toEqual([
      '150% of net spend',
      '37% of net spend',
      '<1% of net spend',
    ]);
    expect(rows().map((row) => bar(row)?.style.width)).toEqual([
      '100%',
      '37%',
      '0.1%',
    ]);
    expect(bar(rows()[1])?.classList).toContain('bg-accent');
    expect(bar(rows()[1])?.parentElement?.classList).toContain('bg-surface-2');
  });

  it('has no share for a negative amount', async () => {
    await render(went([['Refunded', -100, null]]));
    expect(share(rows()[0])).toBeNull();
    expect(bar(rows()[0])).toBeNull();
  });

  it('has no share when net spend is not above zero', async () => {
    await render(went([['Food', 100, null]], 0));
    expect(share(rows()[0])).toBeNull();
    expect(bar(rows()[0])).toBeNull();
  });

  it('words and colours the change', async () => {
    await render(
      went([
        ['Up', 3000, 2000],
        ['Down', 1000, 2000],
        ['Alone', 500, null],
      ]),
    );
    const [up, down, alone] = rows();
    expect(textOf(change(up) as Node).trim()).toBe(
      '↑ 50% more than the previous period',
    );
    expect(change(up)?.classList).toContain('text-(--app-accent-2-text)');
    expect(textOf(change(down) as Node).trim()).toBe(
      '↓ 50% less than the previous period',
    );
    expect(change(down)?.classList).toContain('text-subtle');
    expect(change(alone)).toBeNull();
  });
});
