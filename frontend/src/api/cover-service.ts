import { fetchJson, request } from './client'
import type {
  CoverActionResponse,
  CoverState,
} from '@/data/cover'

const BASE = '/api/cover-workflow'

export function getCoverState(): Promise<CoverState> {
  return fetchJson<CoverState>(`${BASE}/state`)
}

async function postCover(path: string, body: unknown): Promise<CoverActionResponse> {
  const response = await request(`${BASE}${path}`, {
    method: 'POST',
    body: JSON.stringify(body ?? {}),
  })
  return (await response.json()) as CoverActionResponse
}

export function startAutoCover(
  slotId: string,
  payload: {
    operator: { id: string; name: string; role: string }
    idempotency_key?: string
    selection_policy?: string
  },
): Promise<CoverActionResponse> {
  return postCover(`/slots/${encodeURIComponent(slotId)}/auto-cover`, payload)
}

export function retryCoverRound(
  roundId: string,
  operator: { id: string; name: string; role: string },
): Promise<CoverActionResponse> {
  return postCover(`/rounds/${encodeURIComponent(roundId)}/retry`, { operator })
}

export function issueOpeningCue(
  receiptId: string,
  operator: { id: string; name: string; role: string },
): Promise<CoverActionResponse> {
  return postCover(`/receipts/${encodeURIComponent(receiptId)}/issue-cue`, { operator })
}

export function applyForNextSlot(
  candidateId: string,
  payload: {
    operator?: { id: string; name: string; role: string }
    slot_id?: string
    source_round_id?: string
  },
): Promise<CoverActionResponse> {
  return postCover(`/candidates/${encodeURIComponent(candidateId)}/applications`, payload)
}
