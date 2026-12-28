import { TestBed } from '@angular/core/testing';
import { textOf } from '../testing/page-host';
import { CategoryPicker } from './category-picker';

const options = [
  { id: 4, label: 'Food', group: 'Food' },
  { id: 5, label: 'Dining', group: 'Food' },
  { id: 6, label: 'Fuel', group: 'Travel' },
];

describe('CategoryPicker', () => {
  const render = async () => {
    const fixture = TestBed.createComponent(CategoryPicker);
    fixture.componentRef.setInput('options', options);
    await fixture.whenStable();
    return { fixture, el: fixture.nativeElement as HTMLElement };
  };
  const radios = (el: HTMLElement) => [
    ...el.querySelectorAll<HTMLInputElement>('input[type="radio"]'),
  ];

  it('groups the categories and searches them', async () => {
    const { fixture, el } = await render();
    expect(radios(el)).toHaveLength(3);
    expect(textOf(el)).toContain('Category: none');
    expect(textOf(el)).toContain('Travel');
    const search = el.querySelector('input[type="search"]') as HTMLInputElement;
    search.value = 'din';
    search.dispatchEvent(new Event('input'));
    await fixture.whenStable();
    expect(radios(el)).toHaveLength(1);
    search.value = 'zzz';
    search.dispatchEvent(new Event('input'));
    await fixture.whenStable();
    expect(textOf(el)).toContain('No category matches.');
  });

  it('holds the chosen category', async () => {
    const { fixture, el } = await render();
    radios(el)[1].click();
    await fixture.whenStable();
    expect(fixture.componentInstance.selected()).toBe(5);
    expect(textOf(el)).toContain('Category: Dining');
  });
});
