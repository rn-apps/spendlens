import { Routes } from '@angular/router';

export const routes: Routes = [
  {
    path: '',
    title: 'Overview · SpendLens',
    data: {
      heading: 'Overview',
      message:
        'Your balances, spending and money in at a glance will appear here.',
    },
    loadComponent: () =>
      import('../../shared/ui/placeholder-page').then((m) => m.PlaceholderPage),
  },
];
