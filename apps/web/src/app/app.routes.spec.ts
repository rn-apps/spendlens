import { Location } from '@angular/common';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import {
  provideRouter,
  Router,
  withComponentInputBinding,
} from '@angular/router';
import { RouterTestingHarness } from '@angular/router/testing';
import { provideRnForgeColorMode } from '@rn-forge/ng/core';
import { provideRnfToasts } from '@rn-forge/ng-tailwind';
import { appRoutes } from './app.routes';

/** Pages that show data, and so have no fixed empty state. */
const BUILT = [
  'overview',
  'transactions',
  'spending',
  'recurring',
  'savings',
  'statements',
  'import',
  'review',
  'rules',
];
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
      providers: [
        provideRouter(appRoutes, withComponentInputBinding()),
        provideHttpClient(),
        provideHttpClientTesting(),
        provideRnfToasts({ closeLabel: 'Dismiss' }),
        provideRnForgeColorMode({ storageKey: 'spendlens.theme' }),
      ],
    });
  });

  it.each(PAGES)('lazy loads /%s with one heading', async (page) => {
    const harness = await RouterTestingHarness.create();
    // A built page waits on the API, so it never becomes stable here.
    await TestBed.inject(Router).navigateByUrl(`/${page}`);
    harness.detectChanges();
    const el = harness.routeNativeElement as HTMLElement;
    const headings = el.querySelectorAll('h1');
    expect(headings).toHaveLength(1);
    expect(headings[0].textContent?.trim().toLowerCase()).toBe(page);
    expect(el.querySelector('rnf-empty-state') === null).toBe(
      BUILT.includes(page),
    );
    expect(
      appRoutes.find((route) => route.path === page)?.loadChildren,
    ).toBeDefined();
  });

  it.each(['/', '/no-such-page'])('sends %s to the overview', async (url) => {
    await RouterTestingHarness.create(url);
    expect(TestBed.inject(Location).path()).toBe('/overview');
  });
});
