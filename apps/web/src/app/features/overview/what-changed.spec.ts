import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { textOf } from '../../shared/testing/page-host';
import { ChangedRow, changedRows, WhatChanged } from './what-changed';

const rows = (
  previous: number,
  current: number,
  movers: [string, number][],
  rest: number,
) =>
  changedRows({
    currency: 'USD',
    previous,
    current,
    movers: movers.map(([label, differenceMinor], key) => ({
      key,
      label,
      amountMinor: 0,
      previousMinor: 0,
      differenceMinor,
    })),
    restDifferenceMinor: rest,
    previousQuery: { from: '2026-01-01' },
    currentQuery: { period: '3m' },
    moverQuery: (key) => ({ categoryId: [key] }),
  });

const response = () =>
  rows(
    80000,
    100000,
    [
      ['Travel', 15000],
      ['Uncategorized', -3000],
      ['Food', 2000],
    ],
    6000,
  );

describe('WhatChanged', () => {
  let fixture: ComponentFixture<WhatChanged>;
  let el: HTMLElement;

  const render = async (value: ChangedRow[] | null) => {
    TestBed.configureTestingModule({ providers: [provideRouter([])] });
    fixture = TestBed.createComponent(WhatChanged);
    fixture.componentRef.setInput('rows', value);
    await fixture.whenStable();
    el = fixture.nativeElement as HTMLElement;
  };

  const items = () => [...el.querySelectorAll('li')];
  const bars = () =>
    items().map((item) => {
      const bar = item.querySelector<HTMLElement>('[data-testid="bar"]');
      return bar && [bar.style.left, bar.style.width].map(parseFloat);
    });

  const expectBars = (expected: ([number, number] | null)[]) => {
    const found = bars();
    expect(found).toHaveLength(expected.length);
    expected.forEach((bar, i) => {
      if (!bar) {
        expect(found[i]).toBeNull();
        return;
      }
      expect(found[i]?.[0]).toBeCloseTo(bar[0]);
      expect(found[i]?.[1]).toBeCloseTo(bar[1]);
    });
  };

  it('lists the totals and the signed differences in order', async () => {
    await render(response());
    expect(textOf(el)).toContain('What changed');
    expect(items().map((item) => textOf(item).trim())).toEqual([
      'Previous period $800.00',
      'Travel ↑ +$150.00',
      'Uncategorized -$30.00',
      'Food ↑ +$20.00',
      'Everything else ↑ +$60.00',
      'This period $1,000.00',
    ]);
    const rise = items()[1].querySelector('[aria-hidden="true"]');
    expect(rise?.textContent).toContain('↑');
    const accented = items().map((item) =>
      Boolean(item.querySelector('[class~="text-(--app-accent-2-text)"]')),
    );
    expect(accented).toEqual([false, true, false, true, true, false]);
    expect(items().map((item) => Boolean(item.querySelector('a')))).toEqual([
      true,
      true,
      true,
      true,
      false,
      true,
    ]);
  });

  it('draws a waterfall on one scale, hidden from readers', async () => {
    await render(response());
    expectBars([
      [0, 80],
      [80, 15],
      [92, 3],
      [92, 2],
      [94, 6],
      [0, 100],
    ]);
    const classes = [...el.querySelectorAll('[data-testid="bar"]')].map((bar) =>
      bar.getAttribute('class'),
    );
    expect(classes[0]).toContain('bg-accent-muted');
    expect(classes[0]).toContain('border-accent');
    expect(classes[1]).toContain('bg-(--app-accent-2-muted)');
    expect(classes[1]).toContain('border-(--app-accent-2-text)');
    expect(classes[2]).toContain('bg-surface-2');
    expect(classes[2]).toContain('border-border-strong');
    expect(classes[5]).toContain('bg-accent');
    expect(classes[5]).not.toContain('bg-accent-muted');
    for (const bar of el.querySelectorAll('[data-testid="bar"]')) {
      expect(bar.closest('[aria-hidden="true"]')).not.toBeNull();
    }
  });

  it('runs below zero, with fewer movers and nothing else', async () => {
    await render(rows(1000, -3000, [['Refunded', -4000]], 0));
    expect(items().map((item) => textOf(item).trim())).toEqual([
      'Previous period $10.00',
      'Refunded -$40.00',
      'Everything else $0.00',
      'This period -$30.00',
    ]);
    expectBars([[75, 25], [0, 100], null, [0, 75]]);
  });

  it('says why there is nothing to compare with', async () => {
    await render(null);
    expect(textOf(el)).toContain(
      'There is no previous period to compare with, because this one has no start or no end.',
    );
    expect(items()).toHaveLength(0);
  });
});
