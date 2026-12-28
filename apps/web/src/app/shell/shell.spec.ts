import { BreakpointObserver, BreakpointState } from '@angular/cdk/layout';
import { provideHttpClient, withFetch } from '@angular/common/http';
import {
  HttpTestingController,
  provideHttpClientTesting,
} from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { provideRouter, Router } from '@angular/router';
import { provideRnForgeColorMode } from '@rn-forge/ng/core';
import { Subject } from 'rxjs';
import { provideApiClient } from '../core/api-client';
import { ReviewCount } from '../shared/review-count';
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

  let attached: HTMLElement | undefined;
  afterEach(() => attached?.remove());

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

  it('keeps the skip link first', async () => {
    const { el } = await render();
    const first = el.querySelector('a[href], button, [tabindex]');
    expect(text(first)).toBe('Skip to content');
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

  it('shows the review count as a link in the top bar', async () => {
    const { fixture, bar } = await render();
    const link = () => bar().querySelector('a[href="/review"]');
    const answer = async (reply: () => unknown) => {
      await answerAll(TestBed.inject(HttpTestingController), reply);
      await fixture.whenStable();
    };
    await answer(counts({ unclassified: 5 }));
    expect(text(link())).toBe('Review 5');
    for (const reply of [
      counts({ unclassified: 0 }),
      () => new Failure('away'),
    ]) {
      void TestBed.inject(ReviewCount).refresh();
      await answer(reply);
      expect(link()).toBeNull();
    }
  });

  it('has no theme toggle and no API state in the top bar', async () => {
    const { bar } = await render();
    expect(bar().querySelector('rnf-theme-toggle')).toBeNull();
    expect(bar().querySelector('[data-testid="api-state"]')).toBeNull();
  });

  const drawer = () => document.querySelector<HTMLElement>('[role="dialog"]');

  const openDrawer = async (apiState?: ApiState) => {
    const rendered = await render(apiState);
    const { fixture, el, bar } = rendered;
    // Focus only moves between elements that are in the document.
    document.body.appendChild(el);
    attached = el;
    const menu = bar().querySelector(
      '[data-testid="menu-button"]',
    ) as HTMLButtonElement;
    menu.click();
    await fixture.whenStable();
    return { ...rendered, menu };
  };

  it('opens a drawer with the nine pages under their groups', async () => {
    const { fixture, menu } = await openDrawer();
    await answerAll(
      TestBed.inject(HttpTestingController),
      counts({ unclassified: 5 }),
    );
    await fixture.whenStable();
    expect(menu.getAttribute('aria-expanded')).toBe('true');
    const title = drawer()?.getAttribute('aria-labelledby') ?? '';
    expect(text(document.getElementById(title))).toBe('Menu');
    const nav = drawer()?.querySelector('nav[aria-label="Primary"]');
    const groups = [...(nav?.querySelectorAll('h3') ?? [])].map((heading) => [
      text(heading),
      [...(heading.nextElementSibling?.querySelectorAll('a') ?? [])].map(
        (link) => [text(link), link.getAttribute('href')],
      ),
    ]);
    const counted = PAGES.map(([label, path]) => [
      label === 'Review' ? 'Review 5' : label,
      path,
    ]);
    expect(groups).toEqual([
      ['Understand', counted.slice(0, 4)],
      ['Records', counted.slice(4, 6)],
      ['Upkeep', counted.slice(6)],
    ]);
  });

  it('marks the current page in the drawer', async () => {
    await TestBed.inject(Router).navigateByUrl('/spending');
    await openDrawer();
    const current = [...(drawer()?.querySelectorAll('[aria-current]') ?? [])];
    expect(
      current.map((link) => [
        link.getAttribute('href'),
        link.getAttribute('aria-current'),
      ]),
    ).toEqual([['/spending', 'page']]);
  });

  it.each(['/savings', '/spending'])(
    'closes the drawer when a page is chosen: %s from /spending',
    async (path) => {
      const router = TestBed.inject(Router);
      await router.navigateByUrl('/spending');
      const { fixture, menu } = await openDrawer();
      drawer()?.querySelector<HTMLAnchorElement>(`a[href="${path}"]`)?.click();
      await fixture.whenStable();
      expect(drawer()).toBeNull();
      expect(router.url).toBe(path);
      expect(menu.getAttribute('aria-expanded')).toBe('false');
    },
  );

  it('closes the drawer by its button', async () => {
    const { fixture, menu } = await openDrawer();
    expect(drawer()?.contains(document.activeElement)).toBe(true);
    drawer()
      ?.querySelector<HTMLButtonElement>('[aria-label="Close menu"]')
      ?.click();
    await fixture.whenStable();
    expect(drawer()).toBeNull();
    expect(document.activeElement).toBe(menu);
  });

  it('closes the drawer on Escape', async () => {
    const { fixture, menu } = await openDrawer();
    document.activeElement?.dispatchEvent(
      new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }),
    );
    await fixture.whenStable();
    expect(drawer()).toBeNull();
    expect(document.activeElement).toBe(menu);
  });

  it('closes the drawer on a tap outside', async () => {
    const { fixture } = await openDrawer();
    expect(drawer()).not.toBeNull();
    // The kit ignores a press in the first moments after opening.
    const later = performance.now() + 1000;
    const now = vi.spyOn(performance, 'now').mockReturnValue(later);
    const backdrop = document.querySelector('.cdk-overlay-backdrop');
    backdrop?.dispatchEvent(new Event('pointerdown', { bubbles: true }));
    backdrop?.dispatchEvent(new MouseEvent('click', { bubbles: true }));
    now.mockRestore();
    await fixture.whenStable();
    expect(drawer()).toBeNull();
  });

  it('closes the drawer when the window gets wide', async () => {
    const width = new Subject<BreakpointState>();
    const observe = vi.fn(() => width);
    TestBed.overrideProvider(BreakpointObserver, { useValue: { observe } });
    const { fixture } = await openDrawer();
    expect(observe).toHaveBeenCalledWith('(min-width: 820px)');
    width.next({ matches: false, breakpoints: {} });
    await fixture.whenStable();
    expect(drawer()).not.toBeNull();
    width.next({ matches: true, breakpoints: {} });
    await fixture.whenStable();
    expect(drawer()).toBeNull();
  });

  it('chooses the theme in the drawer', async () => {
    const { fixture } = await openDrawer();
    const pressed = () =>
      text(drawer()?.querySelector('rnf-theme-toggle [aria-pressed="true"]'));
    expect(pressed()).toBe('System');
    button(drawer() as HTMLElement, 'Dark')?.click();
    await fixture.whenStable();
    expect(pressed()).toBe('Dark');
    expect(localStorage.getItem('spendlens.theme')).toBe('dark');
    expect(document.documentElement.style.colorScheme).toBe('dark');
  });

  it('shows the API state and its problem in the drawer', async () => {
    const { fixture } = await openDrawer();
    const status = () => drawer()?.querySelector('[data-testid="api-state"]');
    expect(status()?.getAttribute('role')).toBe('status');
    expect(text(status())).toBe('API connected');
    fixture.componentRef.setInput('apiState', {
      status: 'down',
      message: 'gone',
    });
    await fixture.whenStable();
    expect(text(status())).toContain('API unavailable');
    expect(text(status())).toContain('gone');
  });
});
