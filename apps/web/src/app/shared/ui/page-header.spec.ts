import { Component } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { PageHeader } from './page-header';

@Component({
  imports: [PageHeader],
  template: `<app-page-header heading="Ledger" description="All rows">
    <button type="button">Add</button>
  </app-page-header>`,
})
class Host {}

describe('PageHeader', () => {
  it('renders one h1, the description and the projected actions', async () => {
    const fixture = TestBed.createComponent(Host);
    await fixture.whenStable();
    const el = fixture.nativeElement as HTMLElement;
    expect(el.querySelectorAll('h1')).toHaveLength(1);
    expect(el.querySelector('h1')?.textContent).toContain('Ledger');
    expect(el.textContent).toContain('All rows');
    expect(el.querySelector('button')?.textContent).toContain('Add');
  });
});
