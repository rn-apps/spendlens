import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { hrefOf, textOf } from '../../shared/testing/page-host';
import {
  AttentionLine,
  NeedsAttention,
  periodLines,
  reviewLines,
} from './needs-attention';

const format = (minor: number) => `$${(minor / 100).toFixed(2)}`;
const period = (reviewCount: number, otherCount: number, out = 4500) =>
  periodLines(
    { reviewCount, otherCount, otherOutflowMinor: out },
    format,
    (drill) => ({ ...drill }),
  );

describe('NeedsAttention', () => {
  let fixture: ComponentFixture<NeedsAttention>;
  let el: HTMLElement;

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideRouter([])] });
  });

  const render = async (
    inPeriod: AttentionLine[],
    inReview: AttentionLine[] | null,
  ) => {
    fixture = TestBed.createComponent(NeedsAttention);
    fixture.componentRef.setInput('period', inPeriod);
    fixture.componentRef.setInput('review', inReview);
    await fixture.whenStable();
    el = fixture.nativeElement as HTMLElement;
  };
  const headings = () => [...el.querySelectorAll('h3')].map(textOf);
  const lines = () =>
    [...el.querySelectorAll('li')].map((li) => textOf(li).trim());

  it('lists every line with its count, text and link', async () => {
    await render(
      period(2, 3),
      reviewLines({
        unclassified: 7,
        ambiguous_transfer: 1,
        unmatched_card_payment: 2,
        import_collision: 3,
        reconciliation_exception: 4,
      }),
    );
    expect(headings()).toEqual(['In this period', 'In Review, for all time']);
    expect(lines()).toEqual([
      '2 suspected duplicates left out until reviewed',
      '3 rows with no known type, such as a deposit, a tax refund or a check, are not counted ($45.00 paid out). Set a type to count them.',
      '7 Unclassified',
      '1 Unclear transfers',
      '2 Card payments',
      '3 Possible duplicates',
      '4 Statement differences',
    ]);
    expect(hrefOf(el, 'suspected')).toBe('/transactions?status=review');
    expect(hrefOf(el, 'no known type')).toBe('/transactions?type=other');
    expect(hrefOf(el, 'Card payments')).toBe(
      '/review?kind=unmatched_card_payment',
    );
  });

  it('words one duplicate and one row in the singular', async () => {
    await render(period(1, 1), []);
    expect(lines()).toEqual([
      '1 suspected duplicate left out until reviewed',
      '1 row with no known type, such as a deposit, a tax refund or a check, is not counted ($45.00 paid out). Set a type to count it.',
    ]);
  });

  it('leaves the amount out when nothing was paid out', async () => {
    await render(period(0, 2, 0), []);
    expect(lines()).toEqual([
      '2 rows with no known type, such as a deposit, a tax refund or a check, are not counted. Set a type to count them.',
    ]);
  });

  it('leaves out a kind at zero and a heading without lines', async () => {
    await render(
      period(0, 0),
      reviewLines({ unclassified: 0, import_collision: 2 }),
    );
    expect(headings()).toEqual(['In Review, for all time']);
    expect(lines()).toEqual(['2 Possible duplicates']);
    await render(period(1, 0), []);
    expect(headings()).toEqual(['In this period']);
  });

  it('says nothing needs attention only with known counts', async () => {
    await render([], []);
    expect(textOf(el)).toContain('Nothing needs attention.');
    await render([], null);
    expect(textOf(el)).not.toContain('Nothing needs attention.');
    await render(period(1, 0), []);
    expect(textOf(el)).not.toContain('Nothing needs attention.');
  });

  it('draws the count in the second accent on its tint', async () => {
    await render(period(2, 0), []);
    const count = el.querySelector('li a span') as HTMLElement;
    expect(count.textContent?.trim()).toBe('2');
    for (const name of [
      'rounded-full',
      'font-semibold',
      'bg-(--app-accent-2-muted)',
      'text-(--app-accent-2-text)',
    ]) {
      expect(count.classList).toContain(name);
    }
    expect((el.querySelector('li a') as HTMLElement).classList).toContain(
      'min-h-11',
    );
  });
});
