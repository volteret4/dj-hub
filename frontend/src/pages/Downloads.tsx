import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { api, type Batch, type PendingDownloads, type Review, type Song, type Tree } from '../api'
import { useBatch } from '../components/batchContext'
import { PlayerBar } from '../components/player'
import { usePlayer } from '../components/usePlayer'
import { isRunning, startJob, useActiveJobs } from '../components/jobsContext'
import { Card, Empty, ErrorNote } from '../components/ui'
import { num, plural } from '../components/format'
import { reportError } from '../components/errorBus'
import { useMode } from '../components/useMode'
import { SongCard, type Target } from './downloads/SongCard'

/** Mix mode: the default place of a kept song. A clear match replaces the library copy; a similar name does not. */
function defaultTarget(song: Song): Target | undefined {
  if (song.in_library.length === 1 && !song.in_library_similar) return { replace: song.in_library[0] }
  if (!song.in_library.length && song.suggested_folder) return { folder: song.suggested_folder }
  return undefined
}

type Filter = 'todo' | 'decided' | 'later' | 'wanted' | 'all'

export default function Downloads() {
  const [params] = useSearchParams()
  const focus = params.get('song')
  const [filter, setFilter] = useState<Filter>(focus ? 'all' : 'todo')
  const [search, setSearch] = useState('')
  const jobs = useActiveJobs()
  const client = useQueryClient()
  const batch = useBatch()
  const player = usePlayer()
  const { mix } = useMode()
  const tree = useQuery({ queryKey: ['tree'], queryFn: () => api.get<Tree>('/library/tree'), enabled: mix })
  // Songs whose place was changed by hand; the others use the default.
  const [targets, setTargets] = useState<Record<string, Target | undefined>>({})
  const targetOf = (s: Song) => (s.id in targets ? targets[s.id] : defaultTarget(s))
  const { data, error, isLoading } = useQuery({ queryKey: ['downloads'], queryFn: () => api.get<Review | null>('/downloads') })
  // Counted from the folders, without measuring: refreshed every few seconds and when you come back to the tab.
  const pending = useQuery({ queryKey: ['pending'], queryFn: () => api.get<PendingDownloads>('/downloads/pending'),
    refetchInterval: 8000, refetchOnWindowFocus: true })
  const decide = useMutation({
    mutationFn: ({ song, choice, keep }: { song: string; choice: string; keep?: string | null }) =>
      api.put(`/downloads/decisions/${song}`, { choice, keep_path: keep ?? null }),
    onSuccess: () => client.invalidateQueries({ queryKey: ['downloads'] }),
  })
  const reviewing = isRunning(jobs, 'review_downloads')

  const songs = data?.songs ?? []
  const decided = songs.filter(s => s.decision && s.decision.choice !== 'later')
  const counts = {
    todo: songs.filter(s => !s.decision).length,
    decided: decided.length,
    later: songs.filter(s => s.decision?.choice === 'later').length,
    wanted: songs.filter(s => s.wanted_by.length).length,
    all: songs.length,
  }
  const q = search.toLowerCase()
  const shown = songs.filter(s => ({
    todo: !s.decision, decided: !!s.decision && s.decision.choice !== 'later', later: s.decision?.choice === 'later',
    wanted: s.wanted_by.length > 0, all: true,
  }[filter]) && s.song.toLowerCase().includes(q))

  const suggestable = shown.filter(x => !x.decision && x.suggested)
  const keepAllSuggested = async () => {
    try {
      for (const s of suggestable) {
        await api.put(`/downloads/decisions/${s.id}`, { choice: 'keep', keep_path: s.suggested })
      }
    } catch (error) {
      reportError(error)   // stop at the first failure, but still show what was decided
    }
    client.invalidateQueries({ queryKey: ['downloads'] })
  }

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Downloads</h1>
          <p className="muted">
            {mix
              ? <>Pick the best version of each song and where it goes. <b>mover_mix</b> names and tags it like the rest of your library; replaced and rejected files go to the Trash.</>
              : <>Pick the best version of each song. The kept one goes to <b>00 Inbox</b>, the others to <b>00 Rejected</b> for a final check.</>}
            {data && ` Reviewed ${data.generated} from ${data.sources.join(', ')}.`}
          </p>
        </div>
        <button className="primary" onClick={() => startJob('review_downloads')} disabled={reviewing}>
          {reviewing ? 'Reviewing…' : 'Review downloads now'}
        </button>
      </div>
      <ErrorNote error={error} />
      {pending.data && (
        <div className={`callout ${pending.data.new > 0 ? 'info' : 'ok'}`}>
          {pending.data.files === 0
            ? 'No audio files waiting in the download folders.'
            : <><b>{plural(pending.data.files, 'file')}</b> waiting (about {plural(pending.data.songs, 'song')}).{' '}
              {pending.data.new > 0
                ? <>{pending.data.new} not reviewed yet: press <b>Review downloads now</b>.</>
                : 'All of them are in the latest review.'}</>}
        </div>
      )}
      {data?.skipped_busy?.length ? (
        <div className="callout info">{plural(data.skipped_busy.length, 'file')} still downloading from Soulseek were skipped.</div>
      ) : null}
      {isLoading && <Empty>Loading…</Empty>}
      {!isLoading && !data && <Empty>No review yet. Click <b>Review downloads now</b>; the first run measures every file and takes a while.</Empty>}
      {data && (
        <>
          <div className="cards">
            <Card label="To decide" value={counts.todo} selected={filter === 'todo'} onClick={() => setFilter('todo')} />
            <Card label="Decided" value={counts.decided} hint={mix ? 'Ready to place' : 'Ready to move'} selected={filter === 'decided'} onClick={() => setFilter('decided')} />
            <Card label="Later" value={counts.later} selected={filter === 'later'} onClick={() => setFilter('later')} />
            <Card label="Wanted by a playlist" value={counts.wanted} selected={filter === 'wanted'} onClick={() => setFilter('wanted')} />
            <Card label="All songs" value={counts.all} selected={filter === 'all'} onClick={() => setFilter('all')} />
          </div>
          <div className="row" style={{ marginBottom: 12 }}>
            <input className="search" placeholder="Search songs" value={search} onChange={e => setSearch(e.target.value)} />
            <span className="muted">Library median: {data.library_median === null ? 'no complete library analysis yet' : `${num(data.library_median)} LUFS`}</span>
            <span className="spacer" />
            {filter === 'todo' && suggestable.length > 0 && (
              <button onClick={keepAllSuggested}>Keep suggested for {suggestable.length} song{suggestable.length === 1 ? '' : 's'}</button>
            )}
          </div>
          {shown.map(s => (
            <SongCard key={s.id} song={s} folders={tree.data?.genres ?? []} target={targetOf(s)}
              onTarget={t => setTargets(prev => ({ ...prev, [s.id]: t }))} median={data.library_median} player={player} highlight={s.id === focus}
              onDecide={(choice, keep) => decide.mutate({ song: s.id, choice, keep })} />
          ))}
          {!shown.length && <Empty>Nothing here.</Empty>}
        </>
      )}
      <div className="bottombar">
        <PlayerBar player={player} />
        {decided.length > 0 && mix && <PlaceBar decided={decided} targetOf={targetOf} />}
        {decided.length > 0 && !mix && (
          <div className="decisionbar">
            <b>{plural(decided.length, 'song')} decided</b>
            <span className="muted">
              {decided.filter(s => s.decision?.choice === 'keep').length} to 00 Inbox ·{' '}
              {decided.reduce((n, s) => n + s.versions.length - (s.decision?.choice === 'keep' ? 1 : 0), 0)} file(s) to 00 Rejected
            </span>
            <span className="spacer" />
            <button className="primary" onClick={() => batch.preview(() => api.post<Batch>('/downloads/preview', {}))}>
              Preview the move
            </button>
          </div>
        )}
      </div>
    </>
  )
}

/** Mix mode: lists every change, then hands the decided songs to mover_mix once confirmed. */
function PlaceBar({ decided, targetOf }: { decided: Song[]; targetOf: (song: Song) => Target | undefined }) {
  const placing = isRunning(useActiveJobs(), 'place_downloads')
  const [open, setOpen] = useState(false)
  const kept = decided.filter(s => s.decision?.choice === 'keep')
  const ready = kept.flatMap(s => { const target = targetOf(s); return target ? [{ song: s, target }] : [] })
  const rejected = decided.length - kept.length
  const waiting = kept.length - ready.length
  const start = async () => {
    const targets = Object.fromEntries(ready.map(({ song, target }) => [song.id, target]))
    if (await startJob('place_downloads', { targets })) setOpen(false)
  }
  return (
    <div className="decisionbar" style={{ flexWrap: 'wrap' }}>
      {open && (
        <div style={{ flexBasis: '100%', maxHeight: '40vh', overflow: 'auto' }}>
          {ready.map(({ song, target }) => (
            <div key={song.id}>
              <b>{song.song}</b>{' '}
              {'replace' in target ? <>replaces <code>{target.replace}</code> (a backup goes to the Trash)</> : <>is added to <code>{target.folder}</code>{target.dj !== undefined && (target.dj ? ', for DJ sessions' : ', not for DJ sessions')}</>}
            </div>
          ))}
          {rejected > 0 && <div>{plural(rejected, 'rejected song')}: every downloaded version goes to the Trash.</div>}
        </div>
      )}
      <b>{plural(decided.length, 'song')} decided</b>
      <span className="muted">
        {ready.length} to place · {rejected} rejected{waiting > 0 && ` · ${waiting} without a place yet (left here)`}
      </span>
      <span className="spacer" />
      {open && <button onClick={() => setOpen(false)}>Back</button>}
      <button className="primary" disabled={placing || !(ready.length + rejected)} onClick={() => (open ? start() : setOpen(true))}>
        {placing ? 'Placing…' : open ? 'Confirm' : 'Review the changes'}
      </button>
    </div>
  )
}
