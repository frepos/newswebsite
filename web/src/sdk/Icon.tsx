import type { SVGProps } from 'react';

const P = {
  telegram: 'm3 11 18-7-4 16-6-5-4 3v-6l10-5-8 7-6-3Z',
  home: 'M3 11.5 12 4l9 7.5M5.5 10v9.5h5v-5h3v5h5V10',
  apps: 'M4 4h6.5v6.5H4zM13.5 4H20v6.5h-6.5zM4 13.5h6.5V20H4zM13.5 13.5H20V20h-6.5z',
  settings: 'M12 15.5a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7ZM19.4 13.5a7.7 7.7 0 0 0 0-3l1.9-1.5-2-3.4-2.3.9a7.6 7.6 0 0 0-2.6-1.5L14 2.5h-4l-.4 2.5a7.6 7.6 0 0 0-2.6 1.5l-2.3-.9-2 3.4 1.9 1.5a7.7 7.7 0 0 0 0 3l-1.9 1.5 2 3.4 2.3-.9a7.6 7.6 0 0 0 2.6 1.5l.4 2.5h4l.4-2.5a7.6 7.6 0 0 0 2.6-1.5l2.3.9 2-3.4Z',
  user: 'M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8ZM4.5 20a7.5 7.5 0 0 1 15 0',
  globe: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18ZM3 12h18M12 3c2.6 2.6 3.9 5.6 3.9 9s-1.3 6.4-3.9 9c-2.6-2.6-3.9-5.6-3.9-9S9.4 5.6 12 3Z',
  search: 'M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14ZM20 20l-4-4',
  bookmark: 'M6.5 3.5h11v17L12 16.5l-5.5 4Z',
  refresh: 'M20 12a8 8 0 1 1-2.6-5.9M20 4v4.5h-4.5',
  close: 'M6 6l12 12M18 6 6 18',
  back: 'M9 5l7 7-7 7',
  share: 'M12 3v12M7.5 7.5 12 3l4.5 4.5M5 12v7.5h14V12',
  external: 'M14 4h6v6M20 4l-9 9M18 14v5.5H4.5V6H10',
  filter: 'M4 6h16M7 12h10M10 18h4',
  check: 'M5 12.5l4.5 4.5L19 7.5',
  chevron: 'M6 9l6 6 6-6',
  news: 'M5 4h11a3 3 0 0 1 3 3v13H8a3 3 0 0 1-3-3Zm4 4h6M9 12h6M9 16h3',
  newsGlobe: 'M4 12.5a8 8 0 0 1 16 0M5.2 8.5h13.6m-6.8-4c-1.7 2-2.7 4.7-2.7 8m2.7-8c1.7 2 2.7 4.7 2.7 8M3.5 12.5h17v6a1.5 1.5 0 0 1-1.5 1.5H5a1.5 1.5 0 0 1-1.5-1.5Zm4 3.75h9',
  photoArticle: 'M5 3.5h14a1.5 1.5 0 0 1 1.5 1.5v7a1.5 1.5 0 0 1-1.5 1.5H5A1.5 1.5 0 0 1 3.5 12V5A1.5 1.5 0 0 1 5 3.5ZM7.5 13l6-5.5 6 5M7.5 7h.1M4 17h16M9 20.5h11',
  desk: 'M4 8h16v10H4zM9 8V5h6v3M4 13h16',
  db: 'M12 10c4.4 0 8-1.3 8-3s-3.6-3-8-3-8 1.3-8 3 3.6 3 8 3ZM4 7v5c0 1.7 3.6 3 8 3s8-1.3 8-3V7M4 12v5c0 1.7 3.6 3 8 3s8-1.3 8-3v-5',
  fire: 'M12 21c3.6 0 6-2.4 6-5.6 0-2.4-1.4-4-2.6-5.4-.4 1.2-1 2-2 2.4C13.4 9 12.2 6 9.5 3.5 9.7 7 6 8.8 6 14.4 6 18.4 8.4 21 12 21Z',
  lock: 'M6.5 11h11v9h-11zM8.5 11V8a3.5 3.5 0 0 1 7 0v3',
  install: 'M12 4v11M7.5 10.5 12 15l4.5-4.5M5 19.5h14',
  logout: 'M10 4H5v16h5M15 8l4 4-4 4M19 12H9',
  clock: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18ZM12 7v5l3 2',
  layers: 'M12 3 3 8l9 5 9-5ZM3 12.5l9 5 9-5M3 16.5l9 5 9-5',
} as const;
export type IconName = keyof typeof P;

export function Icon({ name, size = 22, fill = false, ...rest }: { name: IconName; size?: number; fill?: boolean } & Omit<SVGProps<SVGSVGElement>, 'fill'>) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill={fill ? 'currentColor' : 'none'} stroke="currentColor"
         strokeWidth={1.8} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" {...rest}>
      <path d={P[name]} />
    </svg>
  );
}
