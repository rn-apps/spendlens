/** What the app knows about the API: not asked yet, live, or failing. */
export type ApiState =
  | { readonly status: 'checking' | 'up' }
  | { readonly status: 'down'; readonly message: string };
