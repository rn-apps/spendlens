import { HttpTestingController } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { answerAll, Answer, Failure } from '../../shared/testing/api-stub';
import {
  hrefOf,
  openPage,
  setUpPage,
  textOf,
} from '../../shared/testing/page-host';
import { SavingsPage } from './savings-page';

const item = {
  type: 'price_increase',
  assumptions: 'The old price needs to be confirmed.',
  uncertainty: 'medium',
  statusNote: null,
  counted: true,
};
const open = {
  ...item,
  id: 1,
  title: 'Price rise: Service A',
  status: 'proposed',
  moves: ['accepted', 'rejected'],
  estAnnualEffectMinor: 6000,
  transactionIds: [4, 5],
};
const turnedDown = {
  ...item,
  id: 2,
  title: 'Subscription: Service B',
  status: 'rejected',
  moves: ['proposed'],
  estAnnualEffectMinor: 2000,
  transactionIds: [8],
  counted: false,
};
const listed = {
  currency: 'USD',
  totalMinor: 6000,
  items: [open, turnedDown],
};
const planned = {
  ...listed,
  items: [
    { ...open, status: 'accepted', moves: ['completed', 'rejected'] },
    turnedDown,
  ],
};
const answer: Answer = () => listed;

describe('SavingsPage', () => {
  let fixture: ComponentFixture<unknown>;
  let el: HTMLElement;
  let http: HttpTestingController;

  beforeEach(() => {
    setUpPage('savings', SavingsPage);
    http = TestBed.inject(HttpTestingController);
  });

  const settle = async (reply = answer) => {
    const seen = await answerAll(http, reply);
    await fixture.whenStable();
    return seen;
  };
  const render = async (reply = answer) => {
    fixture = await openPage('/savings');
    el = fixture.nativeElement as HTMLElement;
    await settle(reply);
  };
  const cards = () => [...el.querySelectorAll('[data-testid="opportunity"]')];
  const button = (text: string) =>
    [...el.querySelectorAll('button')].find(
      (b) => b.textContent?.trim() === text,
    );
  const buttonsOf = (card: Element) =>
    [...card.querySelectorAll('button')].map((b) => b.textContent?.trim());

  it('shows the total and each opportunity with its evidence', async () => {
    await render();
    expect(textOf(el.querySelector('app-kpi-card') as Element)).toContain(
      '$60.00',
    );
    expect(cards()).toHaveLength(1);
    const card = textOf(cards()[0]);
    expect(card).toContain('Price rise: Service A');
    expect(card).toContain('$60.00 a year');
    expect(card).toContain('The old price needs to be confirmed.');
    expect(card).toContain('Medium uncertainty');
    const link = hrefOf(cards()[0], 'See 2 transactions');
    expect(link).toContain('period=all');
    expect(link).toContain('ids=4&ids=5');
    expect(buttonsOf(cards()[0])).toEqual(['Plan it', 'Not for us']);
  });

  it('keeps rejected ones behind a switch', async () => {
    await render();
    (el.querySelector('input[role="switch"]') as HTMLInputElement).click();
    await fixture.whenStable();
    expect(cards()).toHaveLength(2);
    expect(buttonsOf(cards()[1])).toEqual(['Bring back']);
  });

  it('moves an opportunity and offers only the next moves', async () => {
    await render();
    button('Plan it')?.click();
    await new Promise((resolve) => setTimeout(resolve));
    const [request] = http.match('/v1/savings/1');
    const body: unknown = request.request.body;
    expect(request.request.method).toBe('PATCH');
    request.flush(planned);
    await settle();
    expect(typeof body === 'string' ? body : JSON.stringify(body)).toContain(
      '"status":"accepted"',
    );
    expect(buttonsOf(cards()[0])).toEqual(['Done', 'Not for us']);
  });

  it('checks again', async () => {
    await render();
    button('Check again')?.click();
    const seen = await settle(() => ({ ...listed, items: [] }));
    expect(seen).toEqual(['/v1/savings/refresh']);
    expect(textOf(el)).toContain('Import a statement');
  });

  it('says when a move fails and keeps the list', async () => {
    await render();
    button('Plan it')?.click();
    await settle(() => new Failure('cannot move'));
    expect(el.querySelector('[role="alert"]')?.textContent).toContain(
      'cannot move',
    );
    expect(cards()).toHaveLength(1);
  });

  it('says what to do when there is nothing', async () => {
    await render(() => ({ currency: 'USD', totalMinor: 0, items: [] }));
    expect(textOf(el)).toContain('Import a statement');
    expect(button('Check again')).toBeDefined();
  });

  it('shows a problem and retries', async () => {
    await render(() => new Failure('database is away'));
    expect(el.querySelector('[role="alert"]')?.textContent).toContain(
      'database is away',
    );
    button('Retry')?.click();
    await settle();
    expect(cards()).toHaveLength(1);
  });
});
