import { Routes } from '@angular/router';

export const routes: Routes = [
  {
    path: '',
    title: 'Import · SpendLens',
    data: {
      heading: 'Import',
      message: 'Uploading statement files will happen here.',
    },
    loadComponent: () =>
      import('../../shared/ui/placeholder-page').then((m) => m.PlaceholderPage),
  },
];
