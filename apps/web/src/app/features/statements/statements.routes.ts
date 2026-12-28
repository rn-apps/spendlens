import { Routes } from '@angular/router';

export const routes: Routes = [
  {
    path: '',
    title: 'Statements · SpendLens',
    loadComponent: () =>
      import('./statements-page').then((m) => m.StatementsPage),
  },
];
