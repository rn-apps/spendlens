import { Routes } from '@angular/router';

export const routes: Routes = [
  {
    path: '',
    title: 'Overview · SpendLens',
    loadComponent: () => import('./overview-page').then((m) => m.OverviewPage),
  },
];
