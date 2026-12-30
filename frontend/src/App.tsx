import { useQuery } from '@tanstack/react-query'
import { NavLink, Route, Routes } from 'react-router-dom'
import { api, type Settings, type Summary } from './api'
import { BatchProvider } from './components/batch'
import { ErrorToasts } from './components/errors'
import { JobBar, JobsProvider } from './components/jobs'
import Analysis from './pages/Analysis'
import Discover from './pages/Discover'
import Downloads from './pages/Downloads'
import History from './pages/History'
import Home from './pages/Home'
import Library from './pages/Library'
import Playlists from './pages/Playlists'
import Rekordbox from './pages/Rekordbox'
import Sessions from './pages/Sessions'
import SettingsPage from './pages/Settings'
import Songs from './pages/Songs'
import Upgrades from './pages/Upgrades'
import { useMode } from './components/useMode'

function Nav() {
  const { data } = useQuery({ queryKey: ['summary'], queryFn: () => api.get<Summary>('/summary') })
  const { mix } = useMode()
  const links: [string, string, number | undefined][] = [
    ['/', 'Home', undefined],
    ['/playlists', 'Playlists', data?.missing],
    ['/discover', 'Discover', undefined],
    ...(mix ? [['/upgrades', 'Upgrades', undefined] as [string, string, undefined]] : []),
    ['/downloads', 'Downloads', data?.review_pending],
    ['/library', 'Library', data?.inbox],
    ['/sessions', 'Sessions', undefined],
    ['/songs', 'Songs', undefined],
    ['/analysis', 'Analysis', undefined],
    ...(mix ? [] : [['/rekordbox', 'Rekordbox', undefined] as [string, string, undefined]]),
    ['/history', 'History', undefined],
    ['/settings', 'Settings', undefined],
  ]
  return (
    <nav className="sidebar">
      <div className="brand"><img src="/favicon.svg" width={22} height={22} alt="" /> DJ Hub</div>
      <div className="nav">
        {links.map(([to, label, count]) => (
          <NavLink key={to} to={to} end={to === '/'}>
            {label}
            {count ? <span className="count">{count}</span> : null}
          </NavLink>
        ))}
      </div>
    </nav>
  )
}

export default function App() {
  // The mode decides texts and actions, so nothing is shown until it is known (or the server cannot say).
  const { isPending } = useQuery({ queryKey: ['settings'], queryFn: () => api.get<Settings>('/settings') })
  if (isPending) return null
  return (
    <JobsProvider>
      <BatchProvider>
        <div className="app">
          <Nav />
          <main className="main">
            <Routes>
              <Route path="/" element={<Home />} />
              <Route path="/playlists" element={<Playlists />} />
              <Route path="/discover" element={<Discover />} />
              <Route path="/upgrades" element={<Upgrades />} />
              <Route path="/downloads" element={<Downloads />} />
              <Route path="/library" element={<Library />} />
              <Route path="/sessions" element={<Sessions />} />
              <Route path="/songs" element={<Songs />} />
              <Route path="/analysis" element={<Analysis />} />
              <Route path="/rekordbox" element={<Rekordbox />} />
              <Route path="/history" element={<History />} />
              <Route path="/settings" element={<SettingsPage />} />
            </Routes>
          </main>
        </div>
        <JobBar />
        <ErrorToasts />
      </BatchProvider>
    </JobsProvider>
  )
}
