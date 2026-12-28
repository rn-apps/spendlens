import { Location } from '@angular/common';
import { TestBed } from '@angular/core/testing';
import { provideRouter, withComponentInputBinding } from '@angular/router';
import { RouterTestingHarness } from '@angular/router/testing';
import { appRoutes } from './app.routes';

const PAGES = [
  'overview',
  'transactions',
  'spending',
  'recurring',
  'savings',
  'statements',
  'review',
  'import',
  'rules',
];

describe('appRoutes', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [provideRouter(appRoutes, withComponentInputBinding())],
    });
  });

  it.each(PAGES)('lazy loads /%s with one heading', async (page) => {
    const harness = await RouterTestingHarness.create(`/${page}`);
    await harness.fixture.whenStable();
    const el = harness.routeNativeElement as HTMLElement;
    const headings = el.querySelectorAll('h1');
    expect(headings).toHaveLength(1);
    expect(headings[0].textContent?.trim().toLowerCase()).toBe(page);
    expect(el.querySelector('rnf-empty-state')).not.toBeNull();
    expect(
      appRoutes.find((route) => route.path === page)?.loadChildren,
    ).toBeDefined();
  });

  it.each(['/', '/no-such-page'])('sends %s to the overview', async (url) => {
    await RouterTestingHarness.create(url);
    expect(TestBed.inject(Location).path()).toBe('/overview');
  });
});
