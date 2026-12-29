import { BreakpointObserver } from '@angular/cdk/layout';
import { NgTemplateOutlet } from '@angular/common';
import { Component, computed, inject, resource } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { Params, Router, RouterLink } from '@angular/router';
import { problemMessage } from '@rn-forge/ng/core';
import { map } from 'rxjs';
import { ReferenceData } from '../../core/reference-data';
import { formatDate, formatMonth } from '../../shared/date';
import {
  DrillDown,
  GROSS_TYPES,
  keyFilter,
  monthRange,
  NET_TYPES,
  transactionsQuery,
} from '../../shared/drill-down';
import { FilterState } from '../../shared/filter-state';
import { formatMinor } from '../../shared/money';
import { Chart, ChartDatum } from '../../shared/ui/chart';
import { FilterBar } from '../../shared/ui/filter-bar';
import { KpiCard } from '../../shared/ui/kpi-card';
import { LoadState } from '../../shared/ui/load-state';
import { PageHeader } from '../../shared/ui/page-header';
import { changeText } from './change';
import { headline } from './headline';
import { loadOverview } from './overview-data';
import { paceChart } from './pace';
import { RankedBars, RankedRow } from './ranked-bars';
import { changedRows, WhatChanged } from './what-changed';
import { wentRows, WhereItWent } from './where-it-went';

@Component({
  selector: 'app-overview-page',
  imports: [
    Chart,
    FilterBar,
    KpiCard,
    LoadState,
    NgTemplateOutlet,
    PageHeader,
    RankedBars,
    RouterLink,
    WhatChanged,
    WhereItWent,
  ],
  templateUrl: './overview-page.html',
})
export class OverviewPage {
  private readonly filter = inject(FilterState);
  private readonly router = inject(Router);
  protected readonly reference = inject(ReferenceData);
  /** A narrow screen has room for half the months. */
  private readonly wide = toSignal(
    inject(BreakpointObserver)
      .observe('(min-width: 820px)')
      .pipe(map((state) => state.matches)),
    { requireSync: true },
  );

  protected readonly data = resource({
    params: () => this.filter.params(),
    loader: ({ params }) => loadOverview(params),
  });

  private readonly loaded = computed(() =>
    this.data.hasValue() ? this.data.value() : undefined,
  );

  protected readonly problem = computed(() => {
    const error = this.data.error();
    return error ? problemMessage(error) : null;
  });

  /** Neither the period nor the previous one has anything to show. */
  protected readonly empty = computed(() => {
    const data = this.loaded();
    if (!data) return false;
    const { current, previous } = data;
    const none = (metrics: typeof current) =>
      [
        metrics.grossSpendMinor,
        metrics.refundsMinor,
        metrics.incomeMinor,
      ].every((value) => value === 0);
    return (
      none(current) &&
      current.reviewCount === 0 &&
      current.otherCount === 0 &&
      (!previous || none(previous))
    );
  });

  protected readonly format = computed(() => {
    const currency = this.loaded()?.currency ?? 'USD';
    return (minor: number) => formatMinor(minor, currency);
  });

  protected readonly view = computed(() => {
    const data = this.loaded();
    if (!data) return null;
    const format = this.format();
    const { current, previous } = data;

    const card = (
      label: string,
      value: number,
      before: number | undefined,
      spend: boolean,
      query: Params | null,
    ) => {
      const change = changeText(value, before);
      return {
        label,
        value: format(value),
        change: change && { ...change, rose: spend && change.rose },
        query,
      };
    };
    const cards = [
      card(
        'Net spend',
        current.netSpendMinor,
        previous?.netSpendMinor,
        true,
        this.query({ type: NET_TYPES }),
      ),
      card(
        'Gross spend',
        current.grossSpendMinor,
        previous?.grossSpendMinor,
        true,
        this.query({ type: GROSS_TYPES }),
      ),
      card(
        'Income',
        current.incomeMinor,
        previous?.incomeMinor,
        false,
        this.query({ type: ['income'] }),
      ),
      card(
        'Refunds',
        current.refundsMinor,
        previous?.refundsMinor,
        false,
        this.query({ type: ['refund'] }),
      ),
      card(
        'Financing cost',
        current.financingCostMinor,
        previous?.financingCostMinor,
        true,
        this.financingQuery(),
      ),
    ];

    const merchants = data.merchants.map((row): RankedRow => {
      const key = row.key as number | null;
      const drill = keyFilter('merchant', key, this.filter.params());
      return {
        id: String(key),
        label: row.label,
        amountMinor: row.amountMinor,
        amount: format(row.amountMinor),
        query: drill && this.query({ ...drill, type: NET_TYPES }),
      };
    });

    // The months end with the period but do not follow its start, so each is
    // the whole month.
    const drawn = data.months.slice(this.wide() ? -12 : -6);
    const months = drawn.map((month) => {
      const range = monthRange(month.month, {});
      return {
        key: month.month,
        label: formatMonth(month.month),
        net: format(month.netSpendMinor),
        netQuery: this.query({ ...range, type: NET_TYPES }),
        income: format(month.incomeMinor),
        incomeQuery: this.query({ ...range, type: ['income'] }),
      };
    });

    const categoryQuery = (key: number | null) =>
      this.query({
        ...keyFilter('category', key, this.filter.params()),
        type: NET_TYPES,
      });

    const { previousPeriod, changes } = data;
    const changed =
      previous && previousPeriod
        ? changedRows({
            currency: data.currency,
            previous: previous.netSpendMinor,
            current: current.netSpendMinor,
            movers: changes.movers,
            restDifferenceMinor: changes.restDifferenceMinor ?? 0,
            previousQuery: this.query({ ...previousPeriod, type: NET_TYPES }),
            currentQuery: this.query({ type: NET_TYPES }),
            moverQuery: categoryQuery,
          })
        : null;

    return {
      headline: headline(
        {
          current: current.netSpendMinor,
          previous: previous?.netSpendMinor ?? null,
          previousPeriod,
          mover: changes.movers[0],
        },
        format,
      ),
      cards,
      changed,
      went: wentRows({
        currency: data.currency,
        netSpendMinor: current.netSpendMinor,
        items: changes.items,
        query: categoryQuery,
      }),
      spending: this.filter.linkTo({}),
      pace: paceChart(data.pace, format),
      months,
      monthsLine: months.length
        ? `The ${months.length} months to ${months[months.length - 1].label}`
        : '',
      series: [
        {
          key: 'net',
          label: 'Net spend',
          values: drawn.map((month) => month.netSpendMinor),
        },
        {
          key: 'income',
          label: 'Income',
          values: drawn.map((month) => month.incomeMinor),
        },
      ],
      merchants,
      largest: data.largest.map((row) => ({
        id: row.id,
        label: row.merchantName ?? row.description,
        detail: `${formatDate(row.date)} · ${row.accountName}`,
        amount: formatMinor(row.amountMinor, data.currency, { sign: 'never' }),
        query: this.query({ ids: [row.id] }),
      })),
    };
  });

  /** What the summary says is left out of the figures. */
  protected readonly waiting = computed(() => {
    const data = this.loaded();
    if (!data) return [];
    const { reviewCount, otherCount, otherOutflowMinor } = data.current;
    const items: { text: string; query: Params }[] = [];
    if (reviewCount) {
      items.push({
        text: `${reviewCount} suspected ${reviewCount === 1 ? 'duplicate is' : 'duplicates are'} left out until reviewed.`,
        query: this.query({ status: ['review'] }),
      });
    }
    if (otherCount) {
      const out = otherOutflowMinor
        ? ` (${this.format()(otherOutflowMinor)} paid out)`
        : '';
      items.push({
        text: `Not counted: ${otherCount} with no known type, such as deposits, tax refunds and checks${out}. Set a type to count them.`,
        query: this.query({ type: ['other'] }),
      });
    }
    return items;
  });

  protected openDay(datum: ChartDatum): void {
    const pace = this.loaded()?.pace;
    const line = datum.seriesKey === 'current' ? pace?.current : pace?.previous;
    const day = line?.[Number(datum.categoryKey)]?.date;
    if (day) {
      void this.router.navigate(['/transactions'], {
        queryParams: this.query({ from: day, to: day, type: NET_TYPES }),
      });
    }
  }

  protected openMonth(datum: ChartDatum): void {
    const month = this.view()?.months.find((m) => m.key === datum.categoryKey);
    if (month) {
      void this.router.navigate(['/transactions'], {
        queryParams:
          datum.seriesKey === 'net' ? month.netQuery : month.incomeQuery,
      });
    }
  }

  private query(drill: DrillDown): Params {
    return transactionsQuery(this.filter, drill);
  }

  /**
   * No filter says "fees on cards", so the rows are named: all interest and
   * the fees of credit cards.
   */
  private financingQuery(): Params | null {
    const cards = this.reference.creditCardIds();
    const ids = (this.loaded()?.fees.byAccount ?? [])
      .filter(
        (row) =>
          row.transactionType === 'interest' || cards.has(Number(row.key)),
      )
      .flatMap((row) => row.transactionIds);
    // Without the accounts the card fees cannot be told apart.
    return ids.length && this.reference.accounts().length
      ? this.query({ ids })
      : null;
  }
}
