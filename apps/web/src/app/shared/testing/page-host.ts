import { provideHttpClient, withFetch } from '@angular/common/http';
import { provideHttpClientTesting } from '@angular/common/http/testing';
import { Component, Type } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import {
  provideRouter,
  Router,
  RouterOutlet,
  withComponentInputBinding,
} from '@angular/router';
import { provideRnForgeColorMode } from '@rn-forge/ng/core';
import { provideRnfToasts } from '@rn-forge/ng-tailwind';
import { provideEchartsCore } from 'ngx-echarts';
import { provideApiClient } from '../../core/api-client';
import { TODAY } from '../filter-state';
import { CHART_COLORS } from '../ui/chart-colors';

@Component({ imports: [RouterOutlet], template: '<router-outlet />' })
class Host {}

const chart = {
  setOption: () => undefined,
  on: () => undefined,
  off: () => undefined,
  dispose: () => undefined,
  isDisposed: () => false,
  resize: () => undefined,
};

/** Configures the testing module for one routed page, dated 15 March 2026. */
export function setUpPage(path: string, page: Type<unknown>): void {
  TestBed.configureTestingModule({
    providers: [
      provideRouter(
        [
          { path, component: page },
          { path: '**', children: [] },
        ],
        withComponentInputBinding(),
      ),
      provideHttpClient(withFetch()),
      provideHttpClientTesting(),
      ...provideApiClient(),
      provideRnfToasts({ closeLabel: 'Dismiss' }),
      provideRnForgeColorMode({ storageKey: 'spendlens.theme' }),
      provideEchartsCore({ echarts: { init: () => chart } }),
      {
        provide: CHART_COLORS,
        useValue: () => ({
          series: Array.from({ length: 8 }, () => 'black'),
          text: 'black',
          line: 'black',
          surface: 'white',
          muted: 'gray',
          subtle: 'gray',
        }),
      },
      { provide: TODAY, useValue: () => new Date(2026, 2, 15) },
    ],
  });
}

/** Opens `url`; answer the requests before waiting for stability. */
export async function openPage(
  url: string,
): Promise<ComponentFixture<unknown>> {
  const fixture = TestBed.createComponent(Host);
  fixture.autoDetectChanges();
  await TestBed.inject(Router).navigateByUrl(url);
  return fixture;
}

/** The `href` of the first link whose text contains `text`. */
export function hrefOf(root: ParentNode, text: string): string | undefined {
  const link = [...root.querySelectorAll('a')].find((a) =>
    a.textContent?.replace(/\s+/g, ' ').includes(text),
  );
  return link ? decodeURIComponent(link.getAttribute('href') ?? '') : undefined;
}

/** The text of `root`, with runs of white space as one space. */
export function textOf(root: Node): string {
  return (root.textContent ?? '').replace(/\s+/g, ' ');
}
