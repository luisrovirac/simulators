const ICONS = {
  menu: <path d="M3.5 6.5h17M3.5 12h17M3.5 17.5h17" />,
  home: <path d="M3 10.5 12 3l9 7.5V21h-6v-6H9v6H3z" />,
  search: (
    <>
      <circle cx="11" cy="11" r="7" />
      <path d="M20.5 20.5 16 16" />
    </>
  ),
  grid: (
    <>
      <rect x="3" y="3" width="7" height="7" rx="1" />
      <rect x="14" y="3" width="7" height="7" rx="1" />
      <rect x="3" y="14" width="7" height="7" rx="1" />
      <rect x="14" y="14" width="7" height="7" rx="1" />
    </>
  ),
  layers: <path d="m12 2 9.5 5L12 12 2.5 7 12 2ZM2.5 12 12 17l9.5-5M2.5 17 12 22l9.5-5" />,
  box: <path d="M21 7.8 12 3 3 7.8v8.4L12 21l9-4.8V7.8ZM3 7.8l9 4.8 9-4.8M12 12.6V21" />,
  storage: (
    <>
      <ellipse cx="12" cy="5.5" rx="8" ry="3" />
      <path d="M4 5.5v13c0 1.7 3.6 3 8 3s8-1.3 8-3v-13" />
      <path d="M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3" />
    </>
  ),
  database: (
    <>
      <ellipse cx="12" cy="5" rx="8" ry="3" />
      <path d="M4 5v14c0 1.7 3.6 3 8 3s8-1.3 8-3V5" />
      <path d="M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3" />
    </>
  ),
  globe: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="M3 12h18M12 3c2.4 2.4 3.6 5.4 3.6 9s-1.2 6.6-3.6 9c-2.4-2.4-3.6-5.4-3.6-9S9.6 5.4 12 3Z" />
    </>
  ),
  network: (
    <>
      <rect x="9" y="2.5" width="6" height="4.5" rx="0.5" />
      <rect x="2.5" y="17" width="6" height="4.5" rx="0.5" />
      <rect x="15.5" y="17" width="6" height="4.5" rx="0.5" />
      <path d="M12 7v5M5.5 17v-3h13v3M12 12v2" />
    </>
  ),
  shield: <path d="M12 3l8 3v6c0 4.8-3.4 7.8-8 9-4.6-1.2-8-4.2-8-9V6l8-3Z" />,
  key: (
    <>
      <circle cx="8" cy="8" r="4.5" />
      <path d="m11.2 11.2 9 9M16.5 16.5l2-2M14 14l2-2" />
    </>
  ),
  chart: <path d="M4 20V10M10 20V4M16 20v-7M22 20H2" />,
  users: (
    <>
      <circle cx="9" cy="8" r="3.5" />
      <path d="M2.5 21c0-4 2.9-6 6.5-6s6.5 2 6.5 6" />
      <path d="M16.5 4.5a3.3 3.3 0 0 1 0 6.4M18 15.2c2.2.5 3.5 2.3 3.5 5.8" />
    </>
  ),
  settings: (
    <>
      <path d="M4 7h9M17 7h3M4 17h3M11 17h9" />
      <circle cx="15" cy="7" r="2.2" />
      <circle cx="9" cy="17" r="2.2" />
    </>
  ),
  bell: (
    <>
      <path d="M18 8.5a6 6 0 1 0-12 0c0 6.5-3 6.5-3 8.5h18c0-2-3-2-3-8.5Z" />
      <path d="M9.8 21a2.3 2.3 0 0 0 4.4 0" />
    </>
  ),
  help: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="M9.3 9.2a2.8 2.8 0 1 1 4.2 2.5c-.9.5-1.5 1.2-1.5 2.3v.3" />
      <path d="M12 17.6v.2" />
    </>
  ),
  feedback: <path d="M21 15a3 3 0 0 1-3 3H8l-5 4V6a3 3 0 0 1 3-3h12a3 3 0 0 1 3 3v9Z" />,
  terminal: (
    <>
      <rect x="3.5" y="4.5" width="17" height="15" rx="1" />
      <path d="m7 9 3 3-3 3M13 15h4" />
    </>
  ),
  sparkle: (
    <>
      <path d="m12 3 1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9L12 3Z" />
      <path d="M18.5 16.5l.7 1.8 1.8.7-1.8.7-.7 1.8-.7-1.8-1.8-.7 1.8-.7.7-1.8Z" />
    </>
  ),
  chevronDown: <path d="m6 9 6 6 6-6" />,
  chevronRight: <path d="m9 6 6 6-6 6" />,
  chevronLeft: <path d="m15 6-6 6 6 6" />,
  plus: <path d="M12 5v14M5 12h14" />,
  minus: <path d="M5 12h14" />,
  pencil: <path d="M4 20h4L20.5 7.5l-4-4L4 16v4ZM14 6l4 4" />,
  trash: <path d="M3.5 6.5h17M9 6.5V4h6v2.5M6 6.5 7 21h10l1-14.5M10 10.5v6M14 10.5v6" />,
  close: <path d="m6 6 12 12M18 6 6 18" />,
  check: <path d="m4 12.5 5 5L20 6" />,
  warning: (
    <>
      <path d="M12 3.2 22 21H2L12 3.2Z" />
      <path d="M12 9v5.2M12 17.5v.4" />
    </>
  ),
  error: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="m8.5 8.5 7 7M15.5 8.5l-7 7" />
    </>
  ),
  info: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="M12 11v6M12 7.4v.4" />
    </>
  ),
  external: <path d="M14 3.5h6.5V10M20.5 3.5 11 13M18.5 14v6a1 1 0 0 1-1 1h-13a1 1 0 0 1-1-1v-13a1 1 0 0 1 1-1h6" />,
  refresh: <path d="M20 11a8 8 0 1 0-2.4 5.7M20 4.5V11h-6.5" />,
  filter: <path d="M3 5h18l-7.2 8v6l-3.6 2v-8L3 5Z" />,
  download: <path d="M12 3v12M7 10.5l5 5 5-5M4 21h16" />,
  upload: <path d="M12 21V9M7 13.5l5-5 5 5M4 3h16" />,
  star: <path d="m12 3 2.9 5.8 6.4 1-4.6 4.5 1.1 6.4-5.8-3-5.8 3 1.1-6.4L3.7 9.8l6.4-1L12 3Z" />,
  copy: (
    <>
      <rect x="8" y="8" width="12" height="12" rx="1.5" />
      <path d="M16 8V5a2 2 0 0 0-2-2H5a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h3" />
    </>
  ),
  play: <path d="M8 5.5 19 12 8 18.5v-13Z" />,
  stop: <rect x="6" y="6" width="12" height="12" rx="1" />,
  restart: <path d="M3.5 12a8.5 8.5 0 1 0 2.7-6.2M3.5 4v5h5" />,
  tag: (
    <>
      <path d="M20.5 13.5 13.5 20.5 3 10V3h7l10.5 10.5Z" />
      <circle cx="7.5" cy="7.5" r="1.2" />
    </>
  ),
  clock: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="M12 7v5.5l3.3 2" />
    </>
  ),
  location: (
    <>
      <path d="M12 21s7-5.2 7-11a7 7 0 1 0-14 0c0 5.8 7 11 7 11Z" />
      <circle cx="12" cy="10" r="2.4" />
    </>
  ),
  cpu: (
    <>
      <rect x="6" y="6" width="12" height="12" rx="1" />
      <rect x="9.5" y="9.5" width="5" height="5" />
      <path d="M9 2v4M15 2v4M9 18v4M15 18v4M2 9h4M2 15h4M18 9h4M18 15h4" />
    </>
  ),
  lock: (
    <>
      <rect x="4.5" y="10.5" width="15" height="10.5" rx="1.5" />
      <path d="M8 10.5V7.5a4 4 0 0 1 8 0v3" />
    </>
  ),
  sun: (
    <>
      <circle cx="12" cy="12" r="4" />
      <path d="M12 2v2M12 20v2M2 12h2M20 12h2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M19.1 4.9l-1.4 1.4M6.3 17.7l-1.4 1.4" />
    </>
  ),
  moon: <path d="M21 13.2A8.7 8.7 0 1 1 10.8 3a6.7 6.7 0 0 0 10.2 10.2Z" />,
  logout: <path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4M16 17l5-5-5-5M21 12H9" />,
  more: (
    <>
      <circle cx="5" cy="12" r="1.3" />
      <circle cx="12" cy="12" r="1.3" />
      <circle cx="19" cy="12" r="1.3" />
    </>
  ),
  arrowRight: <path d="M4 12h16M14 6l6 6-6 6" />,
  arrowLeft: <path d="M20 12H4M10 6l-6 6 6 6" />,
  vm: (
    <>
      <rect x="2.5" y="4" width="19" height="12.5" rx="1" />
      <path d="M8 20.5h8M12 16.5v4M6.5 8h4M6.5 11h2.5" />
    </>
  ),
  appservice: (
    <>
      <rect x="3" y="3" width="7.5" height="7.5" rx="1" />
      <rect x="13.5" y="3" width="7.5" height="7.5" rx="1" />
      <rect x="3" y="13.5" width="7.5" height="7.5" rx="1" />
      <path d="M17.2 13.5v7.5M13.5 17.2H21" />
    </>
  ),
  dashboard: (
    <>
      <rect x="3" y="3" width="8" height="8" rx="1" />
      <rect x="13" y="3" width="8" height="5" rx="1" />
      <rect x="13" y="10" width="8" height="11" rx="1" />
      <rect x="3" y="13" width="8" height="8" rx="1" />
    </>
  ),
  link: <path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1.7 1.7M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1.7-1.7" />,
  eye: (
    <>
      <path d="M2 12s3.7-6.5 10-6.5S22 12 22 12s-3.7 6.5-10 6.5S2 12 2 12Z" />
      <circle cx="12" cy="12" r="2.6" />
    </>
  ),
  eyeOff: <path d="M3 3l18 18M10.6 6.1A9.8 9.8 0 0 1 12 6c6.3 0 10 6 10 6a17 17 0 0 1-3.3 4M6.3 8.2A17 17 0 0 0 2 12s3.7 6 10 6a10 10 0 0 0 4-.8M9.9 9.9a3 3 0 0 0 4.2 4.2" />,
  save: (
    <>
      <path d="M4 4h12l4 4v12H4V4Z" />
      <path d="M8 4v5h7V4M8 20v-6h8v6" />
    </>
  ),
  list: (
    <>
      <path d="M8 6h13M8 12h13M8 18h13" />
      <circle cx="3.5" cy="6" r="1" />
      <circle cx="3.5" cy="12" r="1" />
      <circle cx="3.5" cy="18" r="1" />
    </>
  ),
  sidebar: (
    <>
      <rect x="3" y="4" width="18" height="16" rx="1.5" />
      <path d="M9 4v16" />
    </>
  ),
  money: (
    <>
      <rect x="2.5" y="6" width="19" height="12" rx="2" />
      <circle cx="12" cy="12" r="3" />
      <path d="M6 9.5v.01M18 14.5v.01" />
    </>
  ),
  activity: <path d="M2 12h4l2.5-7 5 14 3-9 2.5 2H22" />,
  file: <path d="M6 2h8l4 4v16H6V2ZM14 2v5h5M9 13h6M9 17h6" />,
  checkCircle: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="m8 12 3 3 5.5-6" />
    </>
  ),
  alertBell: (
    <>
      <path d="M18 8.5a6 6 0 1 0-12 0c0 6.5-3 6.5-3 8.5h18c0-2-3-2-3-8.5Z" />
      <path d="M9.8 21a2.3 2.3 0 0 0 4.4 0M12 2v.5" />
    </>
  ),
  sidebarLeft: (
    <>
      <rect x="3" y="4" width="18" height="16" rx="1.5" />
      <path d="M9 4v16M5.5 8h1M5.5 11h1" />
    </>
  ),
  eye2: (
    <>
      <path d="M2 12s3.5-6 10-6 10 6 10 6-3.5 6-10 6-10-6-10-6Z" />
      <circle cx="12" cy="12" r="2.5" />
    </>
  ),
  currency: <path d="M12 2v20M17 6.5c0-2-2.2-3-5-3s-5 1-5 3.5 2.5 3 5 3.5 5 1.5 5 3.5-2.2 3-5 3-5-1-5-3" />,
  layers3: <path d="m12 2 9 5-9 5-9-5 9-5ZM3 12l9 5 9-5M3 17l9 5 9-5" />,
  plusCircle: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="M12 8v8M8 12h8" />
    </>
  ),
  workspaces: (
    <>
      <rect x="3" y="4" width="18" height="16" rx="1" />
      <path d="M3 9h18M9 9v11" />
    </>
  ),
  kubernetes: (
    <>
      <path d="M12 2.5 20.5 6.6l2 9.1-5.9 7.3H7.4l-5.9-7.3 2-9.1L12 2.5Z" />
      <circle cx="12" cy="12" r="2.6" />
      <path d="M12 6v3.4M12 14.6V18M6.6 9.4l3 1.5M14.4 13.1l3 1.5M6.6 14.6l3-1.5M14.4 10.9l3-1.5" />
    </>
  ),
  bolt: <path d="M13 2 4.5 13.5H11L10 22l8.5-11.5H12L13 2Z" />,
  cosmos: (
    <>
      <circle cx="12" cy="12" r="3" />
      <ellipse cx="12" cy="12" rx="10" ry="4" />
      <ellipse cx="12" cy="12" rx="10" ry="4" transform="rotate(60 12 12)" />
    </>
  ),
  loadbalancer: (
    <>
      <circle cx="12" cy="5" r="2.5" />
      <circle cx="5" cy="19" r="2.5" />
      <circle cx="12" cy="19" r="2.5" />
      <circle cx="19" cy="19" r="2.5" />
      <path d="M12 7.5v9M10.5 7 6 16.8M13.5 7 18 16.8" />
    </>
  ),
  gateway: (
    <>
      <rect x="3" y="8" width="18" height="8" rx="1.5" />
      <path d="M7 12h10M14 9.5 17 12l-3 2.5M2 12H0M24 12h-2" />
    </>
  ),
  firewall: (
    <>
      <rect x="3" y="4" width="18" height="16" rx="1" />
      <path d="M3 9.3h18M3 14.7h18M9 4v5.3M15 9.3v5.4M9 14.7V20" />
    </>
  ),
  backup: (
    <>
      <path d="M12 3a9 9 0 1 1-8.5 6M3.5 3.5V9H9" />
      <path d="M12 7.5V12l3 2" />
    </>
  ),
  queue: (
    <>
      <rect x="2.5" y="7" width="5" height="10" rx="1" />
      <rect x="9.5" y="7" width="5" height="10" rx="1" />
      <rect x="16.5" y="7" width="5" height="10" rx="1" />
    </>
  ),
  dns: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="M8 9.5h2.5a2.5 2.5 0 0 1 0 5H8v-5ZM15 14.5v-5l2.5 5v-5" />
    </>
  ),
  disk: (
    <>
      <ellipse cx="12" cy="6" rx="8" ry="3" />
      <path d="M4 6v12c0 1.7 3.6 3 8 3s8-1.3 8-3V6" />
      <circle cx="12" cy="13.5" r="1.5" />
    </>
  ),
  scale: (
    <>
      <rect x="2.5" y="10" width="6" height="9" rx="1" />
      <rect x="9" y="7" width="6" height="12" rx="1" />
      <rect x="15.5" y="4" width="6" height="15" rx="1" />
    </>
  ),
  workflow: (
    <>
      <rect x="2.5" y="3" width="7" height="5" rx="1" />
      <rect x="14.5" y="10" width="7" height="5" rx="1" />
      <rect x="2.5" y="16" width="7" height="5" rx="1" />
      <path d="M6 8v8M9.5 5.5H18v4.5M14.5 12.5H6" />
    </>
  ),
  share: <path d="M6 12a2.5 2.5 0 1 0 0 .01M18 5.5a2.5 2.5 0 1 0 0 .01M18 18.5a2.5 2.5 0 1 0 0 .01M8.2 11 15.8 6.6M8.2 13l7.6 4.4" />,
  policy: (
    <>
      <path d="M12 3l8 3v6c0 4.8-3.4 7.8-8 9-4.6-1.2-8-4.2-8-9V6l8-3Z" />
      <path d="m8.5 12 2.5 2.5 4.5-5" />
    </>
  ),
  advisor: (
    <>
      <path d="M9 18h6M10 21h4M12 3a6 6 0 0 0-3.5 10.9c.6.5 1 1.2 1 2V16h5v-.1c0-.8.4-1.5 1-2A6 6 0 0 0 12 3Z" />
    </>
  ),
  rocket: (
    <>
      <path d="M5 15c-1.5 1-2 4-2 6 2 0 5-.5 6-2M9 18l-3-3M14.5 3.5C18 3 20.5 3.5 20.5 3.5s.5 2.5 0 6c-.6 3.6-4 6.8-8 8.5l-5-5c1.7-4 4.9-7.4 8.5-8Z" />
      <circle cx="15" cy="9" r="1.6" />
    </>
  ),
  graph: (
    <>
      <circle cx="5" cy="6" r="2.2" />
      <circle cx="19" cy="6" r="2.2" />
      <circle cx="12" cy="18" r="2.2" />
      <path d="M7 7l3.8 9.2M17 7l-3.8 9.2M7.2 6h9.6" />
    </>
  ),
  move: <path d="M5 9 2 12l3 3M9 5l3-3 3 3M15 19l-3 3-3-3M19 9l3 3-3 3M2 12h20M12 2v20" />,
  flask: <path d="M9 3h6M10 3v6.5L4.6 18.4A1.7 1.7 0 0 0 6 21h12a1.7 1.7 0 0 0 1.4-2.6L14 9.5V3M7.2 15h9.6" />,
  infinity: <path d="M12 12c-2-2.6-3.6-4-5.5-4a4 4 0 0 0 0 8c1.9 0 3.5-1.4 5.5-4Zm0 0c2 2.6 3.6 4 5.5 4a4 4 0 0 0 0-8c-1.9 0-3.5 1.4-5.5 4Z" />,
  sliders: (
    <>
      <path d="M4 6h10M18 6h2M4 12h4M12 12h8M4 18h12M20 18h0" />
      <circle cx="16" cy="6" r="2" />
      <circle cx="10" cy="12" r="2" />
      <circle cx="18" cy="18" r="2" />
    </>
  ),
  entra: (
    <>
      <path d="M12 2.5 3 13l9 8.5 9-8.5-9-10.5Z" />
      <path d="M3 13h18M12 2.5v19" />
    </>
  ),
  pulse: <path d="M2.5 12h4l2.5-6 4 12 2.5-6h6" />,
  databricks: <path d="m12 3 9 5-9 5-9-5 9-5ZM3 12.5l9 5 9-5M3 16.5l9 5 9-5" />,
  openshift: (
    <>
      <circle cx="12" cy="12" r="8.5" />
      <path d="M3.8 9.5 20 14.5M4.5 15.5 19.5 8.5" />
    </>
  ),
  natgw: (
    <>
      <rect x="3" y="8" width="8" height="8" rx="1.5" />
      <path d="M11 12h10M17 8l4 4-4 4M7 8V4M7 20v-4" />
    </>
  ),
};

export function Icon({ name, size = 18, className = "", strokeWidth = 1.5, style }) {
  const content = ICONS[name] || ICONS.box;
  return (
    <svg
      viewBox="0 0 24 24"
      width={size}
      height={size}
      fill="none"
      stroke="currentColor"
      strokeWidth={strokeWidth}
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
      aria-hidden="true"
      style={style}
    >
      {content}
    </svg>
  );
}

export function MicrosoftLogo({ size = 20 }) {
  return (
    <svg viewBox="0 0 23 23" width={size} height={size} aria-hidden="true">
      <rect x="1" y="1" width="10" height="10" fill="#f25022" />
      <rect x="12" y="1" width="10" height="10" fill="#7fba00" />
      <rect x="1" y="12" width="10" height="10" fill="#00a4ef" />
      <rect x="12" y="12" width="10" height="10" fill="#ffb900" />
    </svg>
  );
}

export function AzureMark({ size = 22 }) {
  return (
    <svg viewBox="0 0 24 24" width={size} height={size} aria-hidden="true">
      <defs>
        <linearGradient id="azgrad" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stopColor="#1a9cf0" />
          <stop offset="100%" stopColor="#0067b8" />
        </linearGradient>
      </defs>
      <path d="M9.1 3.3h5.7l-5.9 15.2h-5L9.1 3.3Z" fill="url(#azgrad)" opacity="0.85" />
      <path d="M12.4 8.2 20.5 20.7h-6.9l-3.4-5.1 2.2-7.4Z" fill="#0078d4" />
      <path d="m8.2 14.9 2.9-2.3 5.1 8.1H8.8l-.6-5.8Z" fill="#50b6f5" opacity="0.9" />
    </svg>
  );
}

export function AzureLogo({ markSize = 22, textSize = 15 }) {
  return (
    <span className="azure-logo">
      <AzureMark size={markSize} />
      <span className="azure-logo-text" style={{ fontSize: textSize }}>
        Microsoft <strong>Azure</strong>
      </span>
    </span>
  );
}

const TILE_COLORS = {
  compute: "#0078d4",
  storage: "#0078d4",
  web: "#0078d4",
  databases: "#d13438",
  networking: "#0078d4",
  security: "#107c10",
  analytics: "#8764b8",
  containers: "#0078d4",
  identity: "#0078d4",
  management: "#605e5c",
  integration: "#5c2d91",
  aiml: "#8764b8",
  devops: "#0078d4",
};

export function ServiceIcon({ name = "box", color, size = 40, iconSize, className = "" }) {
  const tint = color || "#0078d4";
  return (
    <span
      className={`service-icon ${className}`}
      style={{
        width: size,
        height: size,
        background: `color-mix(in srgb, ${tint} 12%, transparent)`,
        color: tint,
        borderRadius: Math.max(4, size * 0.18),
      }}
    >
      <Icon name={name} size={iconSize || Math.round(size * 0.55)} strokeWidth={1.6} />
    </span>
  );
}

export function toneColor(tone) {
  return TILE_COLORS[tone] || "#0078d4";
}
