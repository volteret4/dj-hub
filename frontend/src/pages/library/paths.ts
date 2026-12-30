export const GENRES = 'Genres', SESSIONS = 'Sessions', INBOX = '00 Inbox'

/** A folder relative to the library root. In a read-only library (Mix mode) a genre is its own path. */
export function folderPath(kind: string, folder: string, readOnly: boolean) {
  if (readOnly && kind === 'genre') return folder
  return { inbox: INBOX, rejected: '00 Rejected', genre: `${GENRES}/${folder}`, session: `${SESSIONS}/${folder}`,
    unsorted: folder === '(root)' ? '' : folder, '': '' }[kind] ?? ''
}
