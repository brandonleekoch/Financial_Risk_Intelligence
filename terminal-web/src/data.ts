import {useEffect, useState} from 'react'

export type Row = Record<string, string | number | boolean | string[] | null>
export type Profile = 'small' | 'development' | 'research'
export type Bundle = {mode: 'demo' | 'local'; profiles: Partial<Record<Profile, Entry>>}
export type TableInfo = {rows: number; first: string | null; last: string | null; source_file: string; sampling: string; domain: string; columns: Record<string,string>}
export type Source = {classification: string; fingerprint: string; model_version: string; code_sha: string | null; publication: string; snapshot: {config: Record<string, string | number>}; scope: Record<string, unknown>}
export type Entry = {sources: Record<string, Source>; tables: Record<string, TableInfo>; operations: {aliases?: Record<string, number>; versions?: Row[]; decisions?: Row[]; drift?: (Row & {matured_performance?: Row})[]; features?: Row[]; replay?: {identical: boolean; rows: number; version: string}}}
type Dataset = {rows: Row[]; total: number; table: TableInfo; source: Source}
type Catalog = {filters: Record<string, string[]>}

export function useJson<T>(url: string | null) {
  const [state, set] = useState<{url: string | null; data?: T; error?: string}>({url: null})
  const [attempt, retry] = useState(0)
  useEffect(() => {
    if (!url) return
    const ctl = new AbortController()
    fetch(url, {signal: ctl.signal}).then(async res => {
      if (!res.ok) throw new Error('The research data request could not be completed.')
      return res.json() as Promise<T>
    }).then(data => set({url, data})).catch((e: Error) => {
      if (!ctl.signal.aborted) set({url, error: e.message === 'Failed to fetch' ? 'The terminal API is unavailable.' : e.message})
    })
    return () => ctl.abort()
  }, [url, attempt])
  return {...(state.url === url ? state : {url}), retry: () => {set({url: null}); retry(n => n + 1)}}
}

export function useTable(profile: Profile, name: string, filters: Record<string, string | number> = {}, limit = 5100, extra: Record<string, string> = {}) {
  const params = new URLSearchParams({limit: String(limit), ...extra})
  for (const [key, value] of Object.entries(filters)) if (value !== '') params.append('filter', key + '=' + value)
  return useJson<Dataset>(`/api/v1/${profile}/data/${name}?${params}`)
}

export function useCatalog(profile: Profile, name: string) {
  return useJson<Catalog>(`/api/v1/${profile}/catalog/${name}`)
}

export const label = (s: unknown) => String(s ?? '—').replaceAll('_',' ').replace(/\b\w/g, x => x.toUpperCase())
export const numeric = (x: unknown) => typeof x === 'number' ? x : null
export const num = (x: unknown, digits = 2) => typeof x === 'number' ? x.toLocaleString('en-US', {maximumFractionDigits: digits}) : '—'
export const usd = (x: unknown, compact = false) => typeof x === 'number' ? x.toLocaleString('en-US', {style:'currency', currency:'USD', notation: compact ? 'compact' : 'standard', maximumFractionDigits: compact ? 2 : 0}) : '—'
export const pct = (x: unknown, digits = 2) => typeof x === 'number' ? `${(x * 100).toFixed(digits)}%` : '—'
export const day = (x: unknown) => String(x ?? '—').slice(0,10)
