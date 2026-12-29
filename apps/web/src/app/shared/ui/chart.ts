import { Component, computed, inject, input, output } from '@angular/core';
import { ColorModeService } from '@rn-forge/ng/core';
import type { ECElementEvent, EChartsCoreOption } from 'echarts/core';
import { NgxEchartsDirective } from 'ngx-echarts';
import { CHART_COLORS } from './chart-colors';

export type ChartType = 'bar' | 'stacked-bar' | 'line';

export interface ChartCategory {
  key: string;
  label: string;
}

/**
 * One value per category, in minor units. The series with the key `other` is
 * drawn in the neutral colour, the one with the key `income` in the muted
 * accent with an accent outline, and the one with the key `previous` as a thin
 * dashed line in the subtle text colour.
 */
export interface ChartSeries {
  key: string;
  label: string;
  values: number[];
}

export interface ChartDatum {
  categoryKey: string;
  seriesKey: string;
}

/** A bar or line chart, with a table of the same numbers for screen readers. */
@Component({
  selector: 'app-chart',
  imports: [NgxEchartsDirective],
  host: { class: 'block' },
  template: `
    <div
      echarts
      class="h-72 w-full"
      role="img"
      [attr.aria-label]="label()"
      [options]="options()"
      (chartClick)="clicked($event)"></div>
    <!-- A table ignores the width of sr-only and would widen the page. -->
    @if (table()) {
      <div class="sr-only">
        <table>
          <caption>
            {{
              label()
            }}
          </caption>
          <thead>
            <tr>
              <th scope="col">Category</th>
              @for (item of series(); track item.key) {
                <th scope="col">{{ item.label }}</th>
              }
            </tr>
          </thead>
          <tbody>
            @for (
              category of categories();
              track category.key;
              let i = $index
            ) {
              <tr>
                <th scope="row">{{ category.label }}</th>
                @for (item of series(); track item.key) {
                  <td>{{ format()(item.values[i]) }}</td>
                }
              </tr>
            }
          </tbody>
        </table>
      </div>
    }
  `,
})
export class Chart {
  readonly type = input.required<ChartType>();
  readonly categories = input.required<ChartCategory[]>();
  readonly series = input.required<ChartSeries[]>();
  /** Turns an amount in minor units into the text shown. */
  readonly format = input.required<(value: number) => string>();
  /** The chart's name for assistive technology. */
  readonly label = input.required<string>();
  /** Whether the numbers are also given as a hidden table. */
  readonly table = input(true);
  readonly datumClick = output<ChartDatum>();

  private readonly colorMode = inject(ColorModeService);
  private readonly readColors = inject(CHART_COLORS);

  protected readonly options = computed<EChartsCoreOption>(() => {
    // The page's colours follow the scheme, so read them again when it changes.
    this.colorMode.resolved();
    const colors = this.readColors();
    const neutral = colors.series.length - 1;
    const type = this.type();
    const format = this.format();
    const text = { color: colors.text };
    const axisLine = { lineStyle: { color: colors.line } };
    let next = 0;
    return {
      color: colors.series,
      grid: { left: 8, right: 8, top: 40, bottom: 8, containLabel: true },
      legend: {
        show: this.series().length > 1,
        // Many series page through one row instead of covering the plot.
        type: 'scroll',
        top: 0,
        textStyle: text,
      },
      tooltip: {
        // A line's points are hidden, so the whole day is hovered.
        trigger: type === 'line' ? 'axis' : undefined,
        backgroundColor: colors.surface,
        borderColor: colors.line,
        textStyle: text,
        valueFormatter: (value: number) => format(value),
      },
      xAxis: {
        type: 'category',
        data: this.categories().map((category) => category.label),
        axisLabel: text,
        axisLine,
      },
      yAxis: {
        type: 'value',
        // Ticks stay whole minor units.
        minInterval: 1,
        axisLabel: {
          ...text,
          formatter: (value: number) => format(value).replace(/\.00$/, ''),
        },
        splitLine: axisLine,
      },
      series: this.series().map((series) => {
        const base = {
          name: series.label,
          type: type === 'line' ? 'line' : 'bar',
          stack: type === 'stacked-bar' ? 'total' : undefined,
          data: series.values,
        };
        const color = () =>
          series.key === 'previous'
            ? colors.subtle
            : colors.series[
                series.key === 'other' ? neutral : next++ % neutral
              ];
        const itemStyle =
          series.key === 'income'
            ? // The muted fill alone is too faint on the card to be seen.
              {
                color: colors.muted,
                borderColor: colors.series[0],
                borderWidth: 1,
              }
            : { color: color() };
        if (type !== 'line') return { ...base, itemStyle };
        return {
          ...base,
          itemStyle,
          // A point appears under the pointer, large enough to be hit.
          showSymbol: false,
          // The default symbol is hollow with a white fill, wrong on a dark card.
          symbol: 'circle',
          symbolSize: 8,
          lineStyle:
            series.key === 'previous'
              ? { color: colors.subtle, type: [5, 4], width: 1.5 }
              : { width: 2.5 },
        };
      }),
    };
  });

  protected clicked({ seriesIndex, dataIndex }: ECElementEvent): void {
    const series = this.series()[seriesIndex ?? -1];
    const category = this.categories()[dataIndex];
    if (series && category) {
      this.datumClick.emit({
        categoryKey: category.key,
        seriesKey: series.key,
      });
    }
  }
}
