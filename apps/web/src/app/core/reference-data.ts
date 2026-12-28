import { computed, Injectable, resource } from '@angular/core';
import { problemMessage } from '@rn-forge/ng/core';
import { listAccounts, listCategories, listPeople } from '../api/client';
import { FilterOption } from '../shared/ui/filter-bar';

/**
 * The accounts, people and categories to filter by, loaded once for every
 * screen.
 */
@Injectable({ providedIn: 'root' })
export class ReferenceData {
  private readonly data = resource({
    loader: async () => {
      const [accounts, people, categories] = await Promise.all([
        listAccounts({ throwOnError: true }),
        listPeople({ throwOnError: true }),
        listCategories({ throwOnError: true }),
      ]);
      return {
        accounts: accounts.data.items,
        people: people.data.items,
        categories: categories.data.items,
      };
    },
  });

  private readonly loaded = computed(() =>
    this.data.hasValue()
      ? this.data.value()
      : { accounts: [], people: [], categories: [] },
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

  /** Each top category followed by its subcategories, grouped under it. */
  readonly categories = computed<FilterOption[]>(() =>
    this.loaded().categories.flatMap((top) =>
      [top, ...top.children].map((category) => ({
        id: category.id,
        label: category.name,
        group: top.name,
      })),
    ),
  );

  readonly loading = computed(() => this.data.isLoading());

  readonly problem = computed(() => {
    const error = this.data.error();
    return error ? problemMessage(error) : null;
  });

  reload(): void {
    this.data.reload();
  }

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
