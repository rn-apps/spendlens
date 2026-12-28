import { Routes } from '@angular/router';

export const routes: Routes = [
  {
    path: '',
    title: 'Spending · SpendLens',
    data: {
      heading: 'Spending',
      message:
        'Where your money goes, by category and month, will appear here.',
    },
    loadComponent: () =>
      import('../../shared/ui/placeholder-page').then((m) => m.PlaceholderPage),
  },
];
