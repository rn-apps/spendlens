import { TestBed } from '@angular/core/testing';
import { Icon } from './icon';

describe('Icon', () => {
  it('draws the named icon, hidden from assistive technology', async () => {
    const fixture = TestBed.createComponent(Icon);
    fixture.componentRef.setInput('name', 'transactions');
    await fixture.whenStable();
    const el = fixture.nativeElement as HTMLElement;
    expect(el.getAttribute('aria-hidden')).toBe('true');
    const svg = el.querySelector('svg');
    expect(svg?.getAttribute('viewBox')).toBe('0 0 16 16');
    expect(svg?.getAttribute('stroke')).toBe('currentColor');
    expect(
      [...el.querySelectorAll('path')].map((path) => path.getAttribute('d')),
    ).toEqual(['M2 4h12M2 8h12M2 12h12']);
  });
});
