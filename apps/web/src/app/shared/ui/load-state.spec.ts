import { Component, signal } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { LoadState } from './load-state';

@Component({
  imports: [LoadState],
  template: `<app-load-state
    [loading]="loading()"
    [problem]="problem()"
    [empty]="empty()"
    emptyHeading="Nothing yet"
    emptyText="Add something"
    (retry)="retries = retries + 1">
    <p data-testid="content">rows</p>
  </app-load-state>`,
})
class Host {
  readonly loading = signal(false);
  readonly problem = signal<string | null>(null);
  readonly empty = signal(false);
  retries = 0;
}

describe('LoadState', () => {
  let fixture: ComponentFixture<Host>;
  let el: HTMLElement;

  beforeEach(async () => {
    fixture = TestBed.createComponent(Host);
    el = fixture.nativeElement as HTMLElement;
    await fixture.whenStable();
  });

  const content = () => el.querySelector('[data-testid="content"]');

  it('shows the content when there is nothing else to say', () => {
    expect(content()).not.toBeNull();
  });

  it('shows a skeleton while loading', async () => {
    fixture.componentInstance.loading.set(true);
    await fixture.whenStable();
    expect(el.querySelector('rnf-page-skeleton')).not.toBeNull();
    expect(content()).toBeNull();
  });

  it('shows the problem and asks to retry', async () => {
    fixture.componentInstance.problem.set('gone');
    await fixture.whenStable();
    expect(el.querySelector('[role="alert"]')?.textContent).toContain('gone');
    expect(content()).toBeNull();
    el.querySelector('button')?.click();
    expect(fixture.componentInstance.retries).toBe(1);
  });

  it('shows the empty state', async () => {
    fixture.componentInstance.empty.set(true);
    await fixture.whenStable();
    const empty = el.querySelector('rnf-empty-state');
    expect(empty?.textContent).toContain('Nothing yet');
    expect(empty?.textContent).toContain('Add something');
    expect(content()).toBeNull();
  });
});
