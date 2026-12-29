import { ComponentFixture, TestBed } from '@angular/core/testing';
import { ColorModeService, provideRnForgeColorMode } from '@rn-forge/ng/core';
import { provideEchartsCore } from 'ngx-echarts';
import { Chart, ChartDatum, ChartType } from './chart';
import { CHART_COLORS } from './chart-colors';

interface Option {
  color: string[];
  xAxis: { data: string[] };
  yAxis: { axisLabel: { formatter: (value: number) => string } };
  tooltip: { trigger?: string; valueFormatter: (value: number) => string };
  series: {
    showSymbol?: boolean;
    symbolSize?: number;
    lineStyle?: { color?: string; type?: number[]; width?: number };
    name: string;
    type: string;
    stack?: string;
    data: number[];
    itemStyle: { color: string; borderColor?: string; borderWidth?: number };
  }[];
}

const handlers = new Map<string, (event: object) => void>();
const chart = {
  setOption: vi.fn<(option: Option) => void>(),
  on: (name: string, handler: (event: object) => void) =>
    handlers.set(name, handler),
  off: (name: string) => handlers.delete(name),
  dispose: vi.fn(),
  isDisposed: () => false,
  resize: vi.fn(),
};

describe('Chart', () => {
  let fixture: ComponentFixture<Chart>;
  let el: HTMLElement;

  beforeEach(() => {
    localStorage.clear();
    handlers.clear();
    chart.setOption.mockClear();
    vi.stubGlobal(
      'ResizeObserver',
      class {
        observe = vi.fn();
        unobserve = vi.fn();
      },
    );
    TestBed.configureTestingModule({
      providers: [
        provideRnForgeColorMode({ storageKey: 'spendlens.theme' }),
        provideEchartsCore({ echarts: { init: () => chart } }),
        {
          provide: CHART_COLORS,
          useValue: () => {
            const scheme = document.documentElement.style.colorScheme;
            return {
              series: Array.from({ length: 10 }, (_, i) => `${scheme}-${i}`),
              text: scheme,
              line: scheme,
              surface: scheme,
              muted: `${scheme}-muted`,
              subtle: `${scheme}-subtle`,
            };
          },
        },
      ],
    });
  });

  afterEach(() => vi.unstubAllGlobals());

  const render = async (type: ChartType = 'bar') => {
    fixture = TestBed.createComponent(Chart);
    fixture.componentRef.setInput('type', type);
    fixture.componentRef.setInput('categories', [
      { key: '2026-01', label: 'Jan' },
      { key: '2026-02', label: 'Feb' },
    ]);
    fixture.componentRef.setInput('series', [
      { key: 'food', label: 'Food', values: [1200, 300] },
      { key: 'other', label: 'Other', values: [5, 0] },
    ]);
    fixture.componentRef.setInput('format', (v: number) => `$${v}`);
    fixture.componentRef.setInput('label', 'Spending by month');
    el = fixture.nativeElement as HTMLElement;
    await fixture.whenStable();
    await vi.waitFor(() => expect(chart.setOption).toHaveBeenCalled());
  };
  const option = () => chart.setOption.mock.lastCall?.[0] as Option;

  it('passes minor units and formats only the axis and tooltip', async () => {
    await render();
    expect(option().xAxis.data).toEqual(['Jan', 'Feb']);
    expect(option().series.map((s) => [s.name, s.type, s.data])).toEqual([
      ['Food', 'bar', [1200, 300]],
      ['Other', 'bar', [5, 0]],
    ]);
    expect(option().yAxis.axisLabel.formatter(100)).toBe('$100');
    expect(option().tooltip.valueFormatter(7)).toBe('$7');
  });

  it('gives Other the last colour', async () => {
    await render();
    const scheme = document.documentElement.style.colorScheme;
    expect(option().series.map((s) => s.itemStyle.color)).toEqual([
      `${scheme}-0`,
      `${scheme}-9`,
    ]);
  });

  it('draws income as an outlined tint', async () => {
    await render();
    fixture.componentRef.setInput(
      'series',
      ['net', 'income', 'food'].map((key) => ({
        key,
        label: key,
        values: [1, 2],
      })),
    );
    await fixture.whenStable();
    const scheme = document.documentElement.style.colorScheme;
    expect(option().series.map((s) => s.itemStyle)).toEqual([
      { color: `${scheme}-0` },
      {
        color: `${scheme}-muted`,
        borderColor: `${scheme}-0`,
        borderWidth: 1,
      },
      { color: `${scheme}-1` },
    ]);
  });

  it('stacks a stacked bar and draws lines', async () => {
    await render('stacked-bar');
    expect(option().series.map((s) => s.stack)).toEqual(['total', 'total']);
    fixture.componentRef.setInput('type', 'line');
    await fixture.whenStable();
    expect(option().series.map((s) => [s.type, s.stack])).toEqual([
      ['line', undefined],
      ['line', undefined],
    ]);
  });

  const withSeries = async (keys: string[]) => {
    fixture.componentRef.setInput(
      'series',
      keys.map((key) => ({ key, label: key, values: [1, 2] })),
    );
    await fixture.whenStable();
  };

  it('draws the previous period as a muted dashed line', async () => {
    await render('line');
    await withSeries(['previous', 'current']);
    const scheme = document.documentElement.style.colorScheme;
    const [previous, current] = option().series;
    expect(previous.lineStyle).toEqual({
      color: `${scheme}-subtle`,
      type: [5, 4],
      width: 1.5,
    });
    expect(previous.itemStyle.color).toBe(`${scheme}-subtle`);
    expect(current.itemStyle.color).toBe(`${scheme}-0`);
    expect(current.lineStyle).toEqual({ width: 2.5 });
  });

  it("shows a line's points only under the pointer", async () => {
    await render('line');
    for (const series of option().series) {
      expect(series.showSymbol).toBe(false);
      expect(series.symbolSize).toBeGreaterThanOrEqual(8);
    }
    expect(option().tooltip.trigger).toBe('axis');
    fixture.componentRef.setInput('type', 'bar');
    await fixture.whenStable();
    expect(option().tooltip.trigger).toBeUndefined();
  });

  it('can leave the table out', async () => {
    await render();
    fixture.componentRef.setInput('table', false);
    await fixture.whenStable();
    expect(el.querySelector('table')).toBeNull();
    expect(el.querySelector('[role="img"]')).not.toBeNull();
  });

  it('emits the keys of the clicked datum', async () => {
    await render();
    const clicks: ChartDatum[] = [];
    fixture.componentInstance.datumClick.subscribe((d) => clicks.push(d));
    handlers.get('click')?.({ seriesIndex: 1, dataIndex: 0 });
    expect(clicks).toEqual([{ categoryKey: '2026-01', seriesKey: 'other' }]);
  });

  it('takes the new colours when the theme changes', async () => {
    await render();
    const mode = TestBed.inject(ColorModeService);
    mode.set('dark');
    await fixture.whenStable();
    expect(option().series[0].itemStyle.color).toBe('dark-0');
    mode.set('light');
    await fixture.whenStable();
    expect(option().series[0].itemStyle.color).toBe('light-0');
  });

  it('has a text alternative with the same numbers', async () => {
    await render();
    expect(el.querySelector('[role="img"]')?.getAttribute('aria-label')).toBe(
      'Spending by month',
    );
    const table = el.querySelector('table') as HTMLTableElement;
    expect(table.parentElement?.classList).toContain('sr-only');
    expect(table.querySelector('caption')?.textContent).toContain(
      'Spending by month',
    );
    const rows = [...table.querySelectorAll('tr')].map((row) =>
      [...row.children].map((cell) => cell.textContent?.trim()),
    );
    expect(rows).toEqual([
      ['Category', 'Food', 'Other'],
      ['Jan', '$1200', '$5'],
      ['Feb', '$300', '$0'],
    ]);
  });
});
