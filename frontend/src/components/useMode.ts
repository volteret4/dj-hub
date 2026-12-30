import { useQuery } from '@tanstack/react-query'
import { api, type AppMode } from '../api'

/** Which library this app manages: its own folder layout, or (Mix mode) the one of mover_mix. */
export function useMode(): AppMode {
  const { data } = useQuery({ queryKey: ['settings'], queryFn: () => api.get<AppMode>('/settings') })
  return data ?? { mix: false, audio_format: 'mp3' }
}
