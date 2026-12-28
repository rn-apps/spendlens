import { Routes } from '@angular/router';

export const routes: Routes = [
  {
    path: '',
    title: 'Savings · SpendLens',
    loadComponent: () => import('./savings-page').then((m) => m.SavingsPage),
  },
];
