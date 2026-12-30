import { createContext, use, type ReactNode } from 'react';
import type { Area } from '../api-types.ts';
import { LANGUAGES, langOf, nameLang, nameOf, textOf, type Nameable, type Ui } from './text.ts';

export const UiContext = createContext<Ui>('en');

export function useText() {
  const ui = use(UiContext);
  return { ui, t: textOf(ui) };
}

/** Text from the data. It can't reorder the text around it, and is marked where it is in another language. */
export function Data({ children }: { children: string }) {
  const { ui } = useText();
  return <bdi lang={langOf(ui, children)}>{children}</bdi>;
}

/** A text of the catalogue with its {values} in place. */
export function Fill({ text, values }: { text: string; values: Record<string, ReactNode> }) {
  const { dir } = LANGUAGES[useText().ui];
  return text.split(/\{(\w+)\}/).map((part, i) => {
    if (i % 2 === 0) return part;
    const value = values[part];
    if (typeof value === 'string') return <Data key={i}>{value}</Data>;
    // A <bdi> takes its direction from its first letter, but not from one in a <bdi> inside it.
    return (
      <bdi key={i} dir={dir}>
        {value}
      </bdi>
    );
  });
}

export function Name({ of }: { of: Nameable }) {
  const { ui } = useText();
  return <bdi lang={nameLang(ui, of)}>{nameOf(ui, of)}</bdi>;
}

/** An Admin area with its level: "Lahore division". */
export function AreaLabel({ area }: { area: Area }) {
  const { t } = useText();
  return <Fill text={t.areaLabel[area.level]} values={{ name: <Name of={area} /> }} />;
}
