import { TestBed } from '@angular/core/testing';
import { KpiCard } from './kpi-card';

describe('KpiCard', () => {
  it('renders the label, the value with tabular figures and the hint', async () => {
    const fixture = TestBed.createComponent(KpiCard);
    fixture.componentRef.setInput('label', 'Spent');
    fixture.componentRef.setInput('value', '$12.00');
    fixture.componentRef.setInput('hint', 'This month');
    await fixture.whenStable();
    const el = fixture.nativeElement as HTMLElement;
    expect(el.textContent).toContain('Spent');
    expect(el.textContent).toContain('This month');
    const value = el.querySelector('[data-testid="kpi-value"]');
    expect(value?.textContent?.trim()).toBe('$12.00');
    expect(value?.classList).toContain('tabular-nums');
  });
});
