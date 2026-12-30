import { describe, expect, it } from 'vitest';
import type { Area, Level } from '../src/api-types.ts';
import { buildTree } from '../src/areas.ts';
import { isArabic } from '../src/i18n/text.ts';
import { findAreas, fold, searchIndex } from '../src/search.ts';
import { meta } from './fixtures.ts';

const area = (id: string, name: string, ur?: string): Area => ({
  id,
  level: (id.split('.').length - 1) as Level,
  name,
  names: ur ? { ur } : {},
  parent: id.split('.').length > 2 ? id.slice(0, id.lastIndexOf('.')) : null,
});

// A made-up corner of the map, with the shapes of the real names.
const index = searchIndex(
  buildTree([
    area('P.1', 'Punjab', 'پنجاب'),
    area('P.1.1', 'Lahore', 'لاہور'),
    area('P.1.1.1', 'Lahore', 'لاہور'),
    area('P.1.1.2', 'Kasur', 'قصور'),
    area('P.2', 'Islamabad Capital Territory', 'اسلام آباد'),
    area('P.2.1', 'Islamabad'),
    area('P.2.1.1', 'Islamabad'),
    area('P.3', 'Sindh', 'سندھ'),
    area('P.3.1', 'Karachi', 'کراچی'),
    area('P.3.1.1', 'Central Karachi', 'کراچی وسطی'),
    area('P.4', 'Gilgit-Baltistan', 'گلگت بلتستان'),
    area('P.5', 'Balochistan', 'بلوچستان'),
    area('P.5.1', 'Quetta', 'کوئٹہ'),
    area('P.5.2', 'Nasirabad', 'نصیر آباد'),
    area('P.3.2', 'Mirpur Khas', 'میرپور خاص'),
  ]),
);
const found = (query: string) => findAreas(index, query).map((s) => `${s.area.name} (${s.area.level})`);

describe('English search', () => {
  it('ignores case, accents and punctuation', () => {
    for (const query of ['LAHORE', 'Lahóre', ' lahore. ', 'la-hore']) expect(found(query).join(), query).toContain('Lahore');
    expect(fold("D.G. Khan's")).toBe('dg khans');
  });

  it('puts the start of the name first, then the start of a later word', () => {
    expect(found('kara')).toEqual(['Karachi (2)', 'Central Karachi (3)']);
    expect(found('balti')).toEqual(['Gilgit-Baltistan (1)']);
    expect(found('ba')[0]).toBe('Balochistan (1)');
    expect(found('ba')[1]).toBe('Gilgit-Baltistan (1)');
  });

  it('finds no name by letters inside a word, so that Enter searches the headlines for them', () => {
    for (const query of ['bad', 'war', 'arachi', 'abadcapital']) expect(found(query), query).toEqual([]);
    expect(found('capitalterr')).toEqual(['Islamabad Capital Territory (1)']);
  });

  it('matches words in any order, each from its start', () => {
    expect(found('karachi central')).toEqual(['Central Karachi (3)']);
    expect(found('territory isl')).toEqual(['Islamabad Capital Territory (1)']);
    expect(found('karachi entral')).toEqual([]);
  });

  it('matches compounds written joined or apart', () => {
    expect(found('mirpurkhas')).toEqual(['Mirpur Khas (2)']);
    expect(found('nasir abad')).toEqual(['Nasirabad (2)']);
  });

  it('offers one name at several levels, told apart by level and parent', () => {
    expect(findAreas(index, 'lahore').map((s) => [s.area.id, s.parent?.name, s.parent?.level])).toEqual([
      ['P.1.1.1', 'Lahore', 2],
      ['P.1.1', 'Punjab', 1],
    ]);
  });

  it('offers Islamabad once', () => {
    for (const query of ['islamabad', 'اسلام آباد', 'isl']) {
      expect(findAreas(index, query).filter((s) => s.area.name.startsWith('Islamabad')).map((s) => s.area.id), query).toEqual(['P.2']);
    }
  });

  it('finds Rawalpindi for Pindi, before a tehsil that starts with it', () => {
    const near = searchIndex(
      buildTree([
        area('P.1', 'Punjab', 'پنجاب'),
        area('P.1.1', 'Rawalpindi', 'راولپنڈی'),
        area('P.1.1.1', 'Rawalpindi', 'راولپنڈی'),
        area('P.1.1.2', 'Attock', 'اٹک'),
        area('P.1.1.2.1', 'Pindi Gheb', 'پنڈی گھیب'),
      ]),
    );
    for (const query of ['Pindi', 'پنڈی']) expect(findAreas(near, query).map((s) => s.area.id), query).toEqual(['P.1.1.1', 'P.1.1', 'P.1.1.2.1']);
  });

  it('finds nothing for nothing', () => {
    expect(found('')).toEqual([]);
    expect(found(' - ')).toEqual([]);
    expect(found('atlantis')).toEqual([]);
  });
});

describe('Urdu search', () => {
  it.each([
    ['Arabic yeh', 'كراچي', 'Karachi (2)'],
    ['alef maksura', 'کراچى', 'Karachi (2)'],
    ['Arabic kaf', 'كراچی', 'Karachi (2)'],
    ['Arabic heh', 'لاهور', 'Lahore (3)'],
    ['do-chashmi heh', 'لاھور', 'Lahore (3)'],
    ['diacritics', 'لَاہُور', 'Lahore (3)'],
    ['a zero-width non-joiner', 'لا‌ہور', 'Lahore (3)'],
    ['a direction mark', '‏لاہور', 'Lahore (3)'],
    ['tatweel', 'لاـہور', 'Lahore (3)'],
    ['a hamza on yeh', 'کوئٹہ', 'Quetta (2)'],
    ['its Arabic-keyboard form', 'كوئٹه', 'Quetta (2)'],
    ['no space in a compound', 'نصیرآباد', 'Nasirabad (2)'],
    ['a plain alef for alef madda', 'اسلام اباد', 'Islamabad Capital Territory (1)'],
  ])('folds %s', (_, query, first) => expect(found(query)[0]).toBe(first));

  it('puts an area that shares its Urdu name with the area above it before that', () => {
    const shared = searchIndex(
      buildTree([
        area('P.1', 'Khyber Pakhtunkhwa', 'خیبر پختونخوا'),
        area('P.1.1', 'Dera Ismail Khan', 'ڈیرہ اسماعیل خان'),
        area('P.1.1.1', 'D. I. Khan', 'ڈیرہ اسماعیل خان'),
        area('P.2', 'Balochistan', 'بلوچستان'),
        area('P.2.1', 'Sibbi', 'سبی'),
        area('P.2.1.1', 'Sibi', 'سبی'),
        area('P.3', 'Sindh', 'سندھ'),
        area('P.3.1', 'Shaheed Benazirabad', 'شہید بینظیر آباد'),
        area('P.3.1.1', 'Shaheed Benazir Abad', 'شہید بینظیر آباد'),
      ]),
    );
    for (const id of ['P.1.1.1', 'P.2.1.1', 'P.3.1.1']) {
      const { names } = shared.find((entry) => entry.area.id === id)!.area;
      expect(findAreas(shared, names!.ur!).map((s) => s.area.id), id).toEqual([id, id.slice(0, 5)]);
    }
  });

  it('knows the Arabic script from the Latin', () => {
    expect(isArabic('لاہور')).toBe(true);
    expect(isArabic('Lahore')).toBe(false);
  });
});

describe('search in the other languages', () => {
  const others = searchIndex(
    buildTree([
      { ...area('P.1', 'Sindh', 'سندھ'), names: { ur: 'سندھ', sd: 'سنڌ' } },
      { ...area('P.1.1', 'Karachi', 'کراچی'), names: { ur: 'کراچی', sd: 'ڪراچي' } },
      { ...area('P.1.2', 'Kot Ghulam Muhammad'), names: { sd: 'ڪوٽ غلام محمد' } },
      { ...area('P.2', 'Khyber Pakhtunkhwa'), names: { ps: 'خيبر پښتونخوا' } },
      { ...area('P.2.1', 'Rawalpindi', 'راولپنڈی'), names: { ur: 'راولپنڈی', ps: 'راولپنډۍ' } },
      { ...area('P.2.2', 'Gujrat'), names: { ps: 'ګجرات' } },
      { ...area('P.2.3', 'Quetta'), names: { ps: 'کوټه' } },
    ]),
  );
  it.each([
    ['Sindhi letters', 'ڪراچي', 'Karachi'],
    ['another keyboard for them', 'كراچي', 'Karachi'],
    ['a Sindhi name', 'سنڌ', 'Sindh'],
    ['the hard t of Urdu for that of Sindhi', 'کوٹ غلام', 'Kot Ghulam Muhammad'],
    ['Pashto letters', 'راولپنډۍ', 'Rawalpindi'],
    ['the hard d of Urdu for that of Pashto', 'راولپنڈی', 'Rawalpindi'],
    ['the Pashto gaf', 'گجرات', 'Gujrat'],
    ['the Pashto hard t', 'کوٹہ', 'Quetta'],
    ['a yeh of either kind', 'خیبر پښتونخوا', 'Khyber Pakhtunkhwa'],
  ])('finds by %s', (_, query, first) => expect(findAreas(others, query)[0]?.area.name).toBe(first));
});

describe('search over every area', () => {
  const all = searchIndex(buildTree(meta.areas));

  it('offers each area but the two levels Islamabad stands for', () => {
    expect(all).toHaveLength(meta.areas.length - 2);
    expect(findAreas(all, 'islamabad').map((s) => s.area.id)).toEqual(['PAK.002']);
  });

  it.each([
    ['KP', 'Khyber Pakhtunkhwa 1'],
    ['KPK', 'Khyber Pakhtunkhwa 1'],
    ['AJK', 'Azad Jammu and Kashmir 1'],
    ['Azad Kashmir', 'Azad Jammu and Kashmir 1'],
    ['آزاد کشمیر', 'Azad Jammu and Kashmir 1'],
    ['GB', 'Gilgit-Baltistan 1'],
    ['ICT', 'Islamabad Capital Territory 1'],
    ['Isb', 'Islamabad Capital Territory 1'],
    ['Pindi', 'Rawalpindi 3', 'Rawalpindi 2'],
    ['DG Khan', 'Dera Ghazi Khan 3', 'Dera Ghazi Khan 2'],
    ['Dera Ismail Khan', 'D. I. Khan 3', 'Dera Ismail Khan 2'],
    ['DI Khan', 'D. I. Khan 3', 'Dera Ismail Khan 2'],
    ['Karachi South', 'South Karachi 3'],
    ['Lower Dir', 'Dir Lower 3'],
    ['Nawabshah', 'Shaheed Benazir Abad 3', 'Shaheed Benazirabad 2'],
    ['نواب شاہ', 'Shaheed Benazir Abad 3', 'Shaheed Benazirabad 2'],
    ['Baluchistan', 'Balochistan 1'],
    ['Qila Saifullah', 'Killa Saifullah 3'],
    ['نوشہرہ', 'Nowshera 3'],
  ])('finds the common name %s first', (query, ...wanted) => {
    const first = findAreas(all, query).slice(0, wanted.length);
    expect(first.map((s) => `${s.area.name} ${s.area.level}`)).toEqual(wanted);
  });

  it('has a district directly before the division of its name, and an exact name first', () => {
    const twins = all.flatMap((district) => {
      const division = all.find(({ area }) => area.id === district.area.parent && area.level === 2);
      return division && division.area.name === district.area.name ? [[district.area.id, division.area.id, division.area.name]] : [];
    });
    expect(twins.length).toBeGreaterThan(20);
    for (const [district, division, name] of twins) {
      expect(findAreas(all, name!).slice(0, 2).map((s) => s.area.id), name).toEqual([district, division]);
    }
    // No district has the name of these.
    for (const name of ['karachi', 'hazara']) expect(findAreas(all, name)[0]!.area.level, name).toBe(2);
  });

  it('never offers two suggestions that read the same', () => {
    const lines = all.map((s) => [s.area.name, s.area.level, s.parent?.name, s.parent?.level].join());
    expect(new Set(lines).size).toBe(lines.length);
  });
});
