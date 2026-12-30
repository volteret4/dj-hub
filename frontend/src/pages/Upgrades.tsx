import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { api, type Upgrades as Report } from '../api'
import { matches, plural } from '../components/format'
import { useSoulseekJobs } from '../components/jobsContext'
import { DownloadPanel, DownloadSelectedButton } from '../components/SoulseekDownloads'
import { Empty, ErrorNote, Spinner } from '../components/ui'

/** Library songs that need a better version: tick them, download several versions, compare them in Downloads. */
export default function Upgrades() {
  const { data, error, isLoading } = useQuery({ queryKey: ['upgrades'], queryFn: () => api.get<Report | null>('/upgrades') })
  const downloads = useSoulseekJobs()
  const [search, setSearch] = useState('')
  const [ticked, setTicked] = useState<Set<string>>(new Set())
  const songs = data?.songs ?? []
  const shown = songs.filter(s => matches(`${s.rel_path} ${s.reasons.join(' ')}`, search))
  const allTicked = shown.length > 0 && shown.every(s => ticked.has(s.rel_path))
  const toggle = (paths: string[], on: boolean) => setTicked(prev => {
    const next = new Set(prev)
    for (const p of paths) { if (on) next.add(p); else next.delete(p) }
    return next
  })
  const queries = [...new Set(songs.filter(s => ticked.has(s.rel_path)).map(s => s.query))]

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Upgrades</h1>
          <p className="muted">
            Library songs that need a better version. Tick some, download several versions of each, then compare them with
            your copy in <Link to="/downloads">Downloads</Link>.{data && ` Quality review of ${data.generated}.`}
          </p>
        </div>
        <DownloadSelectedButton queries={queries} onStarted={() => setTicked(new Set())} />
      </div>
      <ErrorNote error={error} />
      {isLoading && <Spinner label="Loading…" />}
      {data === null && <Empty>No quality report. Set <b>DJ_QUALITY_REPORT</b> to the JSON file of the mover_mix review.</Empty>}
      {data && (
        <>
          <div className="row" style={{ marginBottom: 10 }}>
            <input className="search" placeholder="Search song, folder or reason" aria-label="Search song, folder or reason"
              value={search} onChange={e => setSearch(e.target.value)} />
            <span className="muted">{shown.length < songs.length ? `${shown.length} of ` : ''}{plural(songs.length, 'song')}</span>
          </div>
          <div className="panel flush table-wrap">
            <table>
              <thead>
                <tr>
                  <th><input type="checkbox" checked={allTicked} aria-label="Select all shown"
                    onChange={() => toggle(shown.map(s => s.rel_path), !allTicked)} /></th>
                  <th>Song</th><th>Why</th>
                </tr>
              </thead>
              <tbody>
                {shown.map(s => {
                  const job = downloads.get(s.query)
                  return (
                    <tr key={s.rel_path}>
                      <td><input type="checkbox" checked={ticked.has(s.rel_path)} aria-label={`Select ${s.artist} - ${s.title}`}
                        onChange={() => toggle([s.rel_path], !ticked.has(s.rel_path))} /></td>
                      <td>
                        <div>{s.artist ? `${s.artist} - ${s.title}` : s.title}</div>
                        <small className="muted">{s.rel_path}</small>
                        {job && <DownloadPanel job={job} query={s.query} />}
                      </td>
                      <td>{s.reasons.map(r => <div key={r}><small>{r}</small></div>)}</td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
            {!shown.length && <Empty>{songs.length ? 'No songs match.' : 'Nothing to improve.'}</Empty>}
          </div>
        </>
      )}
    </>
  )
}
