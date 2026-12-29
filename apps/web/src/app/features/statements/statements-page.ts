import { Component, computed, inject, resource, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { problemMessage } from '@rn-forge/ng/core';
import { RnfButton, RnfStatusBadge } from '@rn-forge/ng-tailwind';
import {
  AccountCoverage,
  getStatementCoverage,
  listStatements,
  Statement,
} from '../../api/client';
import { formatDate, formatMonth } from '../../shared/date';
import { transactionsQuery } from '../../shared/drill-down';
import { FilterState } from '../../shared/filter-state';
import { formatMinor } from '../../shared/money';
import { LoadState } from '../../shared/ui/load-state';
import { PageHeader } from '../../shared/ui/page-header';

type State = Statement['state'];

/** Worst first: the order that decides a month with two statements. */
const STATES: Record<
  State,
  { label: string; short: string; tone: 'danger' | 'warning' | 'success' }
> = {
  exception: { label: 'Does not match', short: '▲ Check', tone: 'danger' },
  awaiting_rows: {
    label: 'Awaiting transactions',
    short: '◐ Waiting',
    tone: 'warning',
  },
  resolved: {
    label: 'Difference accepted',
    short: '◆ Accepted',
    tone: 'success',
  },
  reconciled: { label: 'Reconciled', short: '● OK', tone: 'success' },
};
const ORDER = Object.keys(STATES) as State[];
/** How many statements the list shows until asked for all. */
const FIRST = 24;
const MONTHS = Array.from({ length: 12 }, (_, i) =>
  String(i + 1).padStart(2, '0'),
);

@Component({
  selector: 'app-statements-page',
  imports: [LoadState, PageHeader, RnfButton, RnfStatusBadge, RouterLink],
  templateUrl: './statements-page.html',
})
export class StatementsPage {
  private readonly filter = inject(FilterState);

  protected readonly account = signal<number | null>(null);
  protected readonly state = signal<State | null>(null);
  protected readonly all = signal(false);
  protected readonly states = ORDER.map((value) => ({
    value,
    label: STATES[value].label,
  }));
  protected readonly monthNames = MONTHS.map((month) =>
    formatMonth(`2000-${month}-01`).slice(0, 3),
  );

  protected readonly data = resource({
    loader: async () => {
      const [list, coverage] = await Promise.all([
        listStatements({ throwOnError: true }),
        getStatementCoverage({ throwOnError: true }),
      ]);
      return { ...list.data, coverage: coverage.data.items };
    },
  });

  private readonly loaded = computed(() =>
    this.data.hasValue() ? this.data.value() : undefined,
  );

  protected readonly problem = computed(() => {
    const error = this.data.error();
    return error ? problemMessage(error) : null;
  });
  protected readonly empty = computed(() => this.loaded()?.items.length === 0);

  protected readonly accounts = computed(() => [
    ...new Map(
      this.loaded()?.items.map((s) => [s.accountId, s.accountName]),
    ).entries(),
  ]);

  protected readonly grid = computed(() => {
    const data = this.loaded();
    if (!data) return null;
    return {
      rows: data.coverage.flatMap((account) => this.years(account, data.items)),
      without: data.coverage
        .filter((account) => !account.months.length)
        .map((account) => account.accountName),
    };
  });

  /** The chosen statements, the latest first. */
  protected readonly rows = computed(() => {
    const data = this.loaded();
    if (!data) return [];
    const account = this.account();
    const state = this.state();
    const format = (minor: number | null) =>
      minor === null ? '—' : formatMinor(minor, data.currency);
    return data.items
      .filter(
        (s) =>
          (account === null || s.accountId === account) &&
          (state === null || s.state === state),
      )
      .sort((a, b) => b.periodEnd.localeCompare(a.periodEnd))
      .map((s) => {
        const period = `${formatDate(s.periodStart)} to ${formatDate(s.periodEnd)}`;
        return {
          id: s.id,
          account: s.accountName,
          period,
          label: STATES[s.state].label,
          tone: STATES[s.state].tone,
          opening: format(s.openingBalanceMinor),
          closing: format(s.closingBalanceMinor),
          query: this.query(s.accountId, s.periodStart, s.periodEnd),
          exceptions: s.exceptions.map((e) => ({
            id: e.id,
            term: termName(e.term),
            expected: format(e.expectedMinor),
            actual: format(e.actualMinor),
            status: e.status,
            note: e.resolutionNote,
          })),
        };
      });
  });

  protected readonly shown = computed(() =>
    this.all() ? this.rows() : this.rows().slice(0, FIRST),
  );

  protected chooseAccount(event: Event): void {
    const value = (event.target as HTMLSelectElement).value;
    this.account.set(value ? Number(value) : null);
  }

  protected chooseState(event: Event): void {
    const value = (event.target as HTMLSelectElement).value;
    this.state.set(ORDER.find((state) => state === value) ?? null);
  }

  /** The rows of one account's statement period, on the posting date. */
  private query(accountId: number, from: string, to: string) {
    return transactionsQuery(this.filter, {
      from,
      to,
      accountId: [accountId],
      personId: [],
      categoryId: [],
      merchantId: [],
      tagId: [],
    });
  }

  private years(account: AccountCoverage, statements: Statement[]) {
    const covered = new Map(account.months.map((m) => [m.month, m.covered]));
    const years = [...new Set(account.months.map((m) => m.month.slice(0, 4)))]
      .sort()
      .reverse();
    return years.map((year) => ({
      key: `${account.accountId}-${year}`,
      account: account.accountName,
      year,
      cells: MONTHS.map((number) => {
        const month = `${year}-${number}`;
        const ending = statements.filter(
          (s) =>
            s.accountId === account.accountId && s.periodEnd.startsWith(month),
        );
        if (!ending.length) {
          const gap = covered.get(month) === false;
          return { month, text: gap ? '○ Gap' : '–', gap, link: null };
        }
        const worst =
          ORDER.find((state) => ending.some((s) => s.state === state)) ??
          ending[0].state;
        const { short, label } = STATES[worst];
        const name = formatMonth(`${month}-01`);
        return {
          month,
          text: short,
          gap: false,
          link: {
            label: `${account.accountName}, ${name}: ${label}`,
            danger: worst === 'exception',
            query: this.query(
              account.accountId,
              ending.map((s) => s.periodStart).sort()[0],
              ending.map((s) => s.periodEnd).sort()[ending.length - 1],
            ),
          },
        };
      }),
    }));
  }
}

function termName(term: string): string {
  if (term === 'equation') return 'Balance equation';
  const words = term.split('_').join(' ');
  return words.charAt(0).toUpperCase() + words.slice(1);
}
