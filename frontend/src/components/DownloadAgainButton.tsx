import { isActive, startJob, useSoulseekJobs } from './jobsContext'
import { useMode } from './useMode'

/** Search Soulseek for another version of a song, named `Artist - Title.mp3` (the downloads go through the normal review). */
export function DownloadAgainButton({ filename }: { filename: string }) {
  const downloads = useSoulseekJobs()
  const { mix } = useMode()
  const name = filename.replace(/\.[^.]+$/, '')
  // mover_mix names files 'Artist - Title (1999 Album) [Label]': only the song is searched.
  const query = (mix ? name.replace(/ \(\d{4}[ -].*$/, '') : name).replace(' - ', ' ')
  return (
    <button className="small" disabled={isActive(downloads.get(query))}
      title="Search Soulseek and download another version into the download folder. The library file is not touched."
      onClick={e => { e.stopPropagation(); startJob('soulseek_download', { queries: [query] }) }}>
      Download again
    </button>
  )
}
