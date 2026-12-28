import { Routes } from '@angular/router';

export const routes: Routes = [
  {
    path: '',
    title: 'Rules · SpendLens',
    data: {
      heading: 'Rules',
      message: 'The rules that categorise your transactions will appear here.',
    },
    loadComponent: () =>
      import('../../shared/ui/placeholder-page').then((m) => m.PlaceholderPage),
  },
];
