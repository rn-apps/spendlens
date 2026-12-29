import { changeText } from './change';

const more = 'more than the previous period';
const less = 'less than the previous period';

describe('changeText', () => {
  it('says how much less or more, and marks only a rise', () => {
    expect(changeText(88, 100)).toEqual({
      arrow: '↓',
      text: '12%',
      spoken: less,
      rose: false,
    });
    expect(changeText(125, 100)).toEqual({
      arrow: '↑',
      text: '25%',
      spoken: more,
      rose: true,
    });
  });

  it('takes the percentage of the previous absolute value', () => {
    expect(changeText(-50, -100)).toMatchObject({ arrow: '↑', text: '50%' });
  });

  it('reads a change that rounds to zero as under 1%', () => {
    expect(changeText(100001, 100000)).toEqual({
      arrow: '↑',
      text: '<1%',
      spoken: more,
      rose: true,
    });
    expect(changeText(99999, 100000)).toMatchObject({
      arrow: '↓',
      text: '<1%',
      spoken: less,
    });
  });

  it('says that there is no change', () => {
    expect(changeText(100, 100)).toEqual({ text: 'no change', rose: false });
  });

  it('says that there was nothing before, without a rise', () => {
    const none = { text: 'none before', rose: false };
    expect(changeText(5, 0)).toEqual(none);
    expect(changeText(0, 0)).toEqual(none);
  });

  it('is left out without a previous period', () => {
    expect(changeText(5, undefined)).toBeUndefined();
  });
});
