<template>
  <section
    class="cover-panel"
    data-testid="cover-workflow-panel"
    :data-page="page"
  >
    <header class="cover-panel__head">
      <div>
        <h3>空档补台核验</h3>
        <p>
          {{ state?.scenario.title ?? '加载中' }} · {{ state?.scenario.live_clock ?? '' }}
        </p>
      </div>
      <button
        class="btn"
        data-testid="cover-refresh"
        type="button"
        :disabled="loading"
        @click="reload()"
      >
        {{ loading ? '读取中…' : '刷新核验状态' }}
      </button>
    </header>

    <div v-if="loadError" class="cover-alert cover-alert--error" data-testid="cover-load-error">
      {{ loadError }}
    </div>
    <div
      v-if="feedback"
      class="cover-alert"
      :class="feedback.type === 'success' ? 'cover-alert--success' : 'cover-alert--error'"
      data-testid="cover-feedback"
      role="status"
    >
      {{ feedback.text }}
    </div>

    <div v-if="loading && !state" class="cover-loading">正在读取空档、候选与回执…</div>

    <template v-else-if="state && currentSlot">
      <div class="cover-grid">
        <article class="cover-card" data-testid="current-slot-card">
          <h4>当前四分钟空档</h4>
          <dl class="cover-dl">
            <dt>空档编号</dt>
            <dd>{{ currentSlot.code }}</dd>
            <dt>时间窗口</dt>
            <dd>
              {{ currentSlot.start_label }}–{{ currentSlot.end_label }}，共
              {{ currentSlot.available_minutes }} 分钟
            </dd>
            <dt>空档状态</dt>
            <dd><span class="cover-badge" :data-status="currentSlot.status">{{ currentSlot.status }}</span></dd>
            <dt>下一确认仪式</dt>
            <dd>
              {{ currentSlot.next_ceremony.start_label }}
              {{ currentSlot.next_ceremony.name }}
              （{{ currentSlot.next_ceremony.status }}，锁定不改）
            </dd>
          </dl>
        </article>

        <article class="cover-card cover-cue-card" data-testid="cue-card">
          <h4>流程彩排开场提示</h4>
          <template v-if="currentCue">
            <p class="cover-cue-number" data-testid="current-cue-number">{{ currentCue.number }}</p>
            <p class="cover-cue-title" data-testid="current-cue-title">{{ currentCue.title }}</p>
            <dl class="cover-dl">
              <dt>回执</dt>
              <dd>{{ currentCue.receipt_number }}（已消费）</dd>
              <dt>清台时间</dt>
              <dd>{{ currentCue.schedule.occupied_end_label }}（总占用 {{ currentCue.schedule.required_minutes }} 分钟，含撤换）</dd>
              <dt>下一仪式</dt>
              <dd>{{ currentCue.next_ceremony.start_label }} {{ currentCue.next_ceremony.name }}</dd>
            </dl>
            <p class="cover-continuation">{{ currentCue.continuation }}</p>
            <button
              v-if="page === 'runway' || page === 'console'"
              class="btn"
              data-testid="cue-retry"
              type="button"
              :disabled="busy !== null"
              @click="claimCue"
            >
              超时重试：取回同一条提示
            </button>
          </template>

          <template v-else-if="currentReceipt">
            <p data-testid="receipt-ready">
              已生成彩排补位回执 <strong>{{ currentReceipt.number }}</strong>，
              入选：{{ currentReceipt.selected_candidate.group_name }}。
            </p>
            <p class="cover-hint">流程彩排消费回执后，舞监派发当场开场提示。</p>
            <button
              v-if="page === 'runway' || page === 'console'"
              class="btn primary"
              data-testid="cue-claim"
              type="button"
              :disabled="busy !== null"
              @click="claimCue"
            >
              凭彩排补位回执领取开场提示
            </button>
            <p v-else class="cover-hint">请切换到「流程彩排」页面领取开场提示。</p>
          </template>

          <p v-else class="cover-muted">
            舞监发起自动补位并生成彩排补位回执后，这里才能领取开场提示。
          </p>
        </article>
      </div>

      <section class="cover-card">
        <h4>合格节目核验（总时间含撤换，不得挤占下一确认仪式）</h4>
        <div class="table-scroll">
          <table class="data-table cover-table">
            <thead>
              <tr>
                <th>组别 / 位置</th>
                <th>获准节目版本</th>
                <th>表演</th>
                <th>换台撤换</th>
                <th>补位总时间</th>
                <th>清台 / 下一仪式</th>
                <th>剩余缓冲</th>
                <th>授权与就位</th>
                <th>核验结果</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="candidate in state.candidates"
                :key="candidate.id"
                :data-testid="`candidate-row-${candidate.id}`"
                :class="{ 'cover-row-selected': currentRound?.selected_candidate_id === candidate.id }"
              >
                <td>
                  <strong>{{ candidate.group_name }}</strong><br />
                  <small>{{ candidate.location }}</small>
                </td>
                <td>
                  {{ candidate.title }}<br />
                  <small>{{ candidate.program_version }}</small>
                </td>
                <td>{{ candidate.duration_minutes }} 分钟</td>
                <td>
                  {{ candidate.turnover_minutes }} 分钟<br />
                  <small>{{ candidate.turnover_label }}</small>
                </td>
                <td><strong>{{ evaluationFor(candidate.id)?.required_minutes ?? '—' }} 分钟</strong></td>
                <td>
                  {{ evaluationFor(candidate.id)?.occupied_end_label ?? '—' }}<br />
                  <small>下一节点 {{ evaluationFor(candidate.id)?.next_ceremony_start_label ?? '—' }}</small>
                </td>
                <td>{{ evaluationFor(candidate.id)?.buffer_label ?? '—' }}</td>
                <td>
                  <span :class="candidate.sm_authorized ? 'cover-ok-text' : 'cover-error-text'">
                    {{ candidate.sm_authorized ? '舞监已核准' : '舞监未核准' }}
                  </span><br />
                  <small>{{ candidate.on_site ? '现场合格就位' : '未现场就位' }}</small><br />
                  <small>{{ candidate.checkin_note }}</small>
                </td>
                <td>
                  <span
                    class="cover-badge"
                    :data-status="evaluationFor(candidate.id)?.fits ? '合格' : '不合格'"
                  >
                    {{ evaluationFor(candidate.id)?.fits ? '可上台' : '不可安排' }}
                  </span>
                  <ul v-if="evaluationFor(candidate.id)?.blockers.length" class="cover-blockers">
                    <li v-for="blocker in evaluationFor(candidate.id)?.blockers" :key="blocker">{{ blocker }}</li>
                  </ul>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>

      <section v-if="page === 'entertainment' || page === 'console'" class="cover-card cover-action-card">
        <h4>舞监授权系统发起一次自动补位</h4>
        <div class="cover-operator-row">
          <label class="cover-field">
            <span>操作者角色（发起权核验）</span>
            <select v-model="operatorRole" data-testid="cover-operator-role">
              <option value="stage_manager">舞监（现场彩排负责人）</option>
              <option value="live_rehearsal_lead">现场彩排负责人</option>
              <option value="planner">策划师（无现场彩排发起权）</option>
              <option value="checkin_staff">节目单报到员</option>
            </select>
          </label>
          <label class="cover-field cover-field--name">
            <span>操作者姓名</span>
            <input v-model="operatorName" data-testid="cover-operator-name" />
          </label>
          <button
            class="btn primary"
            data-testid="cover-auto-start"
            type="button"
            :disabled="busy !== null"
            @click="startAuto"
          >
            {{ busy === 'auto' ? '安排中…' : currentRound ? '用同一轮重试自动补位' : '对这四分钟发起自动补位' }}
          </button>
          <button
            v-if="activeRound"
            class="btn"
            data-testid="cover-retry-round"
            type="button"
            :disabled="busy !== null"
            @click="retryActiveRound"
          >
            超时后重试：取回原回执
          </button>
        </div>
        <p class="cover-hint">
          只有负责现场彩排的舞监/现场彩排负责人可以发起；节目单报到只证明人员到齐，不取得占台资格。
        </p>
        <div v-if="currentRound" class="cover-round-detail" data-testid="cover-round-detail">
          <p><strong>{{ currentRound.id }}</strong> · 状态 {{ currentRound.status }} · 排序策略 {{ currentRound.selection_policy }}</p>
          <p>{{ currentRound.decision_reason }}</p>
          <p v-if="currentRound.failure" class="cover-error-text" data-testid="cover-failure-reason">
            {{ currentRound.failure.reason }}
          </p>
        </div>
      </section>

      <section v-if="page === 'runway' || page === 'console'" class="cover-card cover-action-card">
        <h4>流程彩排领取开场提示</h4>
        <p v-if="currentReceipt">
          回执 <strong>{{ currentReceipt.number }}</strong> 当前状态：{{ currentReceipt.status }}；
          唯一入选组：<strong>{{ currentReceipt.selected_candidate.group_name }}</strong>。
        </p>
        <button
          class="btn primary"
          data-testid="cue-claim-inline"
          type="button"
          :disabled="busy !== null || !currentReceipt"
          @click="claimCue"
        >
          {{ busy === 'cue' ? '派发中…' : currentCue ? '重试领取同一开场提示' : '消费回执并领取开场提示' }}
        </button>
        <p class="cover-hint">
          同一空档只能发出一条有效开场提示；重复领取返回原提示。处理空档后仍接续原下个仪式环节。
        </p>
      </section>

      <section class="cover-card cover-action-card">
        <h4>未获本轮补位的节目：报名下一处空档</h4>
        <p v-if="unselectedCandidate && nextSlot">
          未上台组：<strong data-testid="unselected-group">{{ unselectedCandidate.group_name }}</strong>；
          下一处空档：{{ nextSlot.code }}（{{ nextSlot.start_label }}–{{ nextSlot.end_label }}）；
          下一仪式：{{ nextSlot.next_ceremony.start_label }} {{ nextSlot.next_ceremony.name }}。
          本轮回执的结束时间与下一仪式开场时间可作为衔接核对依据。
        </p>
        <button
          class="btn"
          data-testid="apply-next-slot"
          type="button"
          :disabled="busy !== null || !unselectedCandidate"
          @click="applyNextSlot"
        >
          {{ latestApplication ? '查看/重复报名下一处空档' : '为未上台组报名下一处空档' }}
        </button>
        <div v-if="latestApplication" class="cover-application-detail" data-testid="application-detail">
          <p><strong>{{ latestApplication.number }}</strong> · {{ latestApplication.status }}</p>
          <p>
            预计占用结束：{{ latestApplication.evaluation.occupied_end_label }}；
            下一仪式开场：{{ latestApplication.evaluation.next_ceremony_start_label }}；
            剩余缓冲：{{ latestApplication.evaluation.buffer_label }}。
          </p>
        </div>
      </section>

      <section class="cover-card">
        <h4>缺席、历史与流转记录</h4>
        <ul class="cover-history-list" data-testid="cover-history-list">
          <li v-for="event in [...state.history].reverse()" :key="event.id" :data-testid="`history-${event.id}`">
            <span class="cover-history-id">{{ event.id }}</span>
            <span>
              <strong>{{ event.title }}</strong> · {{ event.status }}<br />
              <small>{{ event.note }}</small>
            </span>
          </li>
        </ul>
      </section>
    </template>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  applyForNextSlot,
  getCoverState,
  issueOpeningCue,
  retryCoverRound,
  startAutoCover,
} from '@/api/cover-service'
import type {
  CoverActionResponse,
  CoverCandidate,
  CoverEvaluation,
  CoverRound,
  CoverState,
} from '@/data/cover'

const props = defineProps<{ page: 'entertainment' | 'runway' | 'console' }>()

const state = ref<CoverState | null>(null)
const loading = ref(false)
const busy = ref<string | null>(null)
const loadError = ref('')
const feedback = ref<{ type: 'success' | 'error'; text: string } | null>(null)
const operatorRole = ref('stage_manager')
const operatorName = ref('沈舞监')
const idempotencyKey = ref(`cover-ui-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`)

const currentSlot = computed(() => {
  const slots = state.value?.slots ?? []
  return slots.find((slot) => slot.id === 'SLOT-1900-GAP04') ?? slots[0] ?? null
})

const nextSlot = computed(() => {
  const slots = state.value?.slots ?? []
  return slots.find((slot) => slot.id === 'SLOT-2030-GAP06') ?? slots[1] ?? slots[0] ?? null
})

const currentRound = computed<CoverRound | null>(() => {
  const rounds = state.value?.rounds ?? []
  const activeId = currentSlot.value?.active_round_id
  return rounds.find((round) => round.id === activeId)
    ?? [...rounds].reverse().find((round) => round.slot_id === currentSlot.value?.id)
    ?? null
})

const activeRound = computed(() => currentRound.value)

const currentReceipt = computed(() => {
  const receipts = state.value?.receipts ?? []
  return [...receipts].reverse().find((receipt) => receipt.slot_id === currentSlot.value?.id) ?? null
})

const currentCue = computed(() => {
  const cues = state.value?.cues ?? []
  return cues.find((cue) => cue.slot_id === currentSlot.value?.id && cue.status === 'valid') ?? null
})

const unselectedCandidate = computed<CoverCandidate | null>(() => {
  const candidates = state.value?.candidates ?? []
  const selectedId = currentRound.value?.selected_candidate_id
  if (selectedId) {
    return candidates.find((candidate) => candidate.id !== selectedId) ?? null
  }
  return candidates.find((candidate) => !candidate.is_original_program) ?? candidates[1] ?? null
})

const latestApplication = computed(() => {
  const applications = state.value?.applications ?? []
  return [...applications].reverse().find(
    (application) => application.candidate_id === unselectedCandidate.value?.id,
  ) ?? null
})

function evaluationFor(candidateId: string): CoverEvaluation | undefined {
  return currentRound.value?.evaluations.find((item) => item.candidate_id === candidateId)
    ?? state.value?.evaluation_previews?.[currentSlot.value?.id ?? '']?.find(
      (item) => item.candidate_id === candidateId,
    )
}

function operatorPayload() {
  return {
    id: 'SM-001',
    name: operatorName.value.trim() || '沈舞监',
    role: operatorRole.value,
  }
}

async function reload() {
  loading.value = true
  loadError.value = ''
  try {
    state.value = await getCoverState()
  } catch (error) {
    loadError.value = error instanceof Error ? error.message : '空档补台状态读取失败'
  } finally {
    loading.value = false
  }
}

async function execute(action: string, operation: () => Promise<CoverActionResponse>) {
  if (busy.value) return
  busy.value = action
  feedback.value = null
  try {
    const result = await operation()
    if (result.state) {
      state.value = result.state
    } else {
      await reload()
    }
    feedback.value = {
      type: result.ok ? 'success' : 'error',
      text: result.message,
    }
  } catch (error) {
    feedback.value = {
      type: 'error',
      text: error instanceof Error ? error.message : '操作失败，请重试',
    }
  } finally {
    busy.value = null
  }
}

function startAuto() {
  if (!currentSlot.value) return
  void execute('auto', () =>
    startAutoCover(currentSlot.value!.id, {
      operator: operatorPayload(),
      idempotency_key: idempotencyKey.value,
    }),
  )
}

function retryActiveRound() {
  if (!activeRound.value) return
  void execute('retry-round', () =>
    retryCoverRound(activeRound.value!.id, operatorPayload()),
  )
}

function claimCue() {
  if (!currentReceipt.value) return
  void execute('cue', () =>
    issueOpeningCue(currentReceipt.value!.id, operatorPayload()),
  )
}

function applyNextSlot() {
  if (!unselectedCandidate.value) return
  void execute('application', () =>
    applyForNextSlot(unselectedCandidate.value!.id, {
      source_round_id: currentRound.value?.id,
      operator: { id: 'CAND-LEAD', name: '未上台组领队', role: 'program_leader' },
    }),
  )
}

onMounted(reload)

// 保留 props 引用，便于后续按页面做更细的权限/文案扩展。
void props
</script>

<style scoped>
.cover-panel {
  margin: 18px 0 24px;
  padding: 18px;
  border: 1px solid var(--border, #cfdbd5);
  border-radius: 14px;
  background: linear-gradient(180deg, #ffffff 0%, #f8faf7 100%);
  box-shadow: 0 10px 30px rgb(25 46 39 / 7%);
}

.cover-panel__head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 14px;
}

.cover-panel__head h3 {
  margin: 0;
  font-size: 21px;
  color: #173c32;
}

.cover-panel__head p {
  margin: 4px 0 0;
  color: var(--muted, #50665e);
  font-size: 13px;
}

.cover-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(320px, 1fr));
  gap: 14px;
  margin-bottom: 14px;
}

.cover-card {
  background: #fff;
  border: 1px solid var(--border, #cfdbd5);
  border-radius: 12px;
  padding: 14px 16px;
  margin-bottom: 14px;
}

.cover-grid .cover-card {
  margin-bottom: 0;
}

.cover-card h4 {
  margin: 0 0 10px;
  font-size: 16px;
  color: #173c32;
}

.cover-dl {
  display: grid;
  grid-template-columns: 92px 1fr;
  gap: 7px 10px;
  margin: 0;
  font-size: 13px;
  line-height: 1.55;
}

.cover-dl dt {
  color: var(--muted, #50665e);
}

.cover-dl dd {
  margin: 0;
  min-width: 0;
}

.cover-badge {
  display: inline-block;
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 700;
  background: #e6ede7;
  color: #344e40;
  border: 1px solid #cfdbd5;
  white-space: nowrap;
}

.cover-badge[data-status='cued'],
.cover-badge[data-status='已确认'],
.cover-badge[data-status='可上台'],
.cover-badge[data-status='合格'] {
  background: #dce9cc;
  color: #163e32;
  border-color: #a9c18d;
}

.cover-badge[data-status='failed'],
.cover-badge[data-status='不可安排'] {
  background: #fde2dd;
  color: #b42318;
  border-color: #f0b4ab;
}

.cover-alert {
  border-radius: 9px;
  padding: 10px 12px;
  margin-bottom: 12px;
  font-size: 13px;
  line-height: 1.6;
}

.cover-alert--success {
  background: #eef7e8;
  border: 1px solid #b9d3a6;
  color: #27501b;
}

.cover-alert--error {
  background: #fdece9;
  border: 1px solid #f0b4ab;
  color: #9b1d12;
}

.cover-loading,
.cover-muted,
.cover-hint {
  color: var(--muted, #50665e);
  font-size: 13px;
  line-height: 1.7;
}

.cover-cue-number {
  margin: 0 0 4px;
  font: 700 22px/1.2 'IBM Plex Mono', monospace;
  color: #9a5b12;
}

.cover-cue-title {
  margin: 0 0 10px;
  font-size: 15px;
}

.cover-continuation {
  margin: 10px 0;
  padding: 9px 10px;
  border-left: 3px solid #ab6e29;
  background: #fbf6ee;
  font-size: 13px;
  line-height: 1.65;
}

.cover-table {
  min-width: 980px;
}

.cover-row-selected {
  background: #f2f8ea;
}

.cover-row-selected td:first-child {
  box-shadow: inset 4px 0 0 #5f8f43;
}

.cover-ok-text {
  color: #27501b;
  font-weight: 700;
}

.cover-error-text {
  color: #b42318;
  font-weight: 700;
}

.cover-blockers {
  margin: 6px 0 0;
  padding-left: 16px;
  color: #b42318;
  font-size: 12px;
  line-height: 1.5;
}

.cover-action-card {
  background: #fbfcf9;
}

.cover-operator-row {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  gap: 10px;
}

.cover-field {
  display: flex;
  flex-direction: column;
  gap: 4px;
  font-size: 12px;
  color: var(--muted, #50665e);
}

.cover-field select,
.cover-field input {
  min-height: 40px;
  border: 1px solid #9eafa4;
  border-radius: 6px;
  padding: 7px 10px;
  font: inherit;
  background: #fff;
  color: #192e27;
}

.cover-field--name input {
  width: 130px;
}

.cover-round-detail,
.cover-application-detail {
  margin-top: 12px;
  padding: 11px 12px;
  border: 1px solid #cfdbd5;
  border-radius: 9px;
  background: #fff;
  font-size: 13px;
  line-height: 1.7;
}

.cover-round-detail p,
.cover-application-detail p {
  margin: 0 0 6px;
}

.cover-history-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: grid;
  gap: 8px;
  max-height: 320px;
  overflow-y: auto;
}

.cover-history-list li {
  display: grid;
  grid-template-columns: 86px 1fr;
  gap: 10px;
  padding: 9px 10px;
  border: 1px solid #e1e8e2;
  border-radius: 8px;
  background: #fbfcf9;
  font-size: 13px;
  line-height: 1.55;
}

.cover-history-id {
  font-family: 'IBM Plex Mono', monospace;
  color: #5f7a6b;
  font-size: 12px;
  padding-top: 1px;
}

@media (max-width: 720px) {
  .cover-panel {
    padding: 13px;
  }

  .cover-operator-row .btn {
    width: 100%;
  }

  .cover-dl {
    grid-template-columns: 76px 1fr;
  }
}
</style>
