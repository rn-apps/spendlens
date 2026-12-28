import { Route } from '@angular/router';

export const appRoutes: Route[] = [
  { path: '', pathMatch: 'full', redirectTo: 'overview' },
  {
    path: 'overview',
    loadChildren: () =>
      import('./features/overview/overview.routes').then((m) => m.routes),
  },
  {
    path: 'transactions',
    loadChildren: () =>
      import('./features/transactions/transactions.routes').then(
        (m) => m.routes,
      ),
  },
  {
    path: 'spending',
    loadChildren: () =>
      import('./features/spending/spending.routes').then((m) => m.routes),
  },
  {
    path: 'recurring',
    loadChildren: () =>
      import('./features/recurring/recurring.routes').then((m) => m.routes),
  },
  {
    path: 'savings',
    loadChildren: () =>
      import('./features/savings/savings.routes').then((m) => m.routes),
  },
  {
    path: 'statements',
    loadChildren: () =>
      import('./features/statements/statements.routes').then((m) => m.routes),
  },
  {
    path: 'review',
    loadChildren: () =>
      import('./features/review/review.routes').then((m) => m.routes),
  },
  {
    path: 'import',
    loadChildren: () =>
      import('./features/import/import.routes').then((m) => m.routes),
  },
  {
    path: 'rules',
    loadChildren: () =>
      import('./features/rules/rules.routes').then((m) => m.routes),
  },
  { path: '**', redirectTo: 'overview' },
];
