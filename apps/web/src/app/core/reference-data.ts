import { computed, Injectable, resource } from '@angular/core';
import { listAccounts, listPeople } from '../api/client';
import { FilterOption } from '../shared/ui/filter-bar';

/** The accounts and people to filter by, loaded once for every screen. */
@Injectable({ providedIn: 'root' })
export class ReferenceData {
  private readonly data = resource({
    loader: async () => {
      const [accounts, people] = await Promise.all([
        listAccounts({ throwOnError: true }),
        listPeople({ throwOnError: true }),
      ]);
      return { accounts: accounts.data.items, people: people.data.items };
    },
  });

  private readonly loaded = computed(() =>
    this.data.hasValue() ? this.data.value() : { accounts: [], people: [] },
  );

  readonly accounts = computed<FilterOption[]>(() =>
    this.loaded().accounts.map((account) => ({
      id: account.id,
      label: account.name,
      group: account.institution,
    })),
  );

  readonly people = computed<FilterOption[]>(() =>
    this.loaded().people.map((person) => ({
      id: person.id,
      label: person.name,
    })),
  );

  /** The ids of the credit card accounts. */
  readonly creditCardIds = computed(
    () =>
      new Set(
        this.loaded()
          .accounts.filter((account) => account.accountType === 'credit_card')
          .map((account) => account.id),
      ),
  );
}
