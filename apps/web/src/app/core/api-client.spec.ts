import {
  HttpErrorResponse,
  provideHttpClient,
  withFetch,
} from '@angular/common/http';
import {
  HttpTestingController,
  provideHttpClientTesting,
} from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { problemMessage, problemOf } from '@rn-forge/ng/core';
import { livezList } from '../api/client';
import { provideApiClient } from './api-client';

/** Lets the client's async request reach HttpClient. */
const tick = () => new Promise((resolve) => setTimeout(resolve));

describe('provideApiClient', () => {
  let http: HttpTestingController;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(withFetch()),
        provideHttpClientTesting(),
        ...provideApiClient(),
      ],
    });
    http = TestBed.inject(HttpTestingController);
  });

  afterEach(() => http.verify());

  it('returns the flushed body as data', async () => {
    const result = livezList({ throwOnError: true });
    await tick();
    http.expectOne('/livez').flush({ status: 'ok' });
    expect((await result).data).toEqual({ status: 'ok' });
  });

  it('throws an HttpErrorResponse that the problem helpers read', async () => {
    const thrown = livezList({ throwOnError: true }).then(
      () => undefined,
      (error: unknown) => error,
    );
    await tick();
    http.expectOne('/livez').flush(
      { type: 'about:blank', title: 'Conflict', status: 409, detail: 'busy' },
      {
        status: 409,
        statusText: 'Conflict',
        headers: { 'Content-Type': 'application/problem+json' },
      },
    );
    const error = await thrown;
    expect(error).toBeInstanceOf(HttpErrorResponse);
    expect(problemOf(error)?.detail).toBe('busy');
    expect(problemMessage(error)).toBe('busy');
  });
});
