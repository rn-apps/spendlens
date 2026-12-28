import { HttpTestingController } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { answerAll, Answer, Failure } from '../../shared/testing/api-stub';
import {
  hrefOf,
  openPage,
  setUpPage,
  textOf,
} from '../../shared/testing/page-host';
import { RecurringPage } from './recurring-page';

const series = {
  cadence: 'monthly',
  lastBilled: '2026-03-05',
  typicalAmountMinor: 1000,
  annualCostMinor: 12000,
  active: true,
  stepUp: null,
};
const items = [
  {
    ...series,
    merchantId: 1,
    merchantName: 'Old service',
    transactionIds: [1, 2, 3],
    annualCostMinor: 24000,
    active: false,
  },
  {
    ...series,
    merchantId: 2,
    merchantName: 'Service A',
    transactionIds: [4, 5, 6, 7],
    typicalAmountMinor: 1500,
    annualCostMinor: 18000,
    stepUp: {
      oldAmountMinor: 1000,
      newAmountMinor: 1500,
      firstTransactionIdAtNewAmount: 6,
    },
  },
];
const answer: Answer = () => ({ currency: 'USD', items });

describe('RecurringPage', () => {
  let fixture: ComponentFixture<unknown>;
  let el: HTMLElement;
  let http: HttpTestingController;

  beforeEach(() => {
    setUpPage('recurring', RecurringPage);
    http = TestBed.inject(HttpTestingController);
  });

  const settle = async (reply = answer) => {
    await answerAll(http, reply);
    await fixture.whenStable();
  };
  const render = async (reply = answer) => {
    fixture = await openPage('/recurring');
    el = fixture.nativeElement as HTMLElement;
    await settle(reply);
  };
  const rows = () => [...el.querySelectorAll('[data-testid="series"]')];

  it('lists active series first, then those that may have ended', async () => {
    await render();
    expect(rows().map((row) => row.querySelector('h3')?.textContent)).toEqual([
      expect.stringContaining('Service A'),
      expect.stringContaining('Old service'),
    ]);
    expect(textOf(rows()[0])).toContain('Monthly');
    expect(textOf(rows()[0])).toContain('$15.00');
    expect(textOf(rows()[0])).toContain('$180.00');
    expect(textOf(rows()[0])).toContain('Mar 5, 2026');
    expect(textOf(el)).toContain('May have ended');
    expect(textOf(rows()[1])).toContain('Possibly ended');
  });

  it('links a series and its price rise to exactly their rows', async () => {
    await render();
    const all = hrefOf(rows()[0], '$180.00');
    expect(all).toContain('period=all');
    expect(all).toContain('ids=4&ids=5&ids=6&ids=7');
    const rise = hrefOf(rows()[0], 'Price up from $10.00 to $15.00');
    expect(rise).toContain('ids=6&ids=7');
    expect(rise).not.toContain('ids=5');
  });

  it('says what to do when there is nothing', async () => {
    await render(() => ({ currency: 'USD', items: [] }));
    expect(textOf(el)).toContain('Import a statement');
  });

  it('shows a problem and retries', async () => {
    await render(() => new Failure('database is away'));
    expect(el.querySelector('[role="alert"]')?.textContent).toContain(
      'database is away',
    );
    [...el.querySelectorAll('button')]
      .find((b) => b.textContent?.trim() === 'Retry')
      ?.click();
    await settle();
    expect(rows()).toHaveLength(2);
  });
});
