import { Routes } from '@angular/router';

export const routes: Routes = [
  {
    path: '',
    title: 'Savings · SpendLens',
    data: {
      heading: 'Savings',
      message: 'What you save each month, and where it goes, will appear here.',
    },
    loadComponent: () =>
      import('../../shared/ui/placeholder-page').then((m) => m.PlaceholderPage),
  },
];
