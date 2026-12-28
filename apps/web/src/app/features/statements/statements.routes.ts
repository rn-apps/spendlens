import { Routes } from '@angular/router';

export const routes: Routes = [
  {
    path: '',
    title: 'Statements · SpendLens',
    data: {
      heading: 'Statements',
      message:
        'Your imported statements and whether they reconcile will appear here.',
    },
    loadComponent: () =>
      import('../../shared/ui/placeholder-page').then((m) => m.PlaceholderPage),
  },
];
