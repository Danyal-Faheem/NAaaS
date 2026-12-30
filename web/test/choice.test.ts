import { describe, expect, it } from 'vitest';
import { ALL, has, isAll, isNothing, NOTHING, only, readChoice, theOne, toggled, within, writeChoice, type Choice } from '../src/choice.ts';

const list = ['a', 'b', 'c'];
const press = (start: Choice, ...ids: string[]) => ids.reduce((choice, id) => toggled(choice, id, list), start);
const ticked = (choice: Choice) => list.filter((id) => has(choice, id)).join('');

describe('the boxes of a list', () => {
  it('are all ticked at the start, and one that is unticked leaves out itself only', () => {
    expect(ticked(ALL)).toBe('abc');
    expect(press(ALL, 'b')).toEqual({ only: false, ids: ['b'] });
    expect(ticked(press(ALL, 'b'))).toBe('ac');
    expect(has(press(ALL, 'b'), 'added later')).toBe(true);
  });

  it('hold only what is ticked after "Select none"', () => {
    expect(ticked(NOTHING)).toBe('');
    expect(press(NOTHING, 'b')).toEqual(only('b'));
    expect(has(press(NOTHING, 'b'), 'added later')).toBe(false);
    expect([theOne(only('b')), theOne(press(NOTHING, 'a', 'b')), theOne(press(ALL, 'a', 'b')), theOne(NOTHING)]).toEqual(['b', null, null, null]);
  });

  it('pressed one by one to the end are the same as with the buttons', () => {
    expect(press(ALL, 'a', 'b', 'c')).toEqual(NOTHING);
    expect(press(NOTHING, 'c', 'a', 'b')).toEqual(ALL);
    expect(press(ALL, 'a', 'a')).toEqual(ALL);
    expect(press(NOTHING, 'a', 'a')).toEqual(NOTHING);
    // What isn't in the list counts for nothing there.
    expect(toggled({ only: true, ids: ['x', 'a'] }, 'a', list)).toEqual(NOTHING);
    expect(toggled({ only: true, ids: ['x', 'a', 'b'] }, 'c', list)).toEqual(ALL);
  });

  it.each<[string, Choice]>([['', ALL], ['event=none', NOTHING], ['event=a&event=b', { only: true, ids: ['a', 'b'] }], ['not_event=c', { only: false, ids: ['c'] }]])(
    'are in an address as %j', (address, choice) => {
      const params = new URLSearchParams();
      writeChoice(params, 'event', choice);
      expect(params.toString()).toBe(address);
      expect(readChoice(new URLSearchParams(address), 'event')).toEqual(choice);
    });

  it('are read from an address that says too much: what is named counts', () => {
    expect(readChoice(new URLSearchParams('event=a&not_event=b&event=a&event=none&event='), 'event')).toEqual(only('a'));
  });

  it('stay ticked if an old link names only what is gone, but not after "Select none"', () => {
    const known = new Set(list);
    expect(isAll(within(only('gone'), known))).toBe(true);
    expect(isAll(within({ only: false, ids: ['gone'] }, known))).toBe(true);
    expect(within({ only: true, ids: ['gone', 'a'] }, known)).toEqual(only('a'));
    expect(isNothing(within(NOTHING, known))).toBe(true);
  });
});
