import { HttpTestingController } from '@angular/common/http/testing';

/** The body to answer a request with, or a status that makes it fail. */
export type Answer = (path: string, query: URLSearchParams) => unknown;

export class Failure {
  constructor(readonly detail: string) {}
}

const tick = () => new Promise((resolve) => setTimeout(resolve));

/** Answers every request, including those that follow from the answers. */
export async function answerAll(
  http: HttpTestingController,
  answer: Answer,
): Promise<string[]> {
  const seen: string[] = [];
  let quiet = 0;
  while (quiet < 3) {
    await tick();
    const open = http.match(() => true).filter((request) => !request.cancelled);
    quiet = open.length ? 0 : quiet + 1;
    for (const request of open) {
      const url = new URL(request.request.urlWithParams, 'http://test');
      seen.push(url.pathname + url.search);
      const body = answer(url.pathname, url.searchParams);
      if (body instanceof Failure) {
        request.flush(
          { title: 'Unavailable', status: 503, detail: body.detail },
          {
            status: 503,
            statusText: 'Unavailable',
            headers: { 'Content-Type': 'application/problem+json' },
          },
        );
      } else {
        request.flush(body as object);
      }
    }
  }
  return seen;
}
