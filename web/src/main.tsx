import { StrictMode, type ReactNode } from 'react';
import { createRoot } from 'react-dom/client';
import { Boundary, Broken } from './components/Broken.tsx';
import { loadText } from './i18n/text.ts';
import { here } from './languages.ts';
import { placeIn } from './place/address.ts';
import './styles.css';
import './place/place.css';

// The map's library is large, and a place page has no map. Links between the two load a page anew.
const page =
  placeIn(location.pathname) === null
    ? import('./App.tsx').then(({ App }) => <App />)
    : import('./place/PlacePage.tsx').then(({ PlaceApp }) => <PlaceApp />);

const show = (content: ReactNode) =>
  createRoot(document.getElementById('root')!).render(
    <StrictMode>
      <Boundary>{content}</Boundary>
    </StrictMode>,
  );

const text = loadText(here().ui);
Promise.all([page, text]).then(
  ([content]) => show(content),
  async (error: unknown) => {
    console.error(error);
    await text.catch(() => {}); // so that a page without its script still says so in its language
    show(<Broken />);
  },
);
