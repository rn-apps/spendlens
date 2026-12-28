import { Routes } from '@angular/router';

export const routes: Routes = [
  {
    path: '',
    title: 'Transactions · SpendLens',
    loadComponent: () =>
      import('./transactions-page').then((m) => m.TransactionsPage),
  },
];
