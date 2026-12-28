/** The app's pages, in the order the navigation lists them, group by group. */
export const PAGES = [
  {
    label: 'Overview',
    path: '/overview',
    group: 'understand',
    icon: 'overview',
  },
  {
    label: 'Spending',
    path: '/spending',
    group: 'understand',
    icon: 'spending',
  },
  {
    label: 'Recurring',
    path: '/recurring',
    group: 'understand',
    icon: 'recurring',
  },
  {
    label: 'Savings',
    path: '/savings',
    group: 'understand',
    icon: 'savings',
  },
  {
    label: 'Transactions',
    path: '/transactions',
    group: 'records',
    icon: 'transactions',
  },
  {
    label: 'Statements',
    path: '/statements',
    group: 'records',
    icon: 'statements',
  },
  {
    label: 'Review',
    path: '/review',
    group: 'upkeep',
    icon: 'review',
  },
  {
    label: 'Import',
    path: '/import',
    group: 'upkeep',
    icon: 'import',
  },
  {
    label: 'Rules',
    path: '/rules',
    group: 'upkeep',
    icon: 'rules',
  },
] as const;
