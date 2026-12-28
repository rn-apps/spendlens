import { Routes } from '@angular/router';

export const routes: Routes = [
  {
    path: '',
    title: 'Transactions · SpendLens',
    data: {
      heading: 'Transactions',
      message:
        'Every transaction from your imported statements will appear here.',
    },
    loadComponent: () =>
      import('../../shared/ui/placeholder-page').then((m) => m.PlaceholderPage),
  },
];
