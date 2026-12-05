import React from 'react';
import { createRoot } from 'react-dom/client';
import '@fontsource/dm-sans/latin-400.css';
import '@fontsource/dm-sans/latin-500.css';
import '@fontsource/ibm-plex-mono/latin-400.css';
import './style.css';
import { App } from './app';

// HeroUI reads the theme from an explicit attribute, so mirror the OS setting onto <html>.
const scheme = window.matchMedia('(prefers-color-scheme: dark)');

const applyScheme = () =>
  document.documentElement.setAttribute('data-theme', scheme.matches ? 'dark' : 'light');

applyScheme();

scheme.addEventListener('change', applyScheme);

createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
);
