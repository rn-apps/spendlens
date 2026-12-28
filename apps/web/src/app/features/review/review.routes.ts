import { Routes } from '@angular/router';

export const routes: Routes = [
  {
    path: '',
    title: 'Review · SpendLens',
    data: {
      heading: 'Review',
      message: 'Transactions that need your decision will appear here.',
    },
    loadComponent: () =>
      import('../../shared/ui/placeholder-page').then((m) => m.PlaceholderPage),
  },
];
