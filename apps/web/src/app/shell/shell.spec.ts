import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { provideRnForgeColorMode } from '@rn-forge/ng/core';
import { Shell } from './shell';

const PAGES = [
  ['Overview', '/overview'],
  ['Transactions', '/transactions'],
  ['Spending', '/spending'],
  ['Recurring', '/recurring'],
  ['Savings', '/savings'],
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

describe('Shell', () => {
  beforeEach(() => {
    localStorage.clear();
    TestBed.configureTestingModule({
      providers: [
        provideRouter([]),
        provideRnForgeColorMode({ storageKey: 'spendlens.theme' }),
      ],
    });
  });

  const render = async () => {
    const fixture = TestBed.createComponent(Shell);
    fixture.componentRef.setInput('apiState', { status: 'up' });
    await fixture.whenStable();
    return { fixture, el: fixture.nativeElement as HTMLElement };
  };

  it('links the nine pages from the side navigation', async () => {
    const { el } = await render();
    expect(links(el, 'nav a')).toEqual(PAGES);
  });

  it('links the nine pages from the menu', async () => {
    const { fixture, el } = await render();
    el.querySelector<HTMLButtonElement>('[data-testid="menu-button"]')?.click();
    await fixture.whenStable();
    expect(links(document, 'rnf-menu a')).toEqual(PAGES);
  });

  it('starts on System and persists the chosen theme', async () => {
    const { fixture, el } = await render();
    const pressed = () =>
      el.querySelector('rnf-theme-toggle [aria-pressed="true"]')?.textContent;
    expect(pressed()).toContain('System');
    [...el.querySelectorAll<HTMLButtonElement>('rnf-theme-toggle button')]
      .find((button) => button.textContent?.includes('Dark'))
      ?.click();
    await fixture.whenStable();
    expect(pressed()).toContain('Dark');
    expect(localStorage.getItem('spendlens.theme')).toBe('dark');
    expect(document.documentElement.style.colorScheme).toBe('dark');
  });

  it('moves focus to the content from the skip link', async () => {
    const { el } = await render();
    document.body.appendChild(el);
    el.querySelector<HTMLAnchorElement>('a[href="#main-content"]')?.click();
    expect(document.activeElement?.id).toBe('main-content');
    el.remove();
  });

  it('shows the API state and the problem when it is down', async () => {
    const { fixture, el } = await render();
    const status = () => el.querySelector('[data-testid="api-state"]');
    expect(status()?.textContent).toContain('API connected');
    fixture.componentRef.setInput('apiState', {
      status: 'down',
      message: 'gone',
    });
    await fixture.whenStable();
    expect(status()?.textContent).toContain('API unavailable');
    expect(status()?.textContent).toContain('gone');
  });
});
