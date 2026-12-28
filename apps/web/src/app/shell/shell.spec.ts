import { provideHttpClient, withFetch } from '@angular/common/http';
import {
  HttpTestingController,
  provideHttpClientTesting,
} from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { provideRouter, Router } from '@angular/router';
import { provideRnForgeColorMode } from '@rn-forge/ng/core';
import { provideApiClient } from '../core/api-client';
import { answerAll, Failure } from '../shared/testing/api-stub';
import { ApiState } from './api-state';
import { Shell } from './shell';

const PAGES = [
  ['Overview', '/overview'],
  ['Spending', '/spending'],
  ['Recurring', '/recurring'],
  ['Savings', '/savings'],
  ['Transactions', '/transactions'],
  ['Statements', '/statements'],
  ['Review', '/review'],
  ['Import', '/import'],
  ['Rules', '/rules'],
];

const links = (root: ParentNode, selector: string) =>
  [...root.querySelectorAll(selector)].map((link) => [
    link.textContent?.trim(),
    link.getAttribute('href'),
  ]);

const text = (element: Element | null | undefined) =>
  element?.textContent?.replace(/\s+/g, ' ').trim();

const button = (root: ParentNode, name: string) =>
  [...root.querySelectorAll('button')].find(
    (candidate) => text(candidate) === name,
  );

describe('Shell', () => {
  beforeEach(() => {
    localStorage.clear();
    TestBed.configureTestingModule({
      providers: [
        provideRouter(
          PAGES.map(([, path]) => ({ path: path.slice(1), children: [] })),
        ),
        provideHttpClient(withFetch()),
        provideHttpClientTesting(),
        ...provideApiClient(),
        provideRnForgeColorMode({ storageKey: 'spendlens.theme' }),
      ],
    });
  });

  const render = async (apiState: ApiState = { status: 'up' }) => {
    const fixture = TestBed.createComponent(Shell);
    fixture.componentRef.setInput('apiState', apiState);
    await fixture.whenStable();
    const el = fixture.nativeElement as HTMLElement;
    const rail = () => el.querySelector('[data-testid="rail"]') as HTMLElement;
    const bar = () =>
      el.querySelector('[data-testid="top-bar"]') as HTMLElement;
    return { fixture, el, rail, bar };
  };

  it('links the nine pages in the order of the groups', async () => {
    const { rail } = await render();
    expect(links(rail(), 'nav[aria-label="Primary"] a')).toEqual(PAGES);
  });

  it('separates the three groups with a rule', async () => {
    const { rail } = await render();
    const items = [...rail().querySelectorAll('nav li')].map((item) =>
      item.getAttribute('role') === 'separator' ? '-' : text(item),
    );
    expect(items).toEqual([
      'Overview',
      'Spending',
      'Recurring',
      'Savings',
      '-',
      'Transactions',
      'Statements',
      '-',
      'Review',
      'Import',
      'Rules',
    ]);
  });

  it('marks the current page', async () => {
    const { fixture, rail } = await render();
    await TestBed.inject(Router).navigateByUrl('/spending');
    await fixture.whenStable();
    const current = [...rail().querySelectorAll('[aria-current="page"]')];
    expect(current.map((link) => link.getAttribute('href'))).toEqual([
      '/spending',
    ]);
  });

  it('links the nine pages from the menu', async () => {
    const { fixture, bar } = await render();
    bar()
      .querySelector<HTMLButtonElement>('[data-testid="menu-button"]')
      ?.click();
    await fixture.whenStable();
    expect(links(document, 'rnf-menu a')).toEqual(PAGES);
  });

  it('keeps the skip link first', async () => {
    const { el } = await render();
    const first = el.querySelector('a[href], button, [tabindex]');
    expect(text(first)).toBe('Skip to content');
  });

  it('starts on System and persists the theme chosen in the top bar', async () => {
    const { fixture, bar } = await render();
    const pressed = () =>
      bar().querySelector('rnf-theme-toggle [aria-pressed="true"]')
        ?.textContent;
    expect(pressed()).toContain('System');
    [...bar().querySelectorAll<HTMLButtonElement>('rnf-theme-toggle button')]
      .find((option) => option.textContent?.includes('Dark'))
      ?.click();
    await fixture.whenStable();
    expect(pressed()).toContain('Dark');
    expect(localStorage.getItem('spendlens.theme')).toBe('dark');
    expect(document.documentElement.style.colorScheme).toBe('dark');
  });

  it('offers the three themes and marks the current one', async () => {
    const { fixture, rail } = await render();
    const open = async () => {
      button(rail(), 'Theme')?.click();
      await fixture.whenStable();
      return [
        ...document.querySelectorAll<HTMLElement>('[role="menuitemradio"]'),
      ];
    };
    const checked = (items: HTMLElement[]) =>
      items.map((item) => item.getAttribute('aria-checked'));
    const items = await open();
    expect(items.map(text)).toEqual(['System', 'Light', 'Dark']);
    expect(checked(items)).toEqual(['true', 'false', 'false']);
    items[2].click();
    await fixture.whenStable();
    expect(localStorage.getItem('spendlens.theme')).toBe('dark');
    expect(checked(await open())).toEqual(['false', 'false', 'true']);
  });

  it('moves focus to the content from the skip link', async () => {
    const { el } = await render();
    document.body.appendChild(el);
    el.querySelector<HTMLAnchorElement>('a[href="#main-content"]')?.click();
    expect(document.activeElement?.id).toBe('main-content');
    el.remove();
  });

  it('says Online, Checking and Offline', async () => {
    const { fixture, rail } = await render();
    const state = () => rail().querySelector('[data-testid="api-state"]');
    const cases: [ApiState, string, number][] = [
      [{ status: 'up' }, 'Online', 0],
      [{ status: 'checking' }, 'Checking', 0],
      [{ status: 'down', message: 'gone' }, 'Offline', 1],
    ];
    for (const [apiState, word, buttons] of cases) {
      fixture.componentRef.setInput('apiState', apiState);
      await fixture.whenStable();
      expect(state()?.getAttribute('role')).toBe('status');
      expect(text(state())).toBe(word);
      expect(state()?.querySelectorAll('button')).toHaveLength(buttons);
    }
  });

  it('opens the problem when the API is down', async () => {
    const { fixture, rail } = await render({
      status: 'down',
      message: 'gone',
    });
    button(rail(), 'Offline')?.click();
    await fixture.whenStable();
    const dialog = document.querySelector('[role="dialog"]');
    expect(dialog?.getAttribute('aria-label')).toBe('API problem');
    expect(dialog?.textContent).toContain('gone');
  });

  it('shows the API state and the problem in the top bar', async () => {
    const { fixture, bar } = await render();
    const status = () => bar().querySelector('[data-testid="api-state"]');
    expect(status()?.textContent).toContain('API connected');
    fixture.componentRef.setInput('apiState', {
      status: 'down',
      message: 'gone',
    });
    await fixture.whenStable();
    expect(status()?.textContent).toContain('API unavailable');
    expect(status()?.textContent).toContain('gone');
  });

  const reviewLink = async (reply: () => unknown) => {
    const { fixture, rail } = await render();
    await answerAll(TestBed.inject(HttpTestingController), reply);
    await fixture.whenStable();
    return text(rail().querySelector('nav a[href="/review"]'));
  };

  const counts = (values: Record<string, number>) => () => ({
    currency: 'USD',
    items: [],
    counts: values,
  });

  it('shows the open review count beside Review', async () => {
    expect(
      await reviewLink(counts({ unclassified: 4, import_collision: 1 })),
    ).toBe('Review 5');
  });

  it('shows no count at zero', async () => {
    expect(await reviewLink(counts({ unclassified: 0 }))).toBe('Review');
  });

  it('shows no count when it cannot be loaded', async () => {
    expect(await reviewLink(() => new Failure('away'))).toBe('Review');
  });
});
