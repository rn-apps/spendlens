import { TestBed } from '@angular/core/testing';
import { textOf } from '../testing/page-host';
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

  it('marks a rise in the second accent, not as danger', async () => {
    const fixture = TestBed.createComponent(KpiCard);
    fixture.componentRef.setInput('label', 'Spent');
    fixture.componentRef.setInput('value', '$12.00');
    fixture.componentRef.setInput('change', {
      arrow: '↑',
      text: '5%',
      spoken: 'more than the previous period',
      rose: true,
    });
    await fixture.whenStable();
    const el = fixture.nativeElement as HTMLElement;
    const line = () => el.querySelector('p:last-of-type') as HTMLElement;
    expect(textOf(line())).toContain('↑ 5% more than the previous period');
    expect(line().querySelector('[aria-hidden="true"]')?.textContent).toContain(
      '↑',
    );
    expect(line().querySelector('.sr-only')?.textContent).toContain(
      'more than the previous period',
    );
    expect(line().classList).toContain('text-(--app-accent-2-text)');
    expect(line().classList).not.toContain('text-danger');
    expect(line().classList).not.toContain('text-subtle');

    fixture.componentRef.setInput('change', {
      text: 'no change',
      rose: false,
    });
    await fixture.whenStable();
    expect(line().classList).toContain('text-subtle');
    expect(line().classList).not.toContain('text-(--app-accent-2-text)');
  });

  it('is compact only when asked to be', async () => {
    const fixture = TestBed.createComponent(KpiCard);
    fixture.componentRef.setInput('label', 'Spent');
    fixture.componentRef.setInput('value', '$12.00');
    await fixture.whenStable();
    const el = fixture.nativeElement as HTMLElement;
    const value = () =>
      el.querySelector('[data-testid="kpi-value"]') as HTMLElement;
    expect(el.classList).toContain('p-4');
    expect(value().classList).toContain('text-2xl');

    fixture.componentRef.setInput('compact', true);
    await fixture.whenStable();
    expect(el.classList).not.toContain('p-4');
    expect(el.classList).toContain('@container');
    expect(value().classList).not.toContain('text-2xl');
    expect(value().classList).toContain('whitespace-nowrap');
  });
});
