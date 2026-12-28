import {
  HttpTestingController,
  provideHttpClientTesting,
} from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { App } from './app';
import { appConfig } from './app.config';

/** Lets the client's async request and response settle. */
const tick = () => new Promise((resolve) => setTimeout(resolve));

describe('App', () => {
  let http: HttpTestingController;

  beforeEach(() => {
    localStorage.clear();
    TestBed.configureTestingModule({
      providers: [...appConfig.providers, provideHttpClientTesting()],
    });
    http = TestBed.inject(HttpTestingController);
  });

  afterEach(() => http.verify());

  const render = async () => {
    const fixture = TestBed.createComponent(App);
    fixture.detectChanges();
    await tick();
    // The navigation asks for the open review count as it starts.
    http
      .expectOne((request) => request.url.startsWith('/v1/review'))
      .flush({ currency: 'USD', items: [], counts: {} });
    return fixture;
  };

  const state = (element: unknown) =>
    (element as HTMLElement).querySelector(
      '[data-testid="rail"] [data-testid="api-state"]',
    )?.textContent;

  /** The message in the dialog that the "Offline" button opens. */
  const problem = async (fixture: Awaited<ReturnType<typeof render>>) => {
    const element = fixture.nativeElement as HTMLElement;
    element
      .querySelector<HTMLButtonElement>('[data-testid="api-state"] button')
      ?.click();
    await fixture.whenStable();
    return document.querySelector('[role="dialog"]')?.textContent;
  };

  it('shows that the API is connected', async () => {
    const fixture = await render();
    expect(state(fixture.nativeElement)).toContain('Checking');
    http.expectOne('/livez').flush({ status: 'ok' });
    await tick();
    await fixture.whenStable();
    expect(state(fixture.nativeElement)).toContain('Online');
  });

  it('shows the problem detail when the API fails', async () => {
    const fixture = await render();
    http.expectOne('/livez').flush(
      {
        type: 'about:blank',
        title: 'Unavailable',
        status: 503,
        detail: 'gone',
      },
      {
        status: 503,
        statusText: 'Unavailable',
        headers: { 'Content-Type': 'application/problem+json' },
      },
    );
    await tick();
    await fixture.whenStable();
    expect(state(fixture.nativeElement)).toContain('Offline');
    expect(await problem(fixture)).toContain('gone');
  });

  it('says so when the API cannot be reached', async () => {
    const fixture = await render();
    http.expectOne('/livez').error(new ProgressEvent('error'));
    await tick();
    await fixture.whenStable();
    expect(state(fixture.nativeElement)).toContain('Offline');
    expect(await problem(fixture)).toContain('cannot be reached');
  });
});
