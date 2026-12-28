import { Routes } from '@angular/router';

export const routes: Routes = [
  {
    path: '',
    title: 'Recurring · SpendLens',
    loadComponent: () =>
      import('./recurring-page').then((m) => m.RecurringPage),
  },
];
