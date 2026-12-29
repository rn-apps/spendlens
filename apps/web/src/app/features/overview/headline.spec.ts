import { formatMinor } from '../../shared/money';
import { headline } from './headline';

const period = { from: '2026-11-01', to: '2026-11-28' };
const format = (minor: number) => formatMinor(minor, 'USD');
const travel = (differenceMinor: number) => ({
  label: 'Travel',
  differenceMinor,
});
const dates = 'Nov 1, 2026 – Nov 28, 2026';

const say = (
  current: number,
  previous: number | null,
  mover?: { label: string; differenceMinor: number },
  previousPeriod = previous === null ? null : period,
) => headline({ current, previous, previousPeriod, mover }, format);

describe('headline', () => {
  it('says how much more or less, and names the previous period', () => {
    expect(say(108000, 100000)).toBe(
      `Net spend is $1,080.00, 8% more than in ${dates}.`,
    );
    expect(say(92000, 100000)).toBe(
      `Net spend is $920.00, 8% less than in ${dates}.`,
    );
    expect(say(92000, 100000, travel(-6000))).toBe(
      `Net spend is $920.00, 8% less than in ${dates}. Most of the change is Travel.`,
    );
  });

  it('gives one date when the previous period is one day', () => {
    expect(
      say(200, 100, undefined, { from: '2026-11-01', to: '2026-11-01' }),
    ).toBe('Net spend is $2.00, 100% more than in Nov 1, 2026.');
  });

  it('calls a change under 1% about the same, tested before rounding', () => {
    expect(say(100990, 100000, travel(990))).toBe(
      `Net spend is $1,009.90, about the same as in ${dates}.`,
    );
    expect(say(101000, 100000)).toBe(
      `Net spend is $1,010.00, 1% more than in ${dates}.`,
    );
  });

  it('says that nothing was spent before', () => {
    expect(say(500, 0, travel(500))).toBe(
      `Net spend is $5.00. Nothing was spent in ${dates}.`,
    );
  });

  it('gives the total alone without a previous period', () => {
    expect(say(500, null, travel(500))).toBe('Net spend is $5.00.');
  });

  it('names the first mover only when it drove the change', () => {
    const plain = `Net spend is $1,100.00, 10% more than in ${dates}.`;
    const named = `${plain} Most of the change is Travel.`;
    expect(say(110000, 100000, travel(-8000))).toBe(plain);
    expect(say(110000, 100000, travel(4999))).toBe(plain);
    expect(say(110000, 100000, travel(5000))).toBe(named);
  });
});
