import { Component, computed, inject, resource, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { problemMessage } from '@rn-forge/ng/core';
import { RnfButton, RnfStatusBadge } from '@rn-forge/ng-tailwind';
import {
  listSavings,
  refreshSavings,
  SavingsItem,
  SavingsList,
  updateSaving,
} from '../../api/client';
import { idsQuery } from '../../shared/drill-down';
import { FilterState } from '../../shared/filter-state';
import { formatMinor } from '../../shared/money';
import { KpiCard } from '../../shared/ui/kpi-card';
import { LoadState } from '../../shared/ui/load-state';
import { PageHeader } from '../../shared/ui/page-header';

type Status = SavingsItem['status'];

const MOVES: Record<Status, string> = {
  accepted: 'Plan it',
  rejected: 'Not for us',
  completed: 'Done',
  proposed: 'Bring back',
};
const STATUSES: Record<Status, string | null> = {
  proposed: null,
  accepted: 'Planned',
  rejected: 'Not for us',
  completed: 'Done',
};
const UNCERTAINTY = {
  low: 'Low uncertainty',
  medium: 'Medium uncertainty',
  high: 'High uncertainty',
} as const;

@Component({
  selector: 'app-savings-page',
  imports: [
    KpiCard,
    LoadState,
    PageHeader,
    RnfButton,
    RnfStatusBadge,
    RouterLink,
  ],
  templateUrl: './savings-page.html',
})
export class SavingsPage {
  private readonly filter = inject(FilterState);

  protected readonly showRejected = signal(false);
  protected readonly busy = signal(false);
  /** Why the last check or move failed. */
  protected readonly failure = signal<string | null>(null);

  protected readonly data = resource({
    loader: async () => (await listSavings({ throwOnError: true })).data,
  });

  private readonly loaded = computed(() =>
    this.data.hasValue() ? this.data.value() : undefined,
  );

  protected readonly problem = computed(() => {
    const error = this.data.error();
    return error ? problemMessage(error) : null;
  });
  protected readonly empty = computed(() => this.loaded()?.items.length === 0);

  protected readonly view = computed(() => {
    const data = this.loaded();
    if (!data) return null;
    const format = (minor: number) => formatMinor(minor, data.currency);
    return {
      total: format(data.totalMinor),
      cards: data.items
        .filter((item) => this.showRejected() || item.status !== 'rejected')
        .map((item) => {
          const count = item.transactionIds.length;
          return {
            id: item.id,
            title: item.title,
            effect: `${format(item.estAnnualEffectMinor)} a year`,
            assumptions: item.assumptions,
            uncertainty: UNCERTAINTY[item.uncertainty],
            status: STATUSES[item.status],
            overlaps: !item.counted && item.status !== 'rejected',
            evidence: `See ${count} transaction${count === 1 ? '' : 's'}`,
            query: idsQuery(this.filter, item.transactionIds),
            moves: item.moves.map((to) => ({ to, label: MOVES[to] })),
          };
        }),
    };
  });

  protected check(): Promise<void> {
    return this.change(
      async () => (await refreshSavings({ throwOnError: true })).data,
    );
  }

  protected move(id: number, status: Status): Promise<void> {
    return this.change(async () => {
      const response = await updateSaving({
        path: { opportunity_id: id },
        body: { status },
        throwOnError: true,
      });
      return response.data;
    });
  }

  /** Shows the list a change returns, or why it failed. One at a time. */
  private async change(request: () => Promise<SavingsList>): Promise<void> {
    if (this.busy()) return;
    this.busy.set(true);
    this.failure.set(null);
    try {
      this.data.value.set(await request());
    } catch (error) {
      this.failure.set(problemMessage(error));
    } finally {
      this.busy.set(false);
    }
  }
}
