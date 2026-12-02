/** 空档补台核验工作流的前端契约。 */

export interface CoverOperator {
  id?: string
  name?: string
  role: string
}

export interface CoverEvaluation {
  candidate_id: string
  group_name: string
  title: string
  duration_minutes: number
  turnover_minutes: number
  required_minutes: number
  slot_start_label: string
  performance_window_label: string
  occupied_end_label: string
  next_ceremony_start_label: string
  buffer_minutes: number
  buffer_label: string
  fits: boolean
  blockers: string[]
  authorization_id?: string
  program_version?: string
}

export interface CoverCandidate {
  id: string
  registered_order?: number
  program_id: string
  program_no?: string
  group_name: string
  display_name: string
  title: string
  variant?: string
  program_version: string
  duration_minutes: number
  turnover_minutes: number
  turnover_label?: string
  location: string
  readiness: string
  on_site: boolean
  checked_in: boolean
  checkin_note?: string
  sm_authorized: boolean
  authorization_id: string
  authorized_by?: string
  authorization_note?: string
  qualification_status: string
  is_original_program?: boolean
  priority?: number
}

export interface CoverCeremony {
  id: string
  name: string
  start_minute?: number
  start_label: string
  status: string
  owner?: string
  locked?: boolean
}

export interface CoverSlot {
  id: string
  code: string
  title: string
  date?: string
  start_minute: number
  start_label: string
  available_minutes: number
  end_label: string
  status: string
  source_absence_event_id?: string
  next_ceremony_id: string
  next_ceremony: CoverCeremony
  active_round_id?: string
  selected_candidate_id?: string
  receipt_id?: string
  cue_id?: string
}

export interface CoverSchedule {
  slot_id: string
  slot_code: string
  slot_start_label: string
  slot_available_minutes: number
  slot_window_end_label: string
  performance_duration_minutes: number
  turnover_minutes: number
  required_minutes: number
  performance_window_label: string
  occupied_end_label: string
  buffer_minutes: number
  buffer_label: string
  next_ceremony_id: string
  next_ceremony_name: string
  next_ceremony_start_label: string
  next_ceremony_status: string
  fits_next_ceremony: boolean
  time_rule: string
}

export interface CoverRound {
  id: string
  slot_id: string
  idempotency_key: string
  status: string
  selection_policy: string
  created_at: string
  initiated_by?: CoverOperator
  slot_snapshot: CoverSlot
  candidate_snapshots: CoverCandidate[]
  evaluations: CoverEvaluation[]
  selected_candidate_id: string | null
  selected_candidate?: CoverCandidate
  decision_reason?: string
  receipt_id?: string | null
  receipt_number?: string
  cue_id?: string | null
  failure?: { reason: string; next_ceremony?: CoverCeremony }
  last_retry_at?: string
}

export interface CoverReceipt {
  id: string
  number: string
  round_id: string
  slot_id: string
  status: 'issued' | 'consumed' | string
  created_at: string
  issued_by?: CoverOperator
  selected_candidate: CoverCandidate
  evaluation: CoverEvaluation
  schedule: CoverSchedule
  uniqueness?: { slot_id: string; one_valid_opening_cue: boolean; rule: string }
  cue_id?: string | null
  consumed_at?: string | null
}

export interface CoverCue {
  id: string
  number: string
  type: string
  status: string
  receipt_id: string
  receipt_number: string
  round_id: string
  slot_id: string
  slot_code: string
  title: string
  issued_by?: CoverOperator
  issued_at: string
  stage_group: {
    candidate_id: string
    group_name: string
    title: string
    program_version: string
    location: string
  }
  program_snapshot: CoverCandidate
  schedule: CoverSchedule
  next_ceremony: CoverCeremony
  continuation: string
  uniqueness: string
  replayed?: boolean
}

export interface CoverApplication {
  id: string
  number: string
  candidate_id: string
  candidate_snapshot: CoverCandidate
  slot_id: string
  slot_code: string
  slot_snapshot: CoverSlot
  source_round_id?: string
  source_receipt_number?: string | null
  source_schedule?: CoverSchedule | null
  evaluation: CoverEvaluation
  status: string
  registered_at: string
  applicant?: CoverOperator | null
  note: string
}

export interface CoverHistoryEvent {
  id: string
  kind: string
  ref_id: string
  title: string
  status: string
  occurred_at?: string
  note: string
  retained_version?: string
}

export interface CoverState {
  version: number
  scenario: { title: string; live_clock: string; stage_manager: CoverOperator }
  policy: { default: string; supported: string[]; description: string }
  slots: CoverSlot[]
  candidates: CoverCandidate[]
  absence_events: Array<Record<string, unknown>>
  history: CoverHistoryEvent[]
  rounds: CoverRound[]
  receipts: CoverReceipt[]
  cues: CoverCue[]
  applications: CoverApplication[]
  sequence: Record<string, number>
  evaluation_previews?: Record<string, CoverEvaluation[]>
}

export interface CoverActionResponse {
  ok: boolean
  message: string
  replayed?: boolean
  permission_denied?: boolean
  round?: CoverRound
  receipt?: CoverReceipt | null
  cue?: CoverCue | null
  application?: CoverApplication
  candidate?: CoverCandidate
  state?: CoverState
  failure?: CoverRound['failure']
}
