import { computed, Injectable, resource } from '@angular/core';
import { problemMessage } from '@rn-forge/ng/core';
import {
  listAccounts,
  listCategories,
  listPeople,
  listTags,
} from '../api/client';
import { FilterOption } from '../shared/ui/filter-bar';

/**
 * The accounts, people, categories and tags to filter by, loaded once for every
 * screen. `loading` and `problem` leave the tags out, which not every screen
 * needs.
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

  /** Apart from the rest, so that it can be reloaded and can fail alone. */
  private readonly tagData = resource({
    loader: async () => (await listTags({ throwOnError: true })).data.items,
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

  readonly tags = computed<FilterOption[]>(() =>
    (this.tagData.hasValue() ? this.tagData.value() : []).map((tag) => ({
      id: tag.id,
      label: tag.name,
    })),
  );

  readonly loading = computed(() => this.data.isLoading());

  readonly problem = computed(() => {
    const error = this.data.error();
    return error ? problemMessage(error) : null;
  });

  reload(): void {
    this.data.reload();
    this.reloadTags();
  }

  reloadTags(): void {
    this.tagData.reload();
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
