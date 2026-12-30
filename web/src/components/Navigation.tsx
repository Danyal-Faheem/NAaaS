import type { ReactNode } from 'react';
import type { Meta } from '../api-types.ts';
import { lineage, type AreaTree, type Place } from '../areas.ts';
import { AreaLabel, Name, useText } from '../i18n/Fill.tsx';

export function Breadcrumb({ tree, place, meta, onSelect }: {
  tree: AreaTree;
  place: Place;
  meta: Meta;
  onSelect: (id: string | null) => void;
}) {
  const { t } = useText();
  const crumbs: { id: string | null; name: ReactNode }[] = [
    { id: null, name: t.pakistan },
    ...lineage(tree, place.area?.id ?? null).map((a) => ({ id: a.id, name: <AreaLabel area={a} /> })),
  ];
  const special = meta.specials.find((s) => s.id === place.special);
  if (special) crumbs.push({ id: special.id, name: <Name of={special} /> });
  return (
    <nav aria-label={t.breadcrumb}>
      <ol className="breadcrumb">
        {crumbs.map((crumb, i) => (
          <li key={crumb.id ?? 'pakistan'}>
            {i === crumbs.length - 1 ? (
              <span aria-current="page">{crumb.name}</span>
            ) : (
              <button type="button" className="link" onClick={() => onSelect(crumb.id)}>
                {crumb.name}
              </button>
            )}
          </li>
        ))}
      </ol>
    </nav>
  );
}
