import { useCallback, useEffect, useState } from 'react';
import { getCandleBaseline, getHealth, getIngestionRuns, getSymbols } from './api.js';

const navItems = [
  ['Overview', '◫', '#overview'],
  ['Research', '⌁', '#research'],
  ['Backtests', '▤', '#backtests'],
  ['Experiments', '◉', '#experiments'],
  ['Data quality', '▦', '#data-quality']
];

const pageDetails = {
  '#research': {
    eyebrow: 'SIGNAL RESEARCH', title: 'Research', description: 'Review market context and rule-based research signals.',
    cards: [
      ['Current decision', 'NO TRADE', 'No validated market data or approved signal is available.'],
      ['Market context', 'Unavailable', 'Connect MT5 and load closed bars before analysis.'],
      ['Signal explanation', 'No signal', 'Every future signal must include a logged rule and its inputs.']
    ]
  },
  '#backtests': {
    eyebrow: 'STRATEGY VALIDATION', title: 'Backtests', description: 'Review cost-aware historical simulations and out-of-sample results.',
    cards: [
      ['Backtest runs', 'None recorded', 'The simulator and historical dataset are not connected.'],
      ['Cost scenarios', 'Not calculated', 'Reports will include 1×, 1.5×, 2× and 3× stated costs.'],
      ['Validation state', 'Not run', 'No clean dataset, backtest engine, or validation report exists yet.']
    ]
  },
  '#experiments': {
    eyebrow: 'RESEARCH REGISTRY', title: 'Experiments', description: 'Hypotheses are registered before testing; failed experiments are recorded too.',
    cards: [
      ['Registered hypotheses', 'None recorded', 'Pre-registration storage is not connected.'],
      ['Recent experiments', 'None recorded', 'No experiment has been run in this prototype.'],
      ['Holdout status', 'Not configured', 'Holdout access controls are not connected.']
    ]
  },
  '#data-quality': {
    eyebrow: 'PIPELINE MONITORING', title: 'Data quality', description: 'Inspect source coverage and data checks before research uses a dataset.',
    cards: [
      ['MT5 history', 'Not loaded', 'No bars have been ingested.'],
      ['Timestamp checks', 'Not evaluated', 'MT5 Python API documents returned bar times as UTC; each upload reports its check status.'],
      ['Spread coverage', 'Not evaluated', 'Spread units and hourly coverage are not confirmed.']
    ]
  },
  '#settings': {
    eyebrow: 'WORKSPACE CONFIGURATION', title: 'Settings', description: 'Connection and display configuration for the research workspace.',
    cards: [
      ['MT5 connection', 'Not connected', 'No terminal connection is configured.'],
      ['Database', 'Not configured', 'PostgreSQL settings have not been added.'],
      ['Currency display', 'USD · EUR · GBP · JPY · KES', 'KES conversion stays unavailable until an FX-rate source is configured.']
    ]
  }
};

function Icon({ children }) {
  return <span className="icon" aria-hidden="true">{children}</span>;
}

function BrandMark() {
  return <span className="brand-logo-window"><img className="brand-logo-image" src="/purix-research-logo.png" alt="PURIX Research" /></span>;
}

function MetricCard({ label, value, detail, icon, tone = '' }) {
  return <article className="metric-card">
    <div className="metric-top"><span>{label}</span><span className={`metric-icon ${tone}`}>{icon}</span></div>
    <strong className="metric-value">{value}</strong>
    <span className="metric-detail">{detail}</span>
  </article>;
}

function EmptyChart({ savedBars, latestRun }) {
  return <div className="chart-empty">
    <svg className="chart-grid" viewBox="0 0 800 260" preserveAspectRatio="none" aria-hidden="true">
      <path d="M0 35H800M0 95H800M0 155H800M0 215H800" />
      <path className="chart-dash" d="M0 130H800" />
    </svg>
    <div className="chart-empty-content">
      <span className="chart-empty-icon">⌁</span>
      <strong>{savedBars ? `${savedBars} recent raw bars received` : 'Price history will appear here'}</strong>
      <span>{savedBars ? (latestRun?.timestamp_status === 'verified' && latestRun?.price_basis_status === 'verified' ? 'Timestamp and Bid price basis verified; a clean chart dataset is still required.' : latestRun?.timestamp_status === 'verified' ? 'Timestamps verified; chart price basis is still unverified.' : 'Data checks are incomplete; bars are not ready to plot.') : 'Connect MT5 and collect closed bars to view a chart.'}</span>
    </div>
    <div className="chart-axis"><span>{savedBars ? 'Raw data · not chart-ready' : 'Waiting for market data'}</span><span>OHLC · M5</span></div>
  </div>;
}

function AutomationControl({ ingestionRuns, ingestionStatus, baselineReport }) {
  const [message, setMessage] = useState('');
  const savedBars = ingestionRuns.reduce((total, run) => total + (run.rows_inserted || 0), 0);
  const latest = ingestionRuns[0];
  const dataReadiness = latest?.timestamp_status === 'verified' && latest?.price_basis_status === 'verified'
    ? 'timestamps and Bid price basis verified'
    : latest?.timestamp_status === 'verified'
      ? 'timestamps verified · chart price basis still unverified'
      : 'data checks not complete';

  const requestStart = () => setMessage('Start blocked: the bars have not been promoted to a clean research dataset, no strategy has passed validation, and no execution service is connected. No order was sent.');
  const requestStop = () => setMessage('No automation is running, so there are no new orders to stop.');

  return <section className="automation-panel panel" aria-labelledby="automation-title">
    <div className="automation-head">
      <div>
        <div className="automation-kicker">AUTOMATION CONTROL</div>
        <h2 id="automation-title">Trading engine</h2>
        <p>This research console does not scan or place orders. MT5 data is collected for validation first.</p>
      </div>
      <span className="automation-status"><i /> NOT READY</span>
    </div>
    <div className="automation-controls">
      <button className="button automation-start" type="button" onClick={requestStart}>▶ <span>Start trading</span></button>
      <button className="button automation-stop" type="button" onClick={requestStop}>■ <span>Stop</span></button>
      <span className="automation-state">Engine stopped · no orders are active</span>
    </div>
    <div className="automation-grid">
      <div className="automation-readiness">
        <strong>Start requirements</strong>
        <div><i className="readiness-pending" /><span>MT5 raw history</span><b>{ingestionStatus === 'checking' ? 'Checking' : savedBars ? `${savedBars} recent bars · ${dataReadiness}` : ingestionStatus === 'available' ? 'No upload received' : 'Unavailable'}</b></div>
        <div><i className="readiness-pending" /><span>Candle strategy</span><b>{baselineReport?.status === 'research_only' ? 'Research result · not approved' : baselineReport?.status === 'insufficient_data' ? `Needs ${baselineReport.minimum_bars} clean bars` : 'Not evaluated'}</b><small>{baselineReport?.message || 'No cleaned M5 data is available yet for the candle baseline.'}</small></div>
        <div><i className="readiness-pending" /><span>Risk and execution safeguards</span><b>Missing</b><small>No risk policy is configured, and no order execution service exists.</small></div>
      </div>
      <div className="automation-trade">
        <strong>Latest decision</strong>
        <div className="automation-no-trade">NO TRADE</div>
        <p>No live analysis has run. No entry, stop, target, size, or trade reason is being reported.</p>
      </div>
    </div>
    {message && <p className="automation-message" role="status">{message}</p>}
    <small className="automation-note">Research mode only. Clicking Start cannot run analysis or place a trade.</small>
  </section>;
}

function SectionPage({ page, ingestionRuns, ingestionStatus, baselineReport }) {
  const detail = pageDetails[page];
  if (!detail) return null;
  const savedBars = ingestionRuns.reduce((total, run) => total + (run.rows_inserted || 0), 0);
  const latestRun = ingestionRuns[0];
  let cards = detail.cards;
  if (page === '#research') {
    cards = [
      detail.cards[0],
      [
        'Market context',
        savedBars ? (latestRun?.timestamp_status === 'verified' ? 'Raw data received · timestamp verified' : 'Raw data received · checks pending') : ingestionStatus === 'checking' ? 'Checking' : 'Unavailable',
        savedBars ? `${savedBars} new bars across recent uploads. ${latestRun?.price_basis_status === 'verified' ? 'MT5 chart mode confirms Bid prices.' : 'MT5 chart mode did not confirm a supported Bid price basis, so the bars remain raw.'}` : 'Collect closed MT5 bars to begin data checks.',
      ],
      detail.cards[2],
    ];
  } else if (page === '#backtests') {
    cards = [
      [
        'Historical data',
        baselineReport?.clean_bars ? `${baselineReport.clean_bars} clean M5 bars` : 'No clean M5 bars',
        baselineReport?.clean_bars ? 'These bars passed OHLC checks, UTC normalization, and Bid chart-mode classification.' : 'New verified Bid candles are promoted during ingestion; the existing raw history is not rewritten.',
      ],
      [
        'Cost scenarios',
        baselineReport?.status === 'research_only' ? '1× · 1.5× · 2× · 3× spread' : 'Waiting for enough clean bars',
        'Spread-only estimates; commission, swaps, slippage, and execution delay are excluded.',
      ],
      [
        'Evaluation state',
        baselineReport?.status === 'research_only' ? 'Exploratory · not approved' : baselineReport?.status === 'insufficient_data' ? 'Insufficient data' : 'Not run',
        baselineReport?.message || 'The baseline runs after at least 150 clean bars are available.',
      ],
    ];
  } else if (page === '#data-quality') {
    cards = [
      [
        'MT5 history',
        savedBars ? `${savedBars} recent raw bars saved` : ingestionStatus === 'checking' ? 'Checking' : 'Not loaded',
        latestRun ? `Latest upload: ${latestRun.symbol_name} ${latestRun.timeframe}. Data is stored raw.` : 'No bars have been ingested.',
      ],
      [
        'Timestamp checks',
        latestRun?.timestamp_status === 'verified' ? 'Verified · UTC' : latestRun ? 'Pending' : 'Not evaluated',
        latestRun?.timestamp_status === 'verified' ? 'MT5 Python API returns bar times in UTC; the ingest now normalizes source epochs accordingly.' : 'Collect with the updated MT5 collector to record the timestamp convention.',
      ],
      detail.cards[2],
    ];
  }
  return <div className="page section-page" id={page.slice(1)}>
    <section className="welcome-row">
      <div><div className="eyebrow"><span className="eyebrow-mark" /> {detail.eyebrow}</div><h1>{detail.title}</h1><p className="subheading">{detail.description}</p></div>
    </section>
    <section className="panel simple-summary">
      {cards.map(([label, value, note]) => <div className="simple-summary-row" key={label}><span>{label}</span><strong>{value}</strong><small>{note}</small></div>)}
    </section>
  </div>;
}

function SettingsPage({ theme, onThemeChange, profileName, onNameChange, profileImage, onImageChange }) {
  return <div className="page section-page" id="settings">
    <section className="welcome-row">
      <div><div className="eyebrow"><span className="eyebrow-mark" /> PERSONALIZE</div><h1>Settings</h1><p className="subheading">Choose how PURIX looks and update your profile.</p></div>
    </section>
    <section className="settings-layout">
      <article className="panel settings-card">
        <div className="settings-card-heading"><span className="settings-card-icon">◐</span><div><h2>Appearance</h2><p>Choose a theme for your workspace.</p></div></div>
        <div className="theme-options" role="group" aria-label="Color theme">
          <button type="button" className={`theme-option ${theme === 'light' ? 'selected' : ''}`} onClick={() => onThemeChange('light')} aria-pressed={theme === 'light'}><span className="theme-preview theme-preview-light">☀</span><span>Light</span></button>
          <button type="button" className={`theme-option ${theme === 'dark' ? 'selected' : ''}`} onClick={() => onThemeChange('dark')} aria-pressed={theme === 'dark'}><span className="theme-preview theme-preview-dark">☾</span><span>Dark</span></button>
        </div>
      </article>
      <article className="panel settings-card">
        <div className="settings-card-heading"><span className="settings-card-icon">♙</span><div><h2>Profile</h2><p>Your profile details are saved in this browser.</p></div></div>
        <div className="profile-editor">
          <div className="profile-photo-large">{profileImage ? <img src={profileImage} alt="Profile" /> : <span>{profileName.trim().slice(0, 1).toUpperCase() || 'P'}</span>}</div>
          <div className="profile-edit-actions"><label className="button button-secondary upload-photo-button">Change photo<input type="file" accept="image/png,image/jpeg,image/webp" onChange={onImageChange} /></label><small>PNG, JPG or WebP · up to 2 MB</small></div>
        </div>
        <label className="profile-name-label" htmlFor="profile-name">Display name</label>
        <input id="profile-name" className="profile-name-input" type="text" maxLength={40} value={profileName} onChange={event => onNameChange(event.target.value)} placeholder="Your name" />
      </article>
    </section>
  </div>;
}

export default function App() {
  const [active, setActive] = useState(() => {
    const currentHash = window.location.hash;
    const knownPages = [...navItems.map(([, , href]) => href), '#settings'];
    return knownPages.includes(currentHash) ? currentHash : '#overview';
  });
  const [mobileOpen, setMobileOpen] = useState(false);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(true);
  const [theme, setTheme] = useState(() => localStorage.getItem('purix-theme') || 'light');
  const [profileName, setProfileName] = useState(() => localStorage.getItem('purix-profile-name') || 'Research workspace');
  const [profileImage, setProfileImage] = useState(() => localStorage.getItem('purix-profile-image') || '');
  const [notificationsOpen, setNotificationsOpen] = useState(false);
  const [profileOpen, setProfileOpen] = useState(false);
  const [apiHealth, setApiHealth] = useState(null);
  const [ingestionRuns, setIngestionRuns] = useState([]);
  const [baselineReport, setBaselineReport] = useState(null);
  const [ingestionStatus, setIngestionStatus] = useState('checking');
  const [apiStatus, setApiStatus] = useState('checking');
  const [marketSymbols, setMarketSymbols] = useState([]);
  const [symbolsStatus, setSymbolsStatus] = useState('checking');
  const [refreshing, setRefreshing] = useState(false);
  const [refreshMessage, setRefreshMessage] = useState('');
  const savedRawBars = ingestionRuns.reduce((total, run) => total + (run.rows_inserted || 0), 0);
  const databaseStatus = apiStatus === 'checking'
    ? 'checking'
    : apiStatus === 'offline'
      ? 'unknown'
      : apiHealth?.db_reachable
        ? 'connected'
        : apiHealth?.data_status === 'not_connected'
          ? 'not_configured'
          : apiHealth?.data_status === 'unavailable'
            ? 'unavailable'
            : 'unknown';

  const refreshDashboardData = useCallback(async (showMessage = false) => {
    setRefreshing(true);
    if (showMessage) setRefreshMessage('');
    const [healthResult, symbolsResult, ingestionResult, baselineResult] = await Promise.allSettled([
      getHealth(), getSymbols(), getIngestionRuns(), getCandleBaseline(),
    ]);
    setBaselineReport(baselineResult.status === 'fulfilled' ? baselineResult.value : null);

    if (healthResult.status === 'fulfilled') {
      setApiHealth(healthResult.value);
      setApiStatus('online');
    } else {
      setApiHealth(null);
      setApiStatus('offline');
    }

    if (symbolsResult.status === 'fulfilled' && symbolsResult.value?.data_status === 'real') {
      const symbols = symbolsResult.value.symbols || [];
      setMarketSymbols(symbols);
      setSymbolsStatus(symbols.length ? 'available' : 'empty');
    } else {
      setMarketSymbols([]);
      setSymbolsStatus(symbolsResult.status === 'fulfilled' ? symbolsResult.value?.data_status || 'unavailable' : 'unavailable');
    }

    if (ingestionResult.status === 'fulfilled' && ingestionResult.value?.data_status === 'real') {
      setIngestionRuns(ingestionResult.value.runs || []);
      setIngestionStatus('available');
    } else {
      setIngestionRuns([]);
      setIngestionStatus(ingestionResult.status === 'rejected' ? 'unavailable' : ingestionResult.value?.data_status || 'unavailable');
    }

    if (showMessage) {
      if (
        healthResult.status !== 'fulfilled'
        || !healthResult.value?.db_reachable
        || symbolsResult.status !== 'fulfilled'
      ) {
        setRefreshMessage('Sorry, something went wrong. Please try again.');
      }
    }
    setRefreshing(false);
  }, []);

  useEffect(() => {
    refreshDashboardData();
  }, [refreshDashboardData]);

  const changeTheme = (nextTheme) => {
    setTheme(nextTheme);
    localStorage.setItem('purix-theme', nextTheme);
  };

  const changeProfileName = (nextName) => {
    setProfileName(nextName);
    localStorage.setItem('purix-profile-name', nextName);
  };

  const changeProfileImage = (event) => {
    const file = event.target.files?.[0];
    if (!file) return;
    if (!['image/png', 'image/jpeg', 'image/webp'].includes(file.type) || file.size > 2 * 1024 * 1024) {
      event.target.value = '';
      return;
    }
    const reader = new FileReader();
    reader.onload = () => {
      const imageData = String(reader.result || '');
      setProfileImage(imageData);
      localStorage.setItem('purix-profile-image', imageData);
    };
    reader.readAsDataURL(file);
    event.target.value = '';
  };

  const handleNav = (href) => {
    setActive(href);
    setMobileOpen(false);
  };

  return <div className={`app-shell theme-${theme} ${sidebarCollapsed ? 'sidebar-collapsed' : ''}`}>
    <aside className={`sidebar ${mobileOpen ? 'sidebar-open' : ''}`}>
      <a className="brand" href="#overview" onClick={() => handleNav('#overview')}>
        <BrandMark />
      </a>
      <button className="sidebar-collapse" type="button" onClick={() => setSidebarCollapsed(value => !value)} aria-label={sidebarCollapsed ? 'Expand side menu' : 'Compact side menu'} title={sidebarCollapsed ? 'Expand menu' : 'Compact menu'}>{sidebarCollapsed ? '›' : '‹'}</button>

      <div className="workspace-tag">WORKSPACE</div>
      <nav className="main-nav" aria-label="Main navigation">
        {navItems.map(([label, icon, href]) => <a key={href} title={label} className={`nav-item ${active === href ? 'active' : ''}`} href={href} onClick={() => handleNav(href)}>
          <Icon>{icon}</Icon><span>{label}</span>{label === 'Data quality' && <i className="nav-alert" />}
        </a>)}
      </nav>

      <div className="sidebar-bottom">
        <a className={`nav-item settings-link ${active === '#settings' ? 'active' : ''}`} title="Settings" href="#settings" onClick={() => handleNav('#settings')}><Icon>⚙</Icon><span>Settings</span></a>
        <div className="profile-row"><div className="profile-avatar">{profileImage ? <img src={profileImage} alt="" /> : profileName.trim().slice(0, 1).toUpperCase() || 'P'}</div><div><strong>{profileName || 'Your profile'}</strong><small>Research session</small></div><span className="more">···</span></div>
      </div>
    </aside>

    <main className="main-area">
      <header className="topbar">
        <button className="mobile-menu" aria-label="Open navigation" onClick={() => setMobileOpen(value => !value)}>☰</button>
        <div className="breadcrumbs"><span>Workspace</span><b>/</b><strong>{active === '#overview' ? 'Overview' : pageDetails[active]?.title || 'Settings'}</strong></div>
        <div className="header-actions">
          <div className="header-popover-wrap">
            <button className={`header-action-button notification-button ${notificationsOpen ? 'is-open' : ''}`} type="button" aria-label="Notifications" aria-expanded={notificationsOpen} onClick={() => { setNotificationsOpen(value => !value); setProfileOpen(false); }}><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M18 9a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9M10 21h4" /></svg></button>
            {notificationsOpen && <div className="header-popover notification-popover"><strong>Notifications</strong><p className="notification-empty"><span>✓</span>You’re all caught up.</p><small>Alerts will appear here when a notification source is connected.</small></div>}
          </div>
          <div className="header-popover-wrap">
            <button className={`header-profile-button ${profileOpen ? 'is-open' : ''}`} type="button" aria-label="Open profile menu" aria-expanded={profileOpen} onClick={() => { setProfileOpen(value => !value); setNotificationsOpen(false); }}><span className="header-avatar">{profileImage ? <img src={profileImage} alt="" /> : profileName.trim().slice(0, 1).toUpperCase() || 'P'}</span><span className="header-profile-name">{profileName || 'Your profile'}</span><span className="profile-caret">⌄</span></button>
            {profileOpen && <div className="header-popover profile-popover"><strong>{profileName || 'Your profile'}</strong><small>Research workspace</small><button type="button" onClick={() => { handleNav('#settings'); setProfileOpen(false); }}>Profile &amp; settings <span>→</span></button></div>}
          </div>
        </div>
      </header>

      <div className={`page overview-page ${active !== '#overview' ? 'page-hidden' : ''}`} id="overview">
        <section className="welcome-row">
          <div>
            <div className="eyebrow"><span className="eyebrow-mark" /> RESEARCH CONSOLE <span className="eyebrow-sep">/</span> DEC 04, 2026</div>
            <h1>Market overview</h1>
            <p className="subheading">A clear view of market data, tested ideas, and system health.</p>
          </div>
          <div className="refresh-control">
            <button className="button button-secondary" type="button" onClick={() => refreshDashboardData(true)} disabled={refreshing} title="Recheck backend, database, and saved symbols">
              <span className={refreshing ? 'refresh-spinner' : ''}>↻</span> {refreshing ? 'Refreshing…' : 'Refresh data'}
            </button>
            {refreshMessage && <span className="refresh-message" role="status">{refreshMessage}</span>}
          </div>
        </section>

        <AutomationControl ingestionRuns={ingestionRuns} ingestionStatus={ingestionStatus} baselineReport={baselineReport} />

        <section className="decision-banner" aria-label="Current research decision">
          <div className="decision-symbol">—</div>
          <div className="decision-copy"><div className="decision-label">CURRENT RESEARCH DECISION</div><strong>NO TRADE</strong><p>No validated market data or approved signal is available.</p></div>
          <div className="decision-meta"><span className="neutral-badge"><i /> FLAT</span><small>Default state</small></div>
        </section>

        <section className="metrics-grid" aria-label="Performance summary">
          <MetricCard label="Simulated P&L" value="—" detail="No backtest results recorded" icon="↗" />
          <MetricCard label="P&L in KES" value="—" detail="FX conversion source unavailable" icon="KSh" />
          <MetricCard label="Account currency" value="—" detail="No account data connected" icon="¤" />
          <MetricCard label="Open positions" value="—" detail="Position feed not connected" icon="⌁" tone="cyan" />
        </section>

        <section className="main-grid">
          <article className="panel chart-panel" id="research">
            <div className="panel-heading">
              <div><div className="panel-title-row"><h2>Market analysis</h2></div><p>Price action and research signals</p></div>
              <div className="chart-controls"><button className="symbol-select" type="button" disabled>EUR / USD <span>⌄</span></button><div className="time-select"><button className="selected" type="button">M5</button><button type="button">M15</button><button type="button">H1</button></div></div>
            </div>
            <EmptyChart savedBars={savedRawBars} latestRun={ingestionRuns[0]} />
            <div className="chart-footer"><span><i className="legend-dot blue" /> Price</span><span><i className="legend-dot cyan" /> Research markers</span><small>{savedRawBars ? 'Chart unavailable until supported price basis and clean bars are available' : 'Chart data unavailable until connected'}</small></div>
          </article>

          <article className="panel watch-panel">
            <div className="panel-heading"><div><h2>Market watch</h2><p>Configured research instruments</p></div><button className="text-button" type="button" disabled>View all <span>→</span></button></div>
            <div className="market-table-head"><span>INSTRUMENT</span><span className="align-right">BID / ASK</span></div>
            <div className="market-list">{marketSymbols.length ? marketSymbols.map(symbol => {
              const name = typeof symbol === 'string' ? symbol : symbol.canonical_name;
              return <div className="market-row" key={name}>
                <div className="market-instrument"><div className="pair-icon">{name?.slice(0, 3) || '—'}</div><div><strong>{name || 'Unnamed symbol'}</strong><small>{typeof symbol === 'string' ? 'Research instrument' : symbol.broker_symbol || 'MT5 instrument'}</small></div></div>
                <div className="market-price"><strong>— / —</strong><small>{savedRawBars ? (ingestionRuns[0]?.timestamp_status === 'verified' ? (ingestionRuns[0]?.price_basis_status === 'verified' ? 'Time and Bid basis verified · raw data' : 'Time verified · raw price basis pending') : 'Raw only · checks pending') : 'Bars unavailable'}</small></div>
              </div>;
            }) : <div className="market-empty"><strong>No market symbols available</strong><span>{apiStatus === 'offline' ? 'FastAPI is not reachable.' : !apiHealth?.db_reachable ? 'The database is not connected.' : symbolsStatus === 'empty' ? 'The database is connected, but no symbols have been added yet.' : symbolsStatus === 'not_connected' ? 'The API has no database session.' : symbolsStatus === 'unavailable' ? 'The database is connected, but symbol data could not be loaded.' : 'Checking symbol data…'}</span></div>}</div>
            <div className="panel-footnote"><span className={`status-dot ${apiStatus === 'online' && apiHealth?.db_reachable ? 'green' : 'amber'}`} /> {apiStatus === 'offline' ? 'Research API unavailable' : apiHealth?.db_reachable ? 'Research data service connected' : 'No database-backed market data'}</div>
          </article>
        </section>

        <section className="lower-grid">
          <article className="panel positions-panel">
            <div className="panel-heading"><div><h2>Position monitor</h2><p>Observed account positions</p></div></div>
            <div className="empty-state compact-empty"><div className="empty-state-icon">⌁</div><div><strong>Position status unavailable</strong><p>No account-position feed is connected. This screen cannot confirm whether an external trade is open.</p></div></div>
          </article>
          <article className="panel health-panel" id="data-quality">
            <div className="panel-heading"><div><h2>System health</h2><p>Research pipeline status</p></div><span className={`status-text ${databaseStatus === 'connected' ? 'status-api-online' : databaseStatus === 'not_configured' || databaseStatus === 'unavailable' ? 'status-api-warning' : ''}`}><i /> {databaseStatus === 'checking' ? 'CHECKING API' : apiStatus === 'offline' ? 'API UNAVAILABLE' : databaseStatus === 'connected' ? 'API ONLINE · DATABASE CONNECTED' : databaseStatus === 'not_configured' ? 'API ONLINE · DATABASE NOT CONFIGURED ON THIS DEPLOYMENT' : databaseStatus === 'unavailable' ? 'API ONLINE · DATABASE CONNECTION FAILED' : 'API ONLINE · DATABASE STATUS UNKNOWN'}</span></div>
            <div className="health-list">
              <div><span><i className="health-icon">◌</i> FastAPI service</span><b className={apiStatus === 'online' ? 'state-connected' : 'state-off'}>{apiStatus === 'checking' ? 'Checking' : apiStatus === 'online' ? 'Online' : 'Unavailable'}</b></div>
              <div><span><i className="health-icon">◉</i> Database</span><b className={databaseStatus === 'connected' ? 'state-connected' : databaseStatus === 'unavailable' ? 'state-off' : 'state-pending'}>{databaseStatus === 'checking' ? 'Checking' : databaseStatus === 'connected' ? 'Connected' : databaseStatus === 'not_configured' ? 'Not configured on this deployment' : databaseStatus === 'unavailable' ? 'Connection failed' : 'Status unknown'}</b></div>
              <div><span><i className="health-icon">◌</i> MT5 demo data</span><b className={ingestionRuns.length ? 'state-connected' : 'state-pending'}>{ingestionStatus === 'checking' ? 'Checking' : ingestionRuns.length ? 'Received' : ingestionStatus === 'available' ? 'No upload received' : 'Unavailable'}</b></div>
              <div><span><i className="health-icon">▤</i> Raw market history</span><b className={ingestionRuns.length ? 'state-connected' : 'state-pending'}>{ingestionRuns.length ? `${savedRawBars} recent bars saved` : 'Not loaded'}</b></div>
              <div><span><i className="health-icon">◉</i> Validation</span><b className="state-pending">{baselineReport?.status === 'research_only' ? 'Exploratory result · not approved' : baselineReport?.status === 'insufficient_data' ? 'Insufficient clean bars' : 'Not run'}</b></div>
            </div>
            {ingestionRuns.length > 0 && <div className="panel-footnote"><span className="status-dot amber" /> Latest {ingestionRuns.length} MT5 upload{ingestionRuns.length === 1 ? '' : 's'} · timestamps are normalized as UTC; chart use depends on verified price basis and clean bars</div>}
          </article>
        </section>

        <section className="lower-grid second-row">
          <article className="panel results-panel" id="backtests">
            <div className="panel-heading"><div><h2>Latest candle baseline</h2><p>Chronological holdout · research only</p></div><a className="text-button" href="#experiments" onClick={() => handleNav('#experiments')}>Experiment registry <span>→</span></a></div>
            {baselineReport?.status === 'research_only' ? <div className="baseline-report"><div className="baseline-report-head"><strong>Candle baseline · exploratory only</strong><span>{baselineReport.symbol} · {baselineReport.timeframe} · {baselineReport.holdout_bars} holdout bars</span></div><p>{baselineReport.rule}</p><div className="baseline-scenarios">{Object.entries(baselineReport.scenarios).map(([scenario, metrics]) => <div key={scenario}><strong>{scenario.replace('_spread', ' spread')}</strong><b>{metrics.compounded_return_pct}%</b><small>{metrics.trade_count} trades · DD {metrics.max_drawdown_pct}% · PF {metrics.profit_factor ?? 'n/a'}</small></div>)}</div><small className="baseline-caveat">{baselineReport.message} {baselineReport.cost_basis}</small></div> : <div className="empty-state results-empty"><div className="empty-state-icon">▤</div><div><strong>{baselineReport?.message || 'Waiting for clean M5 candles'}</strong><p>At least 150 clean bars are needed. The result is exploratory only and cannot approve trading.</p></div></div>}
          </article>
          <article className="panel currency-panel" id="settings">
            <div className="panel-heading"><div><h2>Currency display</h2><p>Conversion requires a recorded FX rate</p></div><span className="currency-icon">¤</span></div>
            <div className="currency-chips"><span>USD</span><span>EUR</span><span>GBP</span><span>JPY</span><span className="kes-chip">KES</span></div>
            <div className="conversion-note"><span>↔</span><p><strong>Conversion unavailable</strong><br/>No exchange-rate source is connected. Amounts will not be estimated.</p></div>
          </article>
        </section>

        <section className="experiment-strip panel" id="experiments">
          <div className="experiment-strip-copy"><span className="experiment-icon">◉</span><div><h2>Experiment registry</h2><p>Every hypothesis should be logged before it is tested.</p></div></div>
          <div className="experiment-strip-state"><strong>No experiments recorded</strong><small>Registry is not connected</small></div>
        </section>

        <footer className="page-footer"><span><BrandMark /></span><span>Research workspace</span><span>v0.1 · Preview</span></footer>
      </div>
      {active === '#settings' ? <SettingsPage theme={theme} onThemeChange={changeTheme} profileName={profileName} onNameChange={changeProfileName} profileImage={profileImage} onImageChange={changeProfileImage} /> : active !== '#overview' && <SectionPage page={active} ingestionRuns={ingestionRuns} ingestionStatus={ingestionStatus} baselineReport={baselineReport} />}
    </main>
  </div>;
}
