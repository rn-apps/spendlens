import { Routes } from '@angular/router';

export const routes: Routes = [
  {
    path: '',
    title: 'Review · SpendLens',
    loadComponent: () => import('./review-page').then((m) => m.ReviewPage),
  },
];
