import { Routes } from '@angular/router';

export const routes: Routes = [
  {
    path: '',
    title: 'Spending · SpendLens',
    loadComponent: () => import('./spending-page').then((m) => m.SpendingPage),
  },
];
