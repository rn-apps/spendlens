import { Component, computed, inject, resource } from '@angular/core';
import { RouterLink } from '@angular/router';
import { problemMessage } from '@rn-forge/ng/core';
import { RnfStatusBadge } from '@rn-forge/ng-tailwind';
import { listRecurring, Series } from '../../api/client';
import { formatDate } from '../../shared/date';
import { idsQuery } from '../../shared/drill-down';
import { FilterState } from '../../shared/filter-state';
import { formatMinor } from '../../shared/money';
import { LoadState } from '../../shared/ui/load-state';
import { PageHeader } from '../../shared/ui/page-header';

const CADENCES = { monthly: 'Monthly', annual: 'Yearly' } as const;

/**
 * Every recurring series. It reads all of the history: a yearly charge needs
 * more than the global period holds.
 */
@Component({
  selector: 'app-recurring-page',
  imports: [LoadState, PageHeader, RnfStatusBadge, RouterLink],
  templateUrl: './recurring-page.html',
})
export class RecurringPage {
  private readonly filter = inject(FilterState);

  protected readonly data = resource({
    loader: async () => (await listRecurring({ throwOnError: true })).data,
  });

  private readonly loaded = computed(() =>
    this.data.hasValue() ? this.data.value() : undefined,
  );

  protected readonly problem = computed(() => {
    const error = this.data.error();
    return error ? problemMessage(error) : null;
  });
  protected readonly empty = computed(() => this.loaded()?.items.length === 0);

  protected readonly groups = computed(() => {
    const data = this.loaded();
    if (!data) return [];
    const format = (minor: number) => formatMinor(minor, data.currency);
    const row = (series: Series) => {
      const rise = series.stepUp;
      return {
        id: series.merchantId,
        name: series.merchantName,
        ended: !series.active,
        cadence: CADENCES[series.cadence],
        typical: format(series.typicalAmountMinor),
        annual: format(series.annualCostMinor),
        lastBilled: formatDate(series.lastBilled),
        query: idsQuery(this.filter, series.transactionIds),
        rise: rise && {
          label:
            `Price up from ${format(rise.oldAmountMinor)} ` +
            `to ${format(rise.newAmountMinor)}`,
          query: idsQuery(
            this.filter,
            series.transactionIds.slice(
              series.transactionIds.indexOf(rise.firstTransactionIdAtNewAmount),
            ),
          ),
        },
      };
    };
    return [
      { heading: 'Active', active: true },
      { heading: 'May have ended', active: false },
    ]
      .map(({ heading, active }) => ({
        heading,
        rows: data.items.filter((item) => item.active === active).map(row),
      }))
      .filter((group) => group.rows.length);
  });
}
