import { Component, computed, inject, resource, signal } from '@angular/core';
import { problemMessage } from '@rn-forge/ng/core';
import { RnfButton, RnfConfirm, RnfStatusBadge } from '@rn-forge/ng-tailwind';
import {
  Conditions,
  createRule,
  deleteRule,
  listAccounts,
  listMerchants,
  listRules,
  Merchant,
  Rule,
  updateRule,
} from '../../api/client';
import { ReferenceData } from '../../core/reference-data';
import { decimalOfMinor, formatMinor, parseMinor } from '../../shared/money';
import { CategoryPicker } from '../../shared/ui/category-picker';
import { LoadState } from '../../shared/ui/load-state';
import { PageHeader } from '../../shared/ui/page-header';
import { TagsSection } from './tags-section';

/** The most merchants the API returns at once. */
const MOST = 200;

/** The rule being added (`id` is `null`) or edited, as typed. */
interface Form {
  id: number | null;
  name: string;
  categoryId: number | null;
  merchant: Pick<Merchant, 'id' | 'name'> | null;
  descriptionContains: string;
  amountMin: string;
  amountMax: string;
  accountId: number | null;
}

const BLANK: Form = {
  id: null,
  name: '',
  categoryId: null,
  merchant: null,
  descriptionContains: '',
  amountMin: '',
  amountMax: '',
  accountId: null,
};

/** The classification rules, in the order they apply. */
@Component({
  selector: 'app-rules-page',
  imports: [
    CategoryPicker,
    LoadState,
    PageHeader,
    RnfButton,
    RnfStatusBadge,
    TagsSection,
  ],
  templateUrl: './rules-page.html',
})
export class RulesPage {
  private readonly confirm = inject(RnfConfirm);
  protected readonly reference = inject(ReferenceData);

  protected readonly data = resource({
    loader: async () => {
      const [rules, accounts, merchants] = await Promise.all([
        listRules({ throwOnError: true }),
        listAccounts({ throwOnError: true }),
        listMerchants({ query: { limit: MOST }, throwOnError: true }),
      ]);
      return {
        rules: rules.data.items,
        accounts: accounts.data.items,
        merchants: merchants.data.items,
      };
    },
  });

  private readonly loaded = computed(() =>
    this.data.hasValue() ? this.data.value() : undefined,
  );
  protected readonly problem = computed(() => {
    const error = this.data.error();
    return error ? problemMessage(error) : null;
  });
  protected readonly empty = computed(() => this.loaded()?.rules.length === 0);
  protected readonly accounts = computed(() => this.loaded()?.accounts ?? []);
  /** Amounts in rules are in the currency of the household's accounts. */
  private readonly currency = computed(
    () => this.accounts()[0]?.currency ?? 'USD',
  );

  protected readonly form = signal<Form | null>(null);
  protected readonly search = signal('');
  private readonly found = resource({
    params: () => this.search().trim() || undefined,
    loader: async ({ params }) =>
      (
        await listMerchants({
          query: { q: params, limit: MOST },
          throwOnError: true,
        })
      ).data.items,
  });
  /** The merchants to choose from, the chosen one always among them. */
  protected readonly merchants = computed(() => {
    const list =
      this.search().trim() && this.found.hasValue()
        ? this.found.value()
        : (this.loaded()?.merchants ?? []);
    const chosen = this.form()?.merchant;
    return chosen && !list.some((each) => each.id === chosen.id)
      ? [chosen, ...list]
      : list;
  });

  protected readonly rows = computed(() =>
    (this.loaded()?.rules ?? []).map((rule) => ({
      rule,
      name: rule.name ?? `Rule ${rule.id}`,
      conditions: this.describe(rule),
      category:
        this.reference
          .categories()
          .find((option) => option.id === rule.categoryId)?.label ??
        `#${rule.categoryId}`,
    })),
  );

  protected readonly amountProblem = computed(() => {
    const form = this.form();
    const bad = (text: string) =>
      !!text.trim() && parseMinor(text, this.currency()) === null;
    return form && (bad(form.amountMin) || bad(form.amountMax))
      ? 'Enter an amount such as 12.50.'
      : null;
  });

  private readonly conditions = computed<Conditions>(() => {
    const form = this.form();
    if (!form) return {};
    const conditions: Conditions = {};
    if (form.merchant) conditions.merchantId = form.merchant.id;
    const text = form.descriptionContains.trim();
    if (text) conditions.descriptionContains = text;
    const min = parseMinor(form.amountMin, this.currency());
    if (min !== null) conditions.amountMinMinor = min;
    const max = parseMinor(form.amountMax, this.currency());
    if (max !== null) conditions.amountMaxMinor = max;
    if (form.accountId !== null) conditions.accountId = form.accountId;
    return conditions;
  });

  protected readonly complete = computed(
    () =>
      this.form()?.categoryId != null &&
      !this.amountProblem() &&
      Object.keys(this.conditions()).length > 0,
  );

  protected readonly saving = signal(false);
  /** What the last change did to history. */
  protected readonly outcome = signal<string | null>(null);
  protected readonly saveProblem = signal<string | null>(null);

  protected add(): void {
    this.open(BLANK);
  }

  protected edit(rule: Rule): void {
    const { conditions } = rule;
    const amount = (minor: number | null | undefined) =>
      minor == null ? '' : decimalOfMinor(minor, this.currency());
    const merchantId = conditions.merchantId;
    this.open({
      id: rule.id,
      name: rule.name ?? '',
      categoryId: rule.categoryId,
      merchant:
        merchantId == null
          ? null
          : { id: merchantId, name: rule.merchantName ?? `#${merchantId}` },
      descriptionContains: conditions.descriptionContains ?? '',
      amountMin: amount(conditions.amountMinMinor),
      amountMax: amount(conditions.amountMaxMinor),
      accountId: conditions.accountId ?? null,
    });
  }

  protected close(): void {
    this.form.set(null);
  }

  protected change(changes: Partial<Form>): void {
    this.form.update((form) => form && { ...form, ...changes });
  }

  protected valueOf(event: Event): string {
    return (event.target as HTMLInputElement).value;
  }

  protected chooseMerchant(event: Event): void {
    const id = Number(this.valueOf(event));
    this.change({
      merchant: this.merchants().find((each) => each.id === id) ?? null,
    });
  }

  protected chooseAccount(event: Event): void {
    this.change({ accountId: Number(this.valueOf(event)) || null });
  }

  protected async save(event: Event): Promise<void> {
    event.preventDefault();
    const form = this.form();
    if (!form || form.categoryId === null || !this.complete()) return;
    const body = {
      name: form.name.trim() || null,
      categoryId: form.categoryId,
      conditions: this.conditions(),
    };
    await this.apply('Saved', async () => {
      const { data } =
        form.id === null
          ? await createRule({ body, throwOnError: true })
          : await updateRule({
              path: { rule_id: form.id },
              body,
              throwOnError: true,
            });
      this.form.set(null);
      return data.changed;
    });
  }

  protected async toggle(rule: Rule): Promise<void> {
    await this.apply('Saved', async () => {
      const { data } = await updateRule({
        path: { rule_id: rule.id },
        body: { active: !rule.active },
        throwOnError: true,
      });
      return data.changed;
    });
  }

  protected async remove(rule: Rule, name: string): Promise<void> {
    const sure = await this.confirm.ask({
      title: 'Delete this rule?',
      message: `${name} is deleted and history is categorised again.`,
      confirmLabel: 'Delete',
      cancelLabel: 'Cancel',
      tone: 'danger',
    });
    if (!sure) return;
    await this.apply('Deleted', async () => {
      const { data } = await deleteRule({
        path: { rule_id: rule.id },
        throwOnError: true,
      });
      if (this.form()?.id === rule.id) this.form.set(null);
      return data.changed;
    });
  }

  private open(form: Form): void {
    this.outcome.set(null);
    this.saveProblem.set(null);
    this.search.set('');
    this.form.set(form);
  }

  /** Sends one change, says how many rows it moved and reloads the list. */
  private async apply(
    done: string,
    send: () => Promise<number>,
  ): Promise<void> {
    this.saving.set(true);
    this.outcome.set(null);
    this.saveProblem.set(null);
    try {
      const changed = await send();
      this.outcome.set(
        `${done}. ${changed} ${changed === 1 ? 'row' : 'rows'} changed.`,
      );
      this.data.reload();
    } catch (error) {
      this.saveProblem.set(problemMessage(error));
    } finally {
      this.saving.set(false);
    }
  }

  private describe({ conditions, merchantName }: Rule): string {
    const money = (minor: number) => formatMinor(minor, this.currency());
    const parts: string[] = [];
    const {
      merchantId,
      descriptionContains,
      amountMinMinor,
      amountMaxMinor,
      accountId,
    } = conditions;
    if (merchantId != null) {
      parts.push(`merchant is ${merchantName ?? `#${merchantId}`}`);
    }
    if (descriptionContains) {
      parts.push(`description contains “${descriptionContains}”`);
    }
    if (amountMinMinor != null) {
      parts.push(`amount at least ${money(amountMinMinor)}`);
    }
    if (amountMaxMinor != null) {
      parts.push(`amount at most ${money(amountMaxMinor)}`);
    }
    if (accountId != null) {
      const account = this.accounts().find((each) => each.id === accountId);
      parts.push(`account is ${account?.name ?? `#${accountId}`}`);
    }
    const text = parts.join(', ');
    return text.charAt(0).toUpperCase() + text.slice(1);
  }
}
