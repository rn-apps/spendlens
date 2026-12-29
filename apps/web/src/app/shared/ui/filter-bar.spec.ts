import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter, Router } from '@angular/router';
import { TODAY } from '../filter-state';
import { FilterBar } from './filter-bar';

describe('FilterBar', () => {
  let fixture: ComponentFixture<FilterBar>;
  let el: HTMLElement;
  let router: Router;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        provideRouter([{ path: '**', children: [] }]),
        { provide: TODAY, useValue: () => new Date(2026, 2, 15) },
      ],
    });
    router = TestBed.inject(Router);
  });

  const settle = async () => {
    await new Promise<void>((done) => setTimeout(done));
    await fixture.whenStable();
  };

  const render = async (url: string, tags?: object[]) => {
    await router.navigateByUrl(url);
    fixture = TestBed.createComponent(FilterBar);
    fixture.componentRef.setInput('accounts', [
      { id: 1, label: 'Everyday', group: 'Bank A' },
      { id: 2, label: 'Card', group: 'Bank B' },
    ]);
    fixture.componentRef.setInput('people', [{ id: 3, label: 'Sam' }]);
    fixture.componentRef.setInput('categories', [{ id: 4, label: 'Food' }]);
    if (tags) fixture.componentRef.setInput('tags', tags);
    el = fixture.nativeElement as HTMLElement;
    document.body.appendChild(el);
    await settle();
  };

  afterEach(() => el.remove());

  const chips = () =>
    [...el.querySelectorAll('.rnf-selection-label')].map((chip) =>
      chip.textContent?.trim(),
    );
  const button = (root: ParentNode, text: string) =>
    [...root.querySelectorAll('button')].find(
      (b) => b.textContent?.trim() === text,
    );
  const radio = (text: string) =>
    [...el.querySelectorAll('rnf-segmented-control label')]
      .find((label) => label.textContent?.trim() === text)
      ?.querySelector('input');

  it('checks the period and switches preset', async () => {
    await render('/spending');
    expect(radio('12M')?.checked).toBe(true);
    radio('YTD')?.click();
    await settle();
    expect(router.url).toBe('/spending?period=ytd');
  });

  it('offers date fields for a custom range', async () => {
    await render('/overview?from=2026-01-05&to=2026-01-20');
    const [from, to] =
      el.querySelectorAll<HTMLInputElement>('input[type=date]');
    expect([from.value, to.value]).toEqual(['2026-01-05', '2026-01-20']);
    to.value = '2026-01-25';
    to.dispatchEvent(new Event('change'));
    await settle();
    expect(router.url).toBe('/overview?from=2026-01-05&to=2026-01-25');
  });

  it('hides the date fields for a preset', async () => {
    await render('/overview');
    expect(el.querySelector('input[type=date]')).toBeNull();
  });

  it('picks several accounts from a grouped popover', async () => {
    await render('/overview');
    button(el, 'Accounts')?.click();
    await settle();
    const boxes = () => [
      ...document.querySelectorAll<HTMLInputElement>(
        'rnf-popover input[type=checkbox]',
      ),
    ];
    expect(
      [...document.querySelectorAll('rnf-popover legend')].map((l) =>
        l.textContent?.trim(),
      ),
    ).toEqual(['Bank A', 'Bank B']);
    boxes()[0].click();
    await settle();
    boxes()[1].click();
    await settle();
    expect(router.url).toBe('/overview?accountId=1&accountId=2');
    boxes()[0].click();
    await settle();
    expect(router.url).toBe('/overview?accountId=2');
  });

  it('shows a removable chip for each set filter', async () => {
    await render(
      '/overview?accountId=1&personId=3&categoryId=4&merchantId=9&period=3m',
    );
    expect(chips()).toEqual([
      'Account: Everyday',
      'Person: Sam',
      'Category: Food',
      'Merchant: #9',
    ]);
    el.querySelector<HTMLButtonElement>(
      'button[aria-label="Remove Person: Sam"]',
    )?.click();
    await settle();
    expect(router.url).not.toContain('personId');
    expect(chips()).toHaveLength(3);
  });

  it('clears all but the period', async () => {
    await render('/overview?period=3m&accountId=1&categoryId=4');
    button(el, 'Clear')?.click();
    await settle();
    expect(router.url).toBe('/overview?period=3m');
    expect(chips()).toEqual([]);
    expect(button(el, 'Clear')).toBeUndefined();
  });

  it('filters by tag', async () => {
    await render('/overview', [{ id: 6, label: 'Alps' }]);
    button(el, 'Tags')?.click();
    await settle();
    document
      .querySelector<HTMLInputElement>('rnf-popover input[type=checkbox]')
      ?.click();
    await settle();
    expect(router.url).toBe('/overview?tagId=6');
    expect(chips()).toEqual(['Tag: Alps']);
    el.querySelector<HTMLButtonElement>(
      'button[aria-label="Remove Tag: Alps"]',
    )?.click();
    await settle();
    expect(router.url).toBe('/overview');
  });

  it('wraps on a narrow screen', async () => {
    await render('/overview');
    expect(el.classList).toContain('flex-wrap');
  });
});
