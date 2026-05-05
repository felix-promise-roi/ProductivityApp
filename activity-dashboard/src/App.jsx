import { useState, useEffect, useCallback, useMemo } from 'react'
import {
  PieChart, Pie, Cell, Label,
  BarChart, Bar, XAxis, YAxis, CartesianGrid,
  Tooltip as RechartsTip, Legend,
  ResponsiveContainer,
} from 'recharts'

const API_BASE = 'http://localhost:8765'
const API_URL  = `${API_BASE}/api/activity`
const POLL_MS  = 5_000

const PALETTE = [
  '#6366f1', '#f59e0b', '#10b981', '#3b82f6',
  '#ef4444', '#8b5cf6', '#ec4899', '#14b8a6',
  '#f97316', '#84cc16', '#06b6d4', '#a78bfa',
]
const _cc = {}; let _ci = 0
function appColor(n) { if (!_cc[n]) _cc[n] = PALETTE[_ci++ % PALETTE.length]; return _cc[n] }

// ── Utilities ──────────────────────────────────────────────────────────────────

const TODAY = new Date().toISOString().slice(0, 10)

function fmtDur(raw) {
  const s = Math.round(parseFloat(raw) || 0)
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), r = s % 60
  if (h) return `${h}h ${m}m`
  if (m) return `${m}m ${r}s`
  return `${r}s`
}

function fmtDate(dateStr) {
  if (dateStr === TODAY) return 'Today'
  return new Date(dateStr + 'T12:00:00').toLocaleDateString(undefined, {
    weekday: 'long', month: 'long', day: 'numeric',
  })
}

function fmtSessionRange(session) {
  const first  = session.rows[0]
  const last   = session.rows[session.rows.length - 1]
  const startMs = new Date(first.timestamp).getTime()
  const endMs   = new Date(last.timestamp).getTime() + (parseFloat(last.duration_seconds) || 0) * 1000
  const fmt = ms => new Date(ms).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })
  return `${fmt(startMs)} – ${fmt(endMs)}`
}

function fmtSessionTotal(session) {
  const total = session.rows.reduce((s, r) => s + (parseFloat(r.duration_seconds) || 0), 0)
  return fmtDur(total)
}

function hostname(url) {
  try { return new URL(url).hostname.replace(/^www\./, '') } catch { return url }
}

function tabName(windowTitle) {
  // Strip common browser suffixes to reveal just the page/tab name
  return (windowTitle || '')
    .replace(/ [-–] (Google Chrome|Chromium|Brave Browser|Brave|Safari|Firefox|Mozilla Firefox|Microsoft Edge|Arc)$/i, '')
    .trim()
}

// ── Calendar component ─────────────────────────────────────────────────────────

const WEEKDAYS = ['Su', 'Mo', 'Tu', 'We', 'Th', 'Fr', 'Sa']
const MONTHS   = ['January','February','March','April','May','June',
                  'July','August','September','October','November','December']

function CalendarPicker({ selected, onSelect, availableDates, viewYear, viewMonth, setViewYear, setViewMonth }) {
  const prevMonth = () => {
    if (viewMonth === 0) { setViewMonth(11); setViewYear(y => y - 1) }
    else setViewMonth(m => m - 1)
  }
  const nextMonth = () => {
    if (viewMonth === 11) { setViewMonth(0); setViewYear(y => y + 1) }
    else setViewMonth(m => m + 1)
  }

  const firstDow    = new Date(viewYear, viewMonth, 1).getDay()
  const daysInMonth = new Date(viewYear, viewMonth + 1, 0).getDate()

  // Blank cells for leading offset + one cell per day
  const cells = [
    ...Array(firstDow).fill(null),
    ...Array.from({ length: daysInMonth }, (_, i) => {
      const d = i + 1
      return `${viewYear}-${String(viewMonth + 1).padStart(2, '0')}-${String(d).padStart(2, '0')}`
    }),
  ]

  const jumpToToday = () => {
    onSelect(TODAY)
    setViewYear(parseInt(TODAY.slice(0, 4)))
    setViewMonth(parseInt(TODAY.slice(5, 7)) - 1)
  }

  return (
    <div style={s.cal}>
      {/* Month navigation */}
      <div style={s.calNav}>
        <button style={s.calNavBtn} onClick={prevMonth}>‹</button>
        <span style={s.calMonthLabel}>{MONTHS[viewMonth]} {viewYear}</span>
        <button style={s.calNavBtn} onClick={nextMonth}>›</button>
      </div>

      {/* Day-of-week headers */}
      <div style={s.calGrid}>
        {WEEKDAYS.map(d => <div key={d} style={s.calDow}>{d}</div>)}

        {/* Day cells */}
        {cells.map((date, i) => {
          if (!date) return <div key={`_${i}`} />
          const isToday    = date === TODAY
          const isSelected = date === selected
          const hasData    = availableDates.has(date)
          const isFuture   = date > TODAY
          const isClickable = hasData && !isFuture

          return (
            <div
              key={date}
              onClick={() => isClickable && onSelect(date)}
              title={hasData ? `${date} — has data` : date}
              style={{
                ...s.calDay,
                ...(isToday    ? s.calToday    : {}),
                ...(isSelected ? s.calSelected : {}),
                ...(isFuture   ? s.calFuture   : {}),
                ...(!hasData && !isFuture ? s.calEmpty : {}),
                cursor: isClickable ? 'pointer' : 'default',
              }}
            >
              {parseInt(date.slice(8))}
              {/* Data dot — show when day has data and isn't selected */}
              {hasData && !isSelected && <span style={s.calDot} />}
            </div>
          )
        })}
      </div>

      {/* Jump to today */}
      {selected !== TODAY && (
        <button style={s.todayBtn} onClick={jumpToToday}>
          ↩ Jump to Today
        </button>
      )}
    </div>
  )
}

// ── Sub-components ─────────────────────────────────────────────────────────────

function StatCard({ label, value, accent }) {
  return (
    <div style={s.statCard}>
      <div style={{ ...s.statValue, color: accent || '#f1f5f9' }}>{value}</div>
      <div style={s.statLabel}>{label}</div>
    </div>
  )
}

function SectionTitle({ children }) {
  return <h2 style={s.sectionTitle}>{children}</h2>
}

// ── Data hooks ─────────────────────────────────────────────────────────────────

function useActivityData() {
  const [rows, setRows]             = useState([])
  const [error, setError]           = useState(null)
  const [loading, setLoading]       = useState(true)
  const [lastUpdate, setLastUpdate] = useState(null)

  const load = useCallback(async () => {
    try {
      const res  = await window.fetch(API_URL)
      if (!res.ok) throw new Error(`HTTP ${res.status}`)
      const data = await res.json()
      setRows(data)
      setError(null)
      setLastUpdate(new Date())
    } catch {
      setError('Cannot reach server.py — is it running on :8765?')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    load()
    const id = setInterval(load, POLL_MS)
    return () => clearInterval(id)
  }, [load])

  return { rows, error, loading, lastUpdate, refetch: load }
}

function useMonitorControl() {
  const [status, setStatus] = useState({ running: false })
  const [busy, setBusy]     = useState(false)

  const checkStatus = useCallback(async () => {
    try {
      const res  = await window.fetch(`${API_BASE}/api/status`)
      const data = await res.json()
      setStatus(data)
    } catch {
      setStatus({ running: false, error: 'server offline' })
    }
  }, [])

  useEffect(() => {
    checkStatus()
    const id = setInterval(checkStatus, 2000)
    return () => clearInterval(id)
  }, [checkStatus])

  const start = async () => {
    setBusy(true)
    await window.fetch(`${API_BASE}/api/start`, { method: 'POST' })
    await checkStatus()
    setBusy(false)
  }

  const stop = async () => {
    setBusy(true)
    await window.fetch(`${API_BASE}/api/stop`, { method: 'POST' })
    await checkStatus()
    setBusy(false)
  }

  return { status, busy, start, stop }
}

// ── Stats derivation ───────────────────────────────────────────────────────────

function deriveStats(rows) {
  if (!rows.length) return null

  const appMap = {}
  const urlMap = {}
  let switches = 0

  rows.forEach((r, i) => {
    const dur = parseFloat(r.duration_seconds) || 0
    appMap[r.app_name] = (appMap[r.app_name] || 0) + dur

    if (r.url) {
      const e = urlMap[r.url] ?? { url: r.url, visits: 0, totalSec: 0, title: '' }
      e.visits += 1
      e.totalSec += dur
      if (r.window_title) e.title = r.window_title   // keep most-recent title
      urlMap[r.url] = e
    }
    if (i > 0 && rows[i - 1].app_name !== r.app_name) switches++
  })

  const appData  = Object.entries(appMap).map(([name, sec]) => ({ name, sec })).sort((a, b) => b.sec - a.sec)
  const urlData  = Object.values(urlMap).sort((a, b) => b.totalSec - a.totalSec)
  const totalSec = appData.reduce((s, a) => s + a.sec, 0)

  // Count distinct monitoring runs (each Start → Stop cycle has a unique session_id)
  const uniqueSessions     = new Set(rows.map(r => r.session_id).filter(Boolean))
  const monitoringSessions = uniqueSessions.size || (rows.length > 0 ? 1 : 0)

  const buckets = {}
  rows.forEach(r => {
    const ts  = new Date(r.timestamp)
    const key = new Date(ts.getFullYear(), ts.getMonth(), ts.getDate(),
                         ts.getHours(), Math.floor(ts.getMinutes() / 15) * 15).toISOString()
    buckets[key] = (buckets[key] || 0) + (parseFloat(r.duration_seconds) || 0)
  })
  const timeline = Object.entries(buckets).sort(([a], [b]) => a.localeCompare(b))
    .map(([ts, sec]) => ({
      label: new Date(ts).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
      sec,
    }))

  return { totalSec, appData, urlData, switches, monitoringSessions, appsCount: appData.length, topApp: appData[0]?.name ?? '—', topAppSec: appData[0]?.sec ?? 0, timeline }
}

// ── App ────────────────────────────────────────────────────────────────────────

export default function App() {
  const { rows, error, loading, lastUpdate, refetch } = useActivityData()
  const { status: monStatus, busy, start, stop }      = useMonitorControl()

  // Reset (clear) all rows for the selected day
  const [confirmReset, setConfirmReset] = useState(false)

  const resetDay = async () => {
    await window.fetch(`${API_BASE}/api/clear?date=${selectedDate}`, { method: 'POST' })
    setConfirmReset(false)
    refetch()
  }

  // Calendar view state (lifted so prev/next day can sync it)
  const [selectedDate, setSelectedDate] = useState(TODAY)
  const [calYear,  setCalYear]  = useState(() => parseInt(TODAY.slice(0, 4)))
  const [calMonth, setCalMonth] = useState(() => parseInt(TODAY.slice(5, 7)) - 1)

  // Sync calendar view whenever selectedDate is set externally
  const selectDate = (d) => {
    setSelectedDate(d)
    setCalYear(parseInt(d.slice(0, 4)))
    setCalMonth(parseInt(d.slice(5, 7)) - 1)
  }

  // All dates that have any data (for calendar dots)
  const availableDates = useMemo(() => {
    const set = new Set()
    rows.forEach(r => set.add(r.timestamp.slice(0, 10)))
    return set
  }, [rows])

  // Rows filtered to the selected day
  const filteredRows = useMemo(() =>
    rows.filter(r => r.timestamp.slice(0, 10) === selectedDate),
  [rows, selectedDate])

  // Group day's rows into distinct monitoring sessions by session_id
  const sessions = useMemo(() => {
    const map = {}
    filteredRows.forEach(r => {
      const sid = r.session_id || '__legacy__'
      if (!map[sid]) map[sid] = { id: sid, rows: [] }
      map[sid].rows.push(r)
    })
    return Object.values(map).sort((a, b) =>
      a.rows[0].timestamp.localeCompare(b.rows[0].timestamp)
    )
  }, [filteredRows])

  // Which session tab is active — null means "All"
  const [selectedSession, setSelectedSession] = useState(null)

  // Reset session tab when the date changes
  useEffect(() => setSelectedSession(null), [selectedDate])

  // Rows scoped to the active session tab
  const sessionRows = useMemo(() => {
    if (!selectedSession) return filteredRows
    return filteredRows.filter(r => (r.session_id || '__legacy__') === selectedSession)
  }, [filteredRows, selectedSession])

  const stats  = useMemo(() => deriveStats(sessionRows), [sessionRows])
  const recent = useMemo(() => [...sessionRows].reverse().slice(0, 20), [sessionRows])

  if (loading) return <div style={s.centerMsg}>Loading…</div>

  return (
    <div style={s.app}>

      {/* ── Header ── */}
      <header style={s.header}>
        <div style={s.headerTitle}>
          <span style={{ fontSize: 20 }}>📊</span>
          Activity Monitor
        </div>
        <div style={s.headerRight}>
          <span style={{ ...s.statusDot, background: monStatus.running ? '#10b981' : '#475569', boxShadow: monStatus.running ? '0 0 8px #10b981aa' : 'none' }} />
          <span style={{ ...s.lastUpdateTxt, color: monStatus.running ? '#10b981' : '#475569' }}>
            {monStatus.running ? 'Monitoring' : 'Stopped'}
          </span>
          {monStatus.running
            ? <button style={s.stopBtn}  onClick={stop}  disabled={busy}>{busy ? '…' : '■ Stop'}</button>
            : <button style={s.startBtn} onClick={start} disabled={busy}>{busy ? '…' : '▶ Start Session'}</button>
          }
          {error
            ? <span style={s.errorBadge}>{error}</span>
            : lastUpdate && <span style={s.lastUpdateTxt}>data {lastUpdate.toLocaleTimeString()}</span>
          }
          <button style={s.refreshBtn} onClick={refetch}>↻</button>
        </div>
      </header>

      {/* ── Body: sidebar + content ── */}
      <div style={s.body}>

        {/* ── Sidebar ── */}
        <aside style={s.sidebar}>
          <div style={s.sidebarLabel}>HISTORY</div>
          <CalendarPicker
            selected={selectedDate}
            onSelect={selectDate}
            availableDates={availableDates}
            viewYear={calYear}   setViewYear={setCalYear}
            viewMonth={calMonth} setViewMonth={setCalMonth}
          />

          {/* Tracked days summary */}
          {availableDates.size > 0 && (
            <div style={s.calFooter}>
              {availableDates.size} day{availableDates.size !== 1 ? 's' : ''} tracked
            </div>
          )}
        </aside>

        {/* ── Main content ── */}
        <main style={s.main}>

          {/* Date heading */}
          <div style={s.dateHeading}>
            <span style={s.dateTitle}>{fmtDate(selectedDate)}</span>
            {selectedDate !== TODAY && (
              <button style={s.todayChip} onClick={() => selectDate(TODAY)}>
                ↩ Today
              </button>
            )}

            {/* Reset — only show when the day has data */}
            {stats && (
              confirmReset ? (
                <span style={s.confirmRow}>
                  <span style={s.confirmText}>Clear all data for this day?</span>
                  <button style={s.confirmYes} onClick={resetDay}>Yes, clear it</button>
                  <button style={s.confirmNo}  onClick={() => setConfirmReset(false)}>Cancel</button>
                </span>
              ) : (
                <button style={s.resetBtn} onClick={() => setConfirmReset(true)}>
                  🗑 Reset Day
                </button>
              )
            )}
          </div>

          {/* Session tabs — only shown when day has 2+ distinct sessions */}
          {sessions.length > 1 && (
            <div style={s.sessionBar}>
              <button
                style={selectedSession === null ? s.sessionTabActive : s.sessionTab}
                onClick={() => setSelectedSession(null)}
              >
                All Sessions
                <span style={s.sessionTabMeta}>{fmtDur(filteredRows.reduce((t, r) => t + (parseFloat(r.duration_seconds) || 0), 0))}</span>
              </button>

              {sessions.map((session, i) => {
                const isActive = session.id === selectedSession
                return (
                  <button
                    key={session.id}
                    style={isActive ? s.sessionTabActive : s.sessionTab}
                    onClick={() => setSelectedSession(session.id)}
                  >
                    <span>Session {i + 1}</span>
                    <span style={s.sessionTabMeta}>{fmtSessionRange(session)}</span>
                    <span style={{ ...s.sessionTabMeta, color: isActive ? '#c7d2fe' : '#6366f1' }}>
                      {fmtSessionTotal(session)}
                    </span>
                  </button>
                )
              })}
            </div>
          )}

          {/* No data for this day */}
          {!stats ? (
            <div style={s.emptyDay}>
              <div style={{ fontSize: 36, marginBottom: 12 }}>📭</div>
              {rows.length === 0
                ? <><p>No activity recorded yet.</p><p style={{ marginTop: 8, color: '#475569', fontSize: 13 }}>Press ▶ Start to begin tracking.</p></>
                : <p>No activity recorded for {fmtDate(selectedDate)}.</p>
              }
            </div>
          ) : (
            <>
              {/* Stats row */}
              <section style={s.statsRow}>
                <StatCard label="Total Tracked"    value={fmtDur(stats.totalSec)} accent="#6366f1" />
                <StatCard label="Sessions"         value={stats.monitoringSessions} accent={stats.monitoringSessions > 1 ? '#f59e0b' : undefined} />
                <StatCard label="App Switches"     value={stats.switches.toLocaleString()} />
                <StatCard label="Apps Used"        value={stats.appsCount} />
                <StatCard label="Top App"          value={stats.topApp} accent={appColor(stats.topApp)} />
                <StatCard label="URLs Visited"     value={stats.urlData.length} />
              </section>

              {/* Charts */}
              <section style={s.twoCol}>
                {/* Donut */}
                <div style={s.card}>
                  <SectionTitle>Time per App</SectionTitle>
                  <ResponsiveContainer width="100%" height={260}>
                    <PieChart>
                      <Pie data={stats.appData} dataKey="sec" nameKey="name"
                           cx="50%" cy="50%" innerRadius={70} outerRadius={110}
                           paddingAngle={2} strokeWidth={0}>
                        {stats.appData.map(e => <Cell key={e.name} fill={appColor(e.name)} />)}
                        <Label content={({ viewBox: { cx, cy } }) => (
                          <g>
                            <text x={cx} y={cy - 10} textAnchor="middle" fill="#f1f5f9" fontSize={21} fontWeight={700}>{fmtDur(stats.totalSec)}</text>
                            <text x={cx} y={cy + 14} textAnchor="middle" fill="#64748b" fontSize={12}>total tracked</text>
                          </g>
                        )} />
                      </Pie>
                      <RechartsTip formatter={(v, n) => [fmtDur(v), n]} contentStyle={s.tip} itemStyle={{ color: '#cbd5e1' }} />
                      <Legend formatter={v => <span style={{ color: '#94a3b8', fontSize: 12 }}>{v}</span>} />
                    </PieChart>
                  </ResponsiveContainer>
                </div>

                {/* Horizontal bar */}
                <div style={s.card}>
                  <SectionTitle>Top Apps by Duration</SectionTitle>
                  <ResponsiveContainer width="100%" height={260}>
                    <BarChart data={stats.appData.slice(0, 8)} layout="vertical"
                              margin={{ left: 0, right: 32, top: 4, bottom: 4 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" horizontal={false} />
                      <XAxis type="number" tickFormatter={fmtDur} tick={{ fill: '#64748b', fontSize: 11 }} axisLine={{ stroke: '#334155' }} tickLine={false} />
                      <YAxis type="category" dataKey="name" width={120} tick={{ fill: '#cbd5e1', fontSize: 12 }} axisLine={false} tickLine={false} />
                      <RechartsTip formatter={v => [fmtDur(v), 'Duration']} contentStyle={s.tip} itemStyle={{ color: '#cbd5e1' }} />
                      <Bar dataKey="sec" radius={[0, 5, 5, 0]}>
                        {stats.appData.slice(0, 8).map(e => <Cell key={e.name} fill={appColor(e.name)} />)}
                      </Bar>
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </section>

              {/* Timeline */}
              {stats.timeline.length > 1 && (
                <div style={s.card}>
                  <SectionTitle>Activity Timeline (15-min buckets)</SectionTitle>
                  <ResponsiveContainer width="100%" height={130}>
                    <BarChart data={stats.timeline} margin={{ left: 0, right: 16, top: 4, bottom: 4 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" vertical={false} />
                      <XAxis dataKey="label" tick={{ fill: '#64748b', fontSize: 10 }} axisLine={{ stroke: '#334155' }} tickLine={false} interval="preserveStartEnd" />
                      <YAxis tickFormatter={fmtDur} tick={{ fill: '#64748b', fontSize: 10 }} axisLine={false} tickLine={false} width={52} />
                      <RechartsTip formatter={v => [fmtDur(v), 'Active time']} contentStyle={s.tip} itemStyle={{ color: '#cbd5e1' }} />
                      <Bar dataKey="sec" fill="#6366f1" radius={[3, 3, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              )}

              {/* Tables */}
              <section style={s.twoCol}>
                {/* URLs */}
                <div style={s.card}>
                  <SectionTitle>Browser URLs ({stats.urlData.length})</SectionTitle>
                  {stats.urlData.length === 0
                    ? <p style={s.empty}>No browser URLs for this day.</p>
                    : (
                      <table style={s.table}>
                        <thead><tr>
                          <th style={s.th}>Tab Name</th>
                          <th style={s.th}>URL</th>
                          <th style={{ ...s.th, ...s.thR }}>Visits</th>
                          <th style={{ ...s.th, ...s.thR }}>Time</th>
                        </tr></thead>
                        <tbody>
                          {stats.urlData.map(u => (
                            <tr key={u.url} style={s.tr}>
                              <td style={{ ...s.td, maxWidth: 200 }} title={u.title}>
                                <span style={s.tabName}>{tabName(u.title) || '—'}</span>
                              </td>
                              <td style={{ ...s.td, maxWidth: 200 }}>
                                <a href={u.url} target="_blank" rel="noreferrer" style={s.urlLink} title={u.url}>
                                  {hostname(u.url)}
                                </a>
                                <span style={s.urlPath}>{new URL(u.url).pathname.slice(0, 30)}</span>
                              </td>
                              <td style={{ ...s.td, ...s.tdR }}>{u.visits}</td>
                              <td style={{ ...s.td, ...s.tdR }}>{fmtDur(u.totalSec)}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    )
                  }
                </div>

                {/* Recent activity */}
                <div style={s.card}>
                  <SectionTitle>Sessions</SectionTitle>
                  <table style={s.table}>
                    <thead><tr>
                      <th style={s.th}>Time</th>
                      <th style={s.th}>App</th>
                      <th style={s.th}>Window Title</th>
                      <th style={{ ...s.th, ...s.thR }}>Duration</th>
                    </tr></thead>
                    <tbody>
                      {recent.map((r, i) => (
                        <tr key={i} style={s.tr}>
                          <td style={{ ...s.td, ...s.mono, color: '#64748b' }}>{r.timestamp.slice(11, 19)}</td>
                          <td style={s.td}>
                            <span style={{ ...s.badge, background: appColor(r.app_name) + '22', color: appColor(r.app_name), borderColor: appColor(r.app_name) + '55' }}>
                              {r.app_name}
                            </span>
                          </td>
                          <td style={{ ...s.td, ...s.trunc, maxWidth: 180, color: '#94a3b8' }} title={r.window_title}>{r.window_title || '—'}</td>
                          <td style={{ ...s.td, ...s.tdR, color: '#94a3b8' }}>{fmtDur(r.duration_seconds)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </section>
            </>
          )}
        </main>
      </div>
    </div>
  )
}

// ── Styles ─────────────────────────────────────────────────────────────────────

const s = {
  app:    { minHeight: '100vh', display: 'flex', flexDirection: 'column', background: '#0f172a' },

  // Header
  header: { display: 'flex', alignItems: 'center', justifyContent: 'space-between', padding: '14px 24px', background: '#1e293b', borderBottom: '1px solid #334155', position: 'sticky', top: 0, zIndex: 10 },
  headerTitle: { display: 'flex', alignItems: 'center', gap: 10, fontSize: 17, fontWeight: 700, color: '#f1f5f9' },
  headerRight: { display: 'flex', alignItems: 'center', gap: 12 },
  lastUpdateTxt: { fontSize: 12, color: '#475569' },
  statusDot:  { width: 8, height: 8, borderRadius: '50%', display: 'inline-block', flexShrink: 0, transition: 'all 0.3s' },
  startBtn:   { background: '#10b981', border: 'none', color: '#fff', padding: '6px 16px', borderRadius: 6, cursor: 'pointer', fontSize: 13, fontWeight: 600 },
  stopBtn:    { background: '#ef4444', border: 'none', color: '#fff', padding: '6px 16px', borderRadius: 6, cursor: 'pointer', fontSize: 13, fontWeight: 600 },
  refreshBtn: { background: '#1e293b', border: '1px solid #334155', color: '#94a3b8', padding: '6px 10px', borderRadius: 6, cursor: 'pointer', fontSize: 14 },
  errorBadge: { background: '#450a0a', color: '#fca5a5', padding: '4px 10px', borderRadius: 6, fontSize: 12, border: '1px solid #7f1d1d' },

  // Body layout
  body:    { display: 'flex', flex: 1, minHeight: 0 },
  sidebar: { width: 220, flexShrink: 0, background: '#1e293b', borderRight: '1px solid #334155', padding: '20px 16px', display: 'flex', flexDirection: 'column', gap: 12 },
  sidebarLabel: { fontSize: 10, fontWeight: 600, color: '#475569', letterSpacing: '0.1em', textTransform: 'uppercase' },
  calFooter: { marginTop: 4, fontSize: 11, color: '#475569', textAlign: 'center' },

  // Main
  main: { flex: 1, overflow: 'auto', padding: 24, display: 'flex', flexDirection: 'column', gap: 20 },

  // Date heading
  dateHeading: { display: 'flex', alignItems: 'center', gap: 12 },
  dateTitle:   { fontSize: 22, fontWeight: 700, color: '#f1f5f9', letterSpacing: '-0.02em' },
  todayChip:   { background: 'none', border: '1px solid #334155', color: '#94a3b8', padding: '4px 12px', borderRadius: 20, cursor: 'pointer', fontSize: 12 },
  resetBtn:    { background: 'none', border: '1px solid #7f1d1d', color: '#f87171', padding: '4px 12px', borderRadius: 20, cursor: 'pointer', fontSize: 12, marginLeft: 4 },
  confirmRow:  { display: 'flex', alignItems: 'center', gap: 8, marginLeft: 4 },
  confirmText: { fontSize: 12, color: '#fca5a5' },
  confirmYes:  { background: '#ef4444', border: 'none', color: '#fff', padding: '4px 12px', borderRadius: 6, cursor: 'pointer', fontSize: 12, fontWeight: 600 },
  confirmNo:   { background: 'none', border: '1px solid #334155', color: '#94a3b8', padding: '4px 12px', borderRadius: 6, cursor: 'pointer', fontSize: 12 },

  // Session tabs
  sessionBar: {
    display: 'flex',
    alignItems: 'stretch',
    gap: 8,
    flexWrap: 'wrap',
  },
  sessionTab: {
    display: 'flex',
    flexDirection: 'column',
    alignItems: 'flex-start',
    gap: 2,
    background: '#1e293b',
    border: '1px solid #334155',
    color: '#94a3b8',
    padding: '8px 14px',
    borderRadius: 8,
    cursor: 'pointer',
    fontSize: 13,
    fontWeight: 500,
    transition: 'border-color 0.15s',
  },
  sessionTabActive: {
    display: 'flex',
    flexDirection: 'column',
    alignItems: 'flex-start',
    gap: 2,
    background: '#312e81',
    border: '1px solid #6366f1',
    color: '#e0e7ff',
    padding: '8px 14px',
    borderRadius: 8,
    cursor: 'pointer',
    fontSize: 13,
    fontWeight: 600,
    transition: 'border-color 0.15s',
  },
  sessionTabMeta: {
    fontSize: 11,
    color: '#64748b',
    fontWeight: 400,
  },

  // Stats
  statsRow: { display: 'grid', gridTemplateColumns: 'repeat(6, 1fr)', gap: 14 },
  statCard:  { background: '#1e293b', border: '1px solid #334155', borderRadius: 12, padding: '18px 14px', textAlign: 'center' },
  statValue: { fontSize: 22, fontWeight: 700, letterSpacing: '-0.02em', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' },
  statLabel: { fontSize: 11, color: '#64748b', marginTop: 5, textTransform: 'uppercase', letterSpacing: '0.06em' },

  // Cards
  card:         { background: '#1e293b', border: '1px solid #334155', borderRadius: 12, padding: '20px 20px 16px' },
  sectionTitle: { fontSize: 11, fontWeight: 600, color: '#64748b', marginBottom: 16, textTransform: 'uppercase', letterSpacing: '0.08em' },
  twoCol:       { display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 20 },

  // Recharts tooltip
  tip: { background: '#0f172a', border: '1px solid #334155', borderRadius: 8, fontSize: 13 },

  // Table
  table: { width: '100%', borderCollapse: 'collapse', fontSize: 13 },
  th:    { textAlign: 'left', color: '#475569', padding: '0 10px 10px', fontWeight: 500, fontSize: 11, textTransform: 'uppercase', letterSpacing: '0.05em', borderBottom: '1px solid #334155' },
  thR:   { textAlign: 'right' },
  tr:    {},
  td:    { padding: '9px 10px', borderBottom: '1px solid #1e293b', verticalAlign: 'middle', color: '#cbd5e1', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' },
  tdR:   { textAlign: 'right', color: '#64748b' },
  mono:  { fontFamily: 'monospace', fontSize: 12 },
  trunc: { overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' },
  urlLink: { color: '#60a5fa', fontWeight: 500 },
  urlPath: { color: '#475569', fontSize: 11, marginLeft: 4 },
  tabName: { color: '#cbd5e1', fontWeight: 500, display: 'block', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' },
  badge:   { display: 'inline-block', padding: '2px 7px', borderRadius: 4, border: '1px solid', fontSize: 12, fontWeight: 500, whiteSpace: 'nowrap' },

  // Empty / center states
  centerMsg: { display: 'flex', alignItems: 'center', justifyContent: 'center', height: '100vh', color: '#475569', fontSize: 16, flexDirection: 'column', gap: 8 },
  emptyDay:  { display: 'flex', alignItems: 'center', justifyContent: 'center', flexDirection: 'column', flex: 1, minHeight: 300, color: '#94a3b8', fontSize: 15, textAlign: 'center' },
  empty:     { color: '#475569', fontSize: 13, padding: '16px 0' },

  // Calendar
  cal:          { display: 'flex', flexDirection: 'column', gap: 10 },
  calNav:       { display: 'flex', alignItems: 'center', justifyContent: 'space-between' },
  calNavBtn:    { background: 'none', border: 'none', color: '#64748b', fontSize: 20, cursor: 'pointer', padding: '0 4px', lineHeight: 1, borderRadius: 4 },
  calMonthLabel:{ fontSize: 13, fontWeight: 600, color: '#f1f5f9' },
  calGrid:      { display: 'grid', gridTemplateColumns: 'repeat(7, 1fr)', rowGap: 2 },
  calDow:       { textAlign: 'center', fontSize: 10, color: '#475569', padding: '4px 0', fontWeight: 600 },
  calDay:       { position: 'relative', textAlign: 'center', fontSize: 12, color: '#94a3b8', padding: '5px 2px 6px', borderRadius: 6, userSelect: 'none', lineHeight: 1.3 },
  calToday:     { border: '1px solid #6366f1', color: '#a5b4fc' },
  calSelected:  { background: '#6366f1', color: '#fff', fontWeight: 700 },
  calFuture:    { color: '#334155' },
  calEmpty:     { color: '#3f4f63' },
  calDot:       { display: 'block', width: 4, height: 4, borderRadius: '50%', background: '#6366f1', margin: '2px auto 0' },
  todayBtn:     { width: '100%', background: 'none', border: '1px solid #334155', color: '#64748b', padding: '6px', borderRadius: 6, cursor: 'pointer', fontSize: 11, marginTop: 2 },
}
