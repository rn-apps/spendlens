import { NgTemplateOutlet } from '@angular/common';
import { Component, computed, input } from '@angular/core';
import { Params, RouterLink } from '@angular/router';
import { ChangeRow } from '../../api/client';
import { formatMinor } from '../../shared/money';

export interface ChangedRow {
  id: string;
  label: string;
  /** A total stands on zero; a difference starts where the last row ended. */
  kind: 'previous' | 'difference' | 'current';
  minor: number;
  amount: string;
  /** The query of the row's transactions; `null` when there is no filter. */
  query: Params | null;
}

export interface ChangedFacts {
  currency: string;
  previous: number;
  current: number;
  movers: ChangeRow[];
  restDifferenceMinor: number;
  previousQuery: Params;
  currentQuery: Params;
  moverQuery: (key: number | null) => Params | null;
}

/** The previous total, what moved it and the current total, as rows. */
export function changedRows(facts: ChangedFacts): ChangedRow[] {
  const { currency } = facts;
  const total = (
    kind: 'previous' | 'current',
    label: string,
    minor: number,
    query: Params,
  ): ChangedRow => ({
    id: kind,
    label,
    kind,
    minor,
    amount: formatMinor(minor, currency),
    query,
  });
  const difference = (
    id: string,
    label: string,
    minor: number,
    query: Params | null,
  ): ChangedRow => ({
    id,
    label,
    kind: 'difference',
    minor,
    amount: formatMinor(minor, currency, { sign: 'always' }),
    query,
  });
  return [
    total('previous', 'Previous period', facts.previous, facts.previousQuery),
    ...facts.movers.map((row) =>
      difference(
        `mover-${row.key}`,
        row.label,
        row.differenceMinor ?? 0,
        facts.moverQuery(row.key),
      ),
    ),
    difference('rest', 'Everything else', facts.restDifferenceMinor, null),
    total('current', 'This period', facts.current, facts.currentQuery),
  ];
}

/** The outlines of the pale bars are what reaches 3:1 on the card. */
function toneOf({ kind, minor }: ChangedRow): string {
  if (kind === 'current') return 'bg-accent';
  if (kind === 'previous') return 'border border-accent bg-accent-muted';
  return minor > 0
    ? 'border border-(--app-accent-2-text) bg-(--app-accent-2-muted)'
    : 'border border-border-strong bg-surface-2';
}

/**
 * How the previous total became the current one, as horizontal bars on one
 * scale. Without rows there is no previous period.
 */
@Component({
  selector: 'app-what-changed',
  imports: [NgTemplateOutlet, RouterLink],
  host: { class: 'block rounded-lg border border-border bg-surface-1 p-4' },
  template: `
    <h2 class="mb-2 text-lg font-semibold">What changed</h2>
    @if (bars(); as bars) {
      <ol class="space-y-2">
        @for (row of bars; track row.id) {
          <li>
            <ng-template #content>
              <span class="flex justify-between gap-3">
                <span class="min-w-0 break-words">{{ row.label }}</span>
                &ngsp;
                <span
                  class="tabular-nums"
                  [class.text-(--app-accent-2-text)]="row.rose">
                  @if (row.rose) {
                    <span aria-hidden="true">{{ '↑ ' }}</span>
                  }
                  {{ row.amount }}
                </span>
              </span>
              <span class="relative mt-1 block h-2" aria-hidden="true">
                @if (row.bar; as bar) {
                  <span
                    data-testid="bar"
                    [class]="'absolute inset-y-0 rounded-pill ' + row.tone"
                    [style.left.%]="bar.left"
                    [style.width.%]="bar.width"></span>
                }
              </span>
            </ng-template>
            @if (row.query) {
              <a
                class="block"
                routerLink="/transactions"
                [queryParams]="row.query">
                <ng-container *ngTemplateOutlet="content" />
              </a>
            } @else {
              <ng-container *ngTemplateOutlet="content" />
            }
          </li>
        }
      </ol>
    } @else {
      <p class="text-subtle">
        There is no previous period to compare with, because this one has no
        start or no end.
      </p>
    }
  `,
})
export class WhatChanged {
  readonly rows = input.required<ChangedRow[] | null>();

  protected readonly bars = computed(() => {
    const rows = this.rows();
    if (!rows) return null;
    let running = 0;
    const spans = rows.map((row) => {
      const difference = row.kind === 'difference';
      const start = difference ? running : 0;
      const end = difference ? running + row.minor : row.minor;
      if (row.kind !== 'current') running = end;
      return { row, start, end };
    });
    const ends = spans.flatMap(({ start, end }) => [start, end]);
    const min = Math.min(0, ...ends);
    const size = Math.max(0, ...ends) - min || 1;
    return spans.map(({ row, start, end }) => ({
      ...row,
      rose: row.kind === 'difference' && row.minor > 0,
      tone: toneOf(row),
      bar:
        start === end
          ? null
          : {
              left: ((Math.min(start, end) - min) / size) * 100,
              width: (Math.abs(end - start) / size) * 100,
            },
    }));
  });
}
