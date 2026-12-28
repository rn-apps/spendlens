import { Routes } from '@angular/router';

export const routes: Routes = [
  {
    path: '',
    title: 'Import · SpendLens',
    loadComponent: () => import('./import-page').then((m) => m.ImportPage),
  },
];
