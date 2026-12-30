// @vitest-environment happy-dom
import { act } from 'react';
import { createRoot } from 'react-dom/client';
import { expect, it, vi } from 'vitest';
import { SourceName } from '../src/components/SourceName.tsx';
import { UiContext } from '../src/i18n/Fill.tsx';
import './fixtures.ts';

vi.stubGlobal('IS_REACT_ACT_ENVIRONMENT', true);

it('shows a logo, or in every place at once the first letter of the name', () => {
  const [dawn, geo] = [{ id: 'dawn', name: 'Dawn' }, { id: 'geo', name: 'Geo News' }];
  const box = document.createElement('div');
  const root = createRoot(box);
  const show = (...sources: (typeof dawn)[]) =>
    act(() =>
      root.render(
        <>
          {sources.map((source, i) => (
            <SourceName key={i} source={source!} />
          ))}
          <UiContext value="ur">
            <SourceName source={dawn!} />
          </UiContext>
        </>,
      ),
    );
  const logos = () => [...box.querySelectorAll('.logo')].map((l) => l.querySelector('img')?.getAttribute('src') ?? l.textContent);

  show(dawn!, geo!, dawn!);
  expect(logos()).toEqual(['/logos/dawn.png', '/logos/geo.png', '/logos/dawn.png', '/logos/dawn.png']);
  expect([...box.querySelectorAll('img')].every((img) => img.alt === '')).toBe(true);

  act(() => box.querySelector('img')!.dispatchEvent(new Event('error')));
  expect(logos()).toEqual(['D', '/logos/geo.png', 'D', 'ڈ']);
  expect(box.querySelector('.logo')!.getAttribute('aria-hidden')).toBe('true');

  show(geo!, dawn!, dawn!, dawn!);
  expect(logos()).toEqual(['/logos/geo.png', 'D', 'D', 'D', 'ڈ']);
});
