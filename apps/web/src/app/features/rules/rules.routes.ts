import { Routes } from '@angular/router';

export const routes: Routes = [
  {
    path: '',
    title: 'Rules · SpendLens',
    loadComponent: () => import('./rules-page').then((m) => m.RulesPage),
  },
];
