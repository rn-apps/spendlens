import { Routes } from '@angular/router';

export const routes: Routes = [
  {
    path: '',
    title: 'Recurring · SpendLens',
    data: {
      heading: 'Recurring',
      message:
        'Subscriptions, bills and other repeating payments will appear here.',
    },
    loadComponent: () =>
      import('../../shared/ui/placeholder-page').then((m) => m.PlaceholderPage),
  },
];
