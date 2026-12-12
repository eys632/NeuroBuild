import { useId, useState } from 'react';
import type { ReactNode } from 'react';
import {
  Activity, ArrowRight, CircleCheck, CircleX, Cpu, Database, Gauge, HardDrive, History,
  Hourglass, Layers3, MemoryStick, Network, Pause, Play, Radio, Server, Thermometer, Users, Zap,
} from 'lucide-react';
import type { LucideIcon } from 'lucide-react';
import { candidateStates, date, jobLabel, message, post, resultStates, roles, statuses, time } from './api';
import type { AgentEvent, AgentStatus, Job, JobStatus, Monitoring, Operations, Role, Sample } from './api';
import { usePoll } from './hooks';
import SandboxDiagnostics from './SandboxDiagnostics';
import AgentDiagnostics from './AgentDiagnostics';
import { ContractBrief, JobGuidance, MeasuredChanges } from './JobEvidence';

const number = new Intl.NumberFormat('ko-KR', { maximumFractionDigits: 1 });
const sessionStatuses: JobStatus[] = ['running', 'queued', 'completed', 'failed', 'cancelled'];
const eventNames: Record<string, string> = {
  queued: '접수', started: '시작', request: '모델 호출', demo_step: 'DEMO 작업 시작', requirements: '요구 사항', proposal: '설계안',
  review: '검토 의견', revision_request: '수정 요청', validated: '명령 검증', completed: '완료',
  cancelled: '취소', failed: '실패',
  model: '모델 응답', tool: '도구 조회', submit_code: '코드 제출', code: '생성 코드',
  execution: 'VM 실행', validation: '독립 검사', repair: '수정', candidate: 'IFC 후보',
  plan: '작업 계획', finish: '실행 결과', verdict: '후보 판정', approval: '승인', rejection: '거절',
  approved: '승인', rejected: '거절', clarification: '추가 정보 필요', evidence: '검토 근거',
  repair_request: '수정 요청', replay: '기존 제출 재검사', direct_move: '직접 이동',
  diagnostic_reference: '오류 관련 API 안내', contract: '설계 조건', placement_defaults: '배치 기준',
  intent: '요청 해석', survey: '기준 IFC 실측', investigate: '추가 조사', audit: '원문 대조',
  replan: '재계획', assessment: '요구사항별 검토', draft: '검토용 초안',
};

function actor(label?: string | null) {
  if (label === 'design' || label === 'review') return roles[label];
  return label === 'user' ? '사용자' : '오케스트레이터';
}

function measured(value: number | null | undefined, unit: string) {
  return value == null ? '미확인' : `${number.format(value)} ${unit}`;
}

function bytes(value: number | null | undefined) {
  return value == null ? '미확인' : `${number.format(value / 1024 ** 3)} GiB`;
}

function status(value: JobStatus, job?: Job) {
  const tone = job?.candidate?.status === 'draft' || (value === 'failed' && job?.agent_result_status === 'needs_info') ? 'queued' : value;
  return <span className={`status-chip status-${tone}`}>{job ? jobLabel(job) : statuses[value]}</span>;
}

function mode(job: Job) {
  return <span className="quiet-tag">{job.direct_move ? '직접 편집' : job.mode === 'agent' ? 'IFC 에이전트' :
    job.mode === 'demo' ? 'DEMO' : '기존 LLM'}</span>;
}

const checkNames: Record<string, string> = {
  free_placement_has_clear_world_bounds: '기존 객체와 배치 범위 분리', new_envelopes_do_not_overlap: '새 객체 간 배치 범위 분리',
  changed_bytes: 'IFC 변경 여부', schema_preserved: '스키마 유지', units_preserved: '단위 유지',
  exact_new_element_count: '생성 수량', assigned_to_requested_storey: '층 배정',
  all_prior_rooted_objects_preserved: '기존 객체 보존', new_rooted_entities_are_in_scope: '변경 범위',
  one_to_one_class_dimension_shape_position_match: '조건별 객체 대응',
  selection: '선택 객체', same_all_identifiers: '객체 ID 유지',
  selected_0_class: '선택 객체 종류', selected_0_world_translation: '이동량', selected_0_world_orientation: '회전 방향',
  selected_0_world_vertices: '이동 후 형상', attributes_and_other_objects_preserved: '다른 객체 및 속성 보존',
  class: '객체 종류', size: '치수', min: '최소 좌표', centroid: '중심점', volume: '부피', prism: '단면 형상',
  name: '이름', footprint: '평면 범위', above: '기준 높이', inside: '내부 배치', support_bounds: '지지 범위',
  support: '접촉면', cover: '외곽 일치', storey: '소속 층', removed: '삭제 여부', translation: '이동량',
  orientation: '배치 방향', vertices: '형상 보존', one_to_one_additions: '추가 실체별 조건 대응',
  protected_graph: '변경 범위 밖의 IFC 객체·속성·관계 보존',
};

function checkName(key: string) {
  const part = /^(?:product|item)_(\d+)_(.+)$/.exec(key);
  return part ? `객체 ${Number(part[1]) + 1} ${checkNames[part[2]] ?? part[2]}` : checkNames[key] ?? key;
}

function eventText(event: AgentEvent) {
  const data = event.payload;
  if (!data || typeof data !== 'object') return event.summary;
  if (event.kind === 'intent' && 'goal' in data && typeof data.goal === 'string') return data.goal;
  if (event.kind === 'survey' && 'objects' in data && Array.isArray(data.objects) &&
      'total' in data && typeof data.total === 'number' && 'offset' in data && typeof data.offset === 'number') {
    return data.total ? `전체 ${data.total}개 중 ${data.offset + 1}~${data.offset + data.objects.length}번 객체 · 월드 좌표(m)` : '현재 실측한 객체 없음';
  }
  if (event.kind === 'investigate') {
    const scope = 'scope' in data && data.scope === 'candidate' ? '후보 IFC' : '기준 IFC';
    const result = 'status' in data && data.status === 'succeeded' ? '조사 완료' : '조사 실패';
    return `${scope} · ${result} · 모델이 작성한 조사 결과는 참고 자료입니다.`;
  }
  if (event.kind === 'replan' && 'reason' in data && typeof data.reason === 'string') return data.reason;
  if ('finding' in data && typeof data.finding === 'string' && data.finding) {
    const action = 'action' in data ? data.action : null;
    const decision = action === 'passed' ? '확인 가능한 조건 충족' : action === 'needs_info' ? '추가 정보 필요' :
      action === 'revise' ? '수정 요청' : action === 'accept' ? '검토 통과' :
      action === 'clarify' ? '추가 정보 필요' : action === 'draft' ? '초안 검토' : action === 'mismatch' ? '요청 불일치' :
      action === 'reject' ? '반려' : action === 'replan' ? '재계획 요청' : action === 'agree' ? '원문 대조 통과' :
      action === 'expert' ? '전문가 검토 필요' : '요구사항';
    if (event.kind === 'assessment') return '종합 판정 · ' + decision;
    if (event.kind === 'review') return '검토 모델 의견 · ' + decision + ' · ' + data.finding;
    return `${decision} · ${data.finding}`;
  }
  if (event.kind === 'code' && 'code_sha256' in data && typeof data.code_sha256 === 'string')
    return `Python 제출 · SHA-256 ${data.code_sha256.slice(0, 12)}…`;
  if (event.kind === 'model' && 'tokens_per_second' in data && typeof data.tokens_per_second === 'number')
    return measured(data.tokens_per_second, '토큰/초');
  if (event.kind === 'tool' && 'name' in data && typeof data.name === 'string') return data.name;
  if (event.kind === 'contract' && 'contract' in data && data.contract && typeof data.contract === 'object' &&
    'summary' in data.contract && typeof data.contract.summary === 'string') return data.contract.summary;
  if (event.kind === 'validation' && 'passed' in data) {
    if ('unverified' in data && Array.isArray(data.unverified) && data.unverified.length)
      return '미검증 · ' + data.unverified.join(' ');
    if (data.passed === true) return '독립 검사 통과';
    if ('evaluation_error' in data && data.evaluation_error) return '검사 오류 · 상세 기록을 확인하세요.';
    if ('checks' in data && data.checks && typeof data.checks === 'object') {
      const failed = Object.entries(data.checks).filter(([, passed]) => passed !== true).map(([key]) => checkName(key));
      if (failed.length) return '조건 미충족 · ' + failed.join(', ');
    }
    return '검증 미통과';
  }
  if ('error' in data && typeof data.error === 'string' && data.error) return data.error;
  if ('status' in data && typeof data.status === 'string') {
    if (data.status === 'passed') return '독립 검사 통과';
    if (data.status === 'succeeded') return '실행 완료';
    return resultStates[data.status] ?? data.status;
  }
  return event.summary;
}

function heading(icon: LucideIcon, category: string, title: string, description: string, actions?: ReactNode) {
  const Icon = icon;
  return <div className="page-heading">
    <div><div className="section-path"><Icon size={15} /> {category}</div><h1>{title}</h1><p className="page-description">{description}</p></div>
    {actions}
  </div>;
}

function PanelHeader({ icon: Icon, title, children }: { icon: LucideIcon; title: string; children?: ReactNode }) {
  return <header className="panel-header"><div className="panel-title"><Icon size={17} /><h2>{title}</h2></div>{children}</header>;
}

function MetricCard({ icon: Icon, label, value, detail }: { icon: LucideIcon; label: string; value: ReactNode; detail?: ReactNode }) {
  return <article className="panel metric-card">
    <div className="panel-title"><Icon size={16} /><h2>{label}</h2></div>
    <div className="metric-value">{value}</div>
    {detail && <div className="metric-detail">{detail}</div>}
  </article>;
}

interface CollaborationProps {
  jobs?: Job[];
  error?: string;
  selectedId: string | null;
  onSelect: (id: string | null) => void;
}

export function CollaborationPage({ jobs, error, selectedId, onSelect }: CollaborationProps) {
  const available = jobs?.filter(job => job.authorized !== false);
  const id = available?.find(job => job.id === selectedId)?.id ?? available?.[0]?.id ?? null;
  const details = usePoll<Job>(id ? `/jobs/${encodeURIComponent(id)}` : null, 1200);
  const telemetry = usePoll<Monitoring>('/monitoring', 5000);
  const job = details.data ?? jobs?.find(item => item.id === id);
  const seen = job?.events ?? [];
  const selector = <label className="job-select">
    <span>협업 작업</span>
    <select className="field" value={id ?? ''} onChange={event => onSelect(event.target.value || null)} disabled={!available?.length}>
      {!available?.length && <option value="">작업 선택</option>}
      {available?.map(item => <option value={item.id} key={item.id}>{item.prompt.length > 43 ? `${item.prompt.slice(0, 43)}…` : item.prompt} · {date(item.created_at)}</option>)}
    </select>
  </label>;

  return <main className="main admin-main admin-stack">
    {heading(Network, '관제 및 운영', 'AI 협업 관제실', '두 부서의 요구 사항, 설계안, 검토와 수정 요청을 작업별로 확인합니다.', selector)}
    {(error || details.error) && <div className="feedback feedback-error" role="alert">{details.error || error}</div>}
    {!job?.direct_move && <div className="agent-grid">
      {(['design', 'review'] as const).map(role => <AgentCard key={role} role={role} job={job}
        configuredModel={telemetry.data?.models.find(model => model.role === role)?.name ?? null} />)}
    </div>}
    <section className="panel">
      <PanelHeader icon={History} title="협업 타임라인">{job && <div className="actions">{mode(job)}{status(job.status, job)}</div>}</PanelHeader>
      {job ? <>
        <div className="event-content">
          <strong>{job.prompt}</strong>
          <span className="muted">기준 Revision {job.base_revision} · {date(job.created_at)}</span>
          {job.selected_object_id && <code className="object-id">요청 시 선택한 객체 {job.selected_object_id}</code>}
          {job.candidate && <code className="object-id">기준 IFC SHA-256 {job.candidate.base_sha256}</code>}
          {job.candidate && <p>IFC {candidateStates[job.candidate.status]} · SHA-256 <code>{job.candidate.sha256}</code></p>}
          {job.mode === 'demo' && <p className="muted">고정 예제 시나리오입니다. 모델 호출 없이 요구 사항 전달과 검토를 재현합니다.</p>}
          {job.contract && <><ContractBrief plan={job.contract} />
            <code className="object-id">설계 조건 SHA-256 {job.contract.sha256}</code></>}
          <JobGuidance job={job} />
          {job.candidate && <MeasuredChanges candidate={job.candidate} />}
          {job.error && <details className="event-details"><summary>상세 오류</summary><pre>{job.error}</pre></details>}
        </div>
        {seen.length > 0 ? <ol className="event-list">{seen.map(event => <TimelineEvent key={event.id} event={event} />)}</ol>
          : <div className="empty-state">협업 기록을 불러오는 중입니다.</div>}
      </> : <div className="empty-state">설계 작업실에서 AI 요청을 보내면 여기에 작업 기록이 표시됩니다.</div>}
    </section>
  </main>;
}

function AgentCard({ role, job, configuredModel }: { role: Role; job?: Job; configuredModel: string | null }) {
  const calls = job?.model_calls?.[role] ?? 0;
  const ownEvents = job?.events?.filter(event => event.role === role) ?? [];
  const model = ownEvents.find(event => event.model)?.model ?? (job?.mode === 'agent' ? null : configuredModel);
  const current = ownEvents.at(-1);
  const latestResult = ownEvents.filter(event => ['intent', 'investigate', 'audit', 'assessment', 'replan', 'requirements', 'contract', 'proposal', 'review', 'revision_request', 'failed', 'code', 'submit_code', 'repair'].includes(event.kind)).at(-1);
  const latestIncoming = job?.events?.filter(event => event.recipient === role &&
    ['intent', 'survey', 'investigate', 'audit', 'assessment', 'replan', 'requirements', 'contract', 'proposal', 'revision_request', 'repair_request', 'review', 'evidence'].includes(event.kind)).at(-1);
  const pending = current?.kind === 'request' || current?.kind === 'demo_step';
  const phase: JobStatus = job && (pending || job.status === 'failed' || job.status === 'cancelled')
    ? job.status : current?.kind === 'failed' ? 'failed' : current ? 'completed' : 'queued';
  const startedAt = ownEvents[0]?.timestamp;
  const endedAt = current && (pending ? job?.finished_at : current.timestamp);
  const icon = role === 'design' ? Layers3 : Network;

  return <section className="panel agent-card">
    <PanelHeader icon={icon} title={roles[role]}>
      {job?.candidate?.status === 'draft' || (phase === 'failed' && job?.status === 'failed') ? status(phase, job) :
        <span className={`status-chip status-${phase}`}>{phase === 'failed' || phase === 'cancelled' ? '요청 ' + statuses[phase] :
          current ? statuses[phase] : '대기'}</span>}
    </PanelHeader>
    <dl className="agent-meta">
      <div><dt>연결 모델</dt><dd>{job?.mode === 'demo' ? 'DEMO 고정 시나리오' : model ?? '미설정'}</dd></div>
      <div><dt>작업</dt><dd>{current ? eventNames[current.kind] ?? current.kind : '—'}</dd></div>
      <div><dt>모델 호출</dt><dd>{job ? `${calls}회` : '—'}</dd></div>
      <div><dt>시작 · 종료</dt><dd>{time(startedAt)} · {time(endedAt)}</dd></div>
      <div><dt>최근 업무 전달</dt><dd>{latestIncoming ? eventText(latestIncoming) : '—'}</dd></div>
      <div><dt>최근 제출 결과</dt><dd>{latestResult ? eventText(latestResult) : '—'}</dd></div>
    </dl>
  </section>;
}

type PublicFields = Record<string, unknown>;
const record = (value: unknown): value is PublicFields => !!value && typeof value === 'object' && !Array.isArray(value);
const evidence = (value: unknown) => {
  if (value == null || value === '') return '기록 없음';
  if (typeof value === 'string') return value;
  return JSON.stringify(value);
};

const strings = (value: unknown): string[] => Array.isArray(value)
  ? value.filter((v): v is string => typeof v === 'string' && !!v) : [];
const vector = (value: unknown) => Array.isArray(value) && value.length &&
  value.every(n => typeof n === 'number' && Number.isFinite(n)) ? value.join(' · ') + ' m' : null;
const supportedByMeasurement = (facts: PublicFields) => facts.status === 'supported' && strings(facts.checks).length > 0 &&
  record(facts.values) && Array.isArray(facts.values.objects) && facts.values.objects.some(record);

function Measurement({ item }: { item: PublicFields }) {
  const op = item.op === 'edit' ? '수정' : item.op === 'delete' ? '삭제' : item.op === 'add' || item.size_m ? '추가' : '대상';
  const rename = typeof item.original_name === 'string' && item.original_name !== item.name;
  const details = [
    ['크기 XYZ', vector(item.size_m)], ['최소 XYZ', vector(item.min_m)],
    ['이동 XYZ', vector(item.translation_m)], ['배치 원점 XYZ', vector(item.origin_m)],
    ['Z축 회전', typeof item.rotation_delta_z_deg === 'number' ? item.rotation_delta_z_deg + '°' : null],
    ['체적', typeof item.volume_m3 === 'number' ? item.volume_m3 + ' ㎥' : null],
    ['접촉 면적', typeof item.xy_contact_m2 === 'number' ? item.xy_contact_m2 + ' ㎡' : null],
    ['접촉면 높이 차이', typeof item.gap_m === 'number' ? item.gap_m + ' m' : null],
  ];
  return <div className="requirement-object">
    <b>{op} · {evidence(item.ifc_class)}</b> · {rename && <>{evidence(item.original_name)} → </>}{evidence(item.name)}
    <div className="requirement-quantities">
      {details.map(([key, value]) => value && <span key={key}>{key} <b>{value}</b></span>)}
    </div>
    <code className="object-id">GlobalId {evidence(item.guid)}</code>
  </div>;
}

function IndependentEvidence({ facts }: { facts: PublicFields }) {
  const checks = strings(facts.checks);
  const identifiers = strings(facts.guids);
  const values = record(facts.values) ? facts.values : {};
  const items = Array.isArray(values.objects) ? values.objects.filter(record) : [];
  const gaps = vector(values.adjacent_gaps_m);
  const supported = supportedByMeasurement(facts);
  const mismatch = facts.status === 'mismatch';
  return <div className="requirement-measurements">
    <b>독립 검사</b>{' '}
    <span className={'status-chip status-' + (supported ? 'completed' : mismatch ? 'failed' : 'queued')}>
      {supported ? '실측 근거 있음' : mismatch ? '실측 불일치' : '미검증'}
    </span>
    {items.length > 0 ? <Measurement item={items[0]} /> : <p>연결된 객체 실측값이 없습니다.</p>}
    {items.length > 1 && <details className="event-details">
      <summary>나머지 {items.length - 1}개 객체 실측값</summary>
      {items.slice(1).map((item, index) => <Measurement key={index} item={item} />)}
    </details>}
    {gaps && <p>인접 간격 · {gaps}</p>}
    <details className="event-details">
      <summary>검사 ID {checks.length}건 · 대상과 참조 GlobalId {identifiers.length}개 · 전체 실측값</summary>
      <ul>{checks.map(key => <li key={key}>{checkName(key)} · <code>{key}</code></li>)}</ul>
      {identifiers.map(id => <code className="object-id" key={id}>{id}</code>)}
      <pre>{JSON.stringify(values, null, 2)}</pre>
    </details>
  </div>;
}

function RequirementResults({ rows }: { rows: unknown[] }) {
  return <div className="requirements-evidence">
    {rows.filter(record).map((row, index) => {
      const facts = record(row.evidence) ? row.evidence : null;
      const mismatch = row.status === 'mismatch' || facts?.status === 'mismatch';
      const met = row.status === 'met' && facts && supportedByMeasurement(facts);
      return <section key={index}>
        <div><span className={`status-chip status-${met ? 'completed' : mismatch ? 'failed' : 'queued'}`}>
          {met ? '충족' : mismatch ? '불일치' : '미검증'}</span> <b>{evidence(row.requirement)}</b></div>
        <dl>
          <dt>출처</dt><dd>{evidence(row.source)}</dd>
          <dt>검사 방법</dt><dd>{evidence(row.method)}</dd>
        </dl>
        {facts ? <IndependentEvidence facts={facts} /> : <p>항목별 독립 실측 기록이 없습니다.</p>}
        <dl>
          <dt>검토 모델 의견</dt><dd>{evidence(row.observed)}</dd>
          <dt>검사 한계</dt><dd>{evidence(facts?.limit || row.limit)}</dd>
        </dl>
      </section>;
    })}
    <p>각 항목의 표시는 종합 판정입니다. 검토 모델의 의견은 해석이며, 구조 안전과 법규·시공 적합성은 별도 검토가 필요합니다.</p>
  </div>;
}

function EventEvidence({ kind, data }: { kind: string; data: PublicFields }) {
  if (kind === 'survey' && Array.isArray(data.objects)) {
    const offset = typeof data.offset === 'number' ? data.offset : 0;
    const levels = new Map((Array.isArray(data.levels) ? data.levels.filter(record) : [])
      .map(level => [level.guid, level.name || level.guid]));
    const bounds = (v: unknown) => Array.isArray(v) ? v.map(evidence).join(', ') : '미측정';
    return <details className="event-details">
      <summary>조회한 IFC 객체와 배치</summary>
      <div className="table-scroll"><table>
        <thead><tr><th>객체와 GlobalId</th><th>IFC 분류</th><th>층</th><th>최소 XYZ (m)</th><th>최대 XYZ (m)</th></tr></thead>
        <tbody>{data.objects.filter(record).map((obj, index) => <tr key={index}>
          <td>E{offset + index} · {evidence(obj.name)}<code className="object-id">{evidence(obj.guid)}</code></td>
          <td>{evidence(obj.type)}</td><td>{evidence(levels.get(obj.storey) ?? obj.storey)}</td>
          <td>{bounds(obj.min)}</td><td>{bounds(obj.max)}</td>
        </tr>)}</tbody>
      </table></div>
    </details>;
  }
  if (kind === 'assessment' && Array.isArray(data.requirements)) return <RequirementResults rows={data.requirements} />;
  if (kind === 'review' && Array.isArray(data.assessments)) {
    return <details className="event-details">
      <summary>검토 모델의 항목별 판단</summary>
      <ol>{data.assessments.filter(record).map((row, i) => <li key={i}>
        {row.status === 'met' ? '충족' : row.status === 'mismatch' ? '불일치' : '미검증'} · {evidence(row.observed)}
      </li>)}</ol>
    </details>;
  }
  if (kind === 'investigate' || kind === 'code') {
    const inquiry = kind === 'investigate';
    return <>
      {typeof data.source === 'string' && <details className="event-details" data-source={kind}>
        <summary>{inquiry ? '조사용 코드 보기' : '생성된 Python 코드'}</summary>
        {!inquiry && data.environment === 'general-3' && <p>공통 실행기가 격리 VM 안에서 IFC를 열어 model, s 및 검토된 items를 준비하고 아래 코드가 수정한 모델을 저장합니다. 설계 코드는 모델이 작성했습니다.</p>}
        <pre>{data.source}</pre>
      </details>}
      {inquiry && <details className="event-details">
        <summary>조사 결과와 오류</summary><pre>{evidence(data.error || data.observation)}</pre>
      </details>}
    </>;
  }
  if (kind === 'execution' && (data.stdout || data.stderr || data.error)) {
    return <details className="event-details">
      <summary>설계 코드 실행 출력</summary>
      <pre>{[data.stdout, data.stderr, data.error].filter(Boolean).map(evidence).join('\n')}</pre>
    </details>;
  }
  if (kind === 'validation' && record(data.checks)) {
    return <details className="event-details">
      <summary>독립 검사 항목별 결과</summary>
      <ul>{Object.entries(data.checks).map(([name, ok]) =>
        <li key={name}>{checkName(name)} · {ok === true ? '통과' : ok === false ? '미통과' : '미검증'}</li>)}</ul>
    </details>;
  }
  return null;
}

function TimelineEvent({ event }: { event: AgentEvent }) {
  const payload = event.payload;
  const elapsed = event.duration_ms ?? (record(payload) && typeof payload.duration_ms === 'number' ? payload.duration_ms : null);
  return <li className="event-item">
    <time className="event-rail" dateTime={event.timestamp}>{time(event.timestamp)}</time>
    <article className="event-body">
      <header className="event-header">
        <span className="quiet-tag">{event.kind === 'request' && event.sender === 'system' ? '작업 요청' : eventNames[event.kind] ?? event.kind}</span>
        <strong>{actor(event.sender)}</strong><ArrowRight size={13} aria-hidden="true" /><span>{actor(event.recipient)}</span>
        {event.proposal_version != null && event.proposal_version > 0 && <span className="revision-tag">설계안 {event.proposal_version}</span>}
        {event.model && <span className="quiet-tag">{event.model}</span>}
      </header>
      <p>{eventText(event)}{elapsed != null && <small className="muted"> · {measured(elapsed, 'ms')}</small>}</p>
      {record(payload) && <EventEvidence kind={event.kind} data={payload} />}
      {payload != null && <details className="event-details">
        <summary>구조화된 업무 결과</summary><pre>{JSON.stringify(payload, null, 2)}</pre>
      </details>}
    </article>
  </li>;
}

export function MonitoringPage({ agent, operations }: { agent?: AgentStatus; operations?: Operations }) {
  const results = usePoll<Monitoring>('/monitoring', 3000);
  const data = results.data;
  return <main className="main admin-main admin-stack">
    {heading(Server, '관제 및 운영', '서버 및 모델 관제실', '로컬 호스트의 하드웨어 지표와 Ollama 모델 상태를 확인합니다.',
      <span className="quiet-tag">{data ? `마지막 수집 ${time(data.timestamp)}` : '수집 대기'}</span>)}
    {results.error && <div className="feedback feedback-error" role="alert">{results.error}</div>}
    <div className="admin-metrics monitor-metrics">
      <MetricCard icon={Cpu} label="CPU 사용률" value={measured(data?.cpu_percent, '%')} />
      <MetricCard icon={Gauge} label="GPU 사용률" value={measured(data?.gpu_percent, '%')} />
      <MetricCard icon={MemoryStick} label="시스템 RAM" value={bytes(data?.ram_used)} detail={`전체 ${bytes(data?.ram_total)}`} />
      <MetricCard icon={Layers3} label="GPU VRAM" value={bytes(data?.gpu_memory_used)} detail={`전체 ${bytes(data?.gpu_memory_total)}`} />
      <MetricCard icon={Thermometer} label="GPU 온도" value={measured(data?.gpu_temperature, '°C')} />
      <MetricCard icon={Zap} label="GPU 소비전력" value={measured(data?.gpu_power, 'W')} />
      <MetricCard icon={HardDrive} label="저장공간 사용량" value={bytes(data?.disk_used)} detail={`전체 ${bytes(data?.disk_total)}`} />
      <MetricCard icon={Hourglass} label="대기열" value={operations ? `${operations.counts.queued}건` : '미확인'}
        detail={operations && `실행 중 ${operations.counts.running}건`} />
      <MetricCard icon={Radio} label="서버 가동 상태" value={results.error ? '연결 끊김' : data ? '가동 중' : '확인 중'}
        detail={data && !results.error ? `가동 시간 ${uptime(data.uptime_seconds)}` : undefined} />
    </div>
    <section className="panel">
      <PanelHeader icon={Activity} title="최근 자원 사용률"><span className="quiet-tag">3초 간격</span></PanelHeader>
      <ResourceChart history={data?.history ?? []} />
    </section>
    <section className="panel table-panel">
      <PanelHeader icon={Layers3} title="Ollama 모델" />
      {agent?.enabled && <p className="event-content">IFC 에이전트 · 설계 {agent.models.design || '미설정'} · 검토 {agent.models.review || '미설정'}</p>}
      <div className="table-scroll"><table>
        <thead><tr><th>담당 역할</th><th>모델</th><th>설치</th><th>메모리 상주</th><th>실제 추론</th><th>요청 상태</th><th>최근 응답</th><th>토큰 처리량</th><th>오류</th></tr></thead>
        <tbody>{data?.models.map(model => <tr key={model.role}>
          <td><strong>{roles[model.role]}</strong></td><td>{model.name || '미설정'}</td>
          <td>{indicator(model.available, '설치됨', '미설치')}</td><td>{indicator(model.resident, '상주', '비상주')}</td>
          <td>{indicator(model.inferring, '추론 중', '대기')}</td><td>{requestState(model.request_state)}</td>
          <td>{measured(model.recent_latency_ms, 'ms')}</td><td>{measured(model.tokens_per_second, '토큰/초')}</td>
          <td>{model.error || '—'}</td>
        </tr>)}</tbody>
      </table></div>
      {!data && <div className="empty-state">모델 상태를 불러오는 중입니다.</div>}
      <p className="event-content muted">추론 표시는 NeuroBuild가 Ollama 응답을 수신하며 관측한 상태입니다.</p>
    </section>
    <AgentDiagnostics />
    <SandboxDiagnostics scoped={agent?.enabled} />
  </main>;
}

function uptime(seconds: number) {
  const hours = Math.floor(seconds / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  if (hours) return `${hours}시간 ${minutes}분`;
  return minutes ? `${minutes}분 ${seconds % 60}초` : `${seconds}초`;
}

function indicator(value: boolean | null, positive: string, negative: string) {
  return value == null ? '미확인' : value ? positive : negative;
}

function requestState(value?: string) {
  if (value === 'running') return status('running');
  if (value === 'error') return status('failed');
  return value === 'idle' ? '대기' : '미확인';
}

const series: { key: 'cpu_percent' | 'gpu_percent' | 'ram_percent'; name: string; color: string }[] = [
  { key: 'cpu_percent', name: 'CPU', color: '#5575ed' },
  { key: 'gpu_percent', name: 'GPU', color: '#058c88' },
  { key: 'ram_percent', name: 'RAM', color: '#aa621a' },
];

function ResourceChart({ history }: { history: Sample[] }) {
  const id = useId();
  if (history.length === 0) return <div className="empty-state">자원 지표를 수집하고 있습니다.</div>;
  const left = 50;
  const right = 870;
  const top = 15;
  const bottom = 175;
  const start = Date.parse(history[0].timestamp);
  const end = Date.parse(history[history.length - 1].timestamp);
  const x = (timestamp: string) => end > start ? left + (right - left) * (Date.parse(timestamp) - start) / (end - start) : right;
  const y = (value: number) => bottom - (bottom - top) * Math.min(100, Math.max(0, value)) / 100;

  return <figure className="monitor-chart">
    <svg className="chart-svg" viewBox="0 0 900 207" role="img" aria-labelledby={`${id}-title ${id}-desc`}>
      <title id={`${id}-title`}>최근 CPU, GPU 및 RAM 사용률</title>
      <desc id={`${id}-desc`}>{series.map(item => `${item.name} ${measured(history.at(-1)?.[item.key], '%')}`).join(', ')}</desc>
      {[0, 25, 50, 75, 100].map(tick => <g key={tick}>
        <line className="chart-grid" x1={left} y1={y(tick)} x2={right} y2={y(tick)} stroke="#e0e6ef" />
        <text className="chart-label" x={left - 9} y={y(tick) + 4} textAnchor="end" fill="currentColor" fontSize="11">{tick}%</text>
      </g>)}
      {series.map(({ key, color }) => {
        let drawing = false;
        const segments = history.map(sample => {
          const value = sample[key];
          if (value == null) { drawing = false; return ''; }
          const point = `${drawing ? 'L' : 'M'}${x(sample.timestamp)} ${y(value)}`;
          drawing = true;
          return point;
        });
        const latest = history.filter(sample => sample[key] != null).at(-1);
        return <g key={key}>
          <path className="chart-line" d={segments.join(' ')} fill="none" stroke={color} strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" />
          {latest && <circle cx={x(latest.timestamp)} cy={y(latest[key]!)} r="3.5" fill={color} />}
        </g>;
      })}
      {start !== end && <text className="chart-label" x={left} y={197} fill="currentColor" fontSize="11">{time(history[0].timestamp)}</text>}
      <text className="chart-label" x={right} y={197} textAnchor="end" fill="currentColor" fontSize="11">{time(history.at(-1)!.timestamp)}</text>
    </svg>
    <figcaption className="chart-legend">{series.map(item => <span key={item.key}>
      <span aria-hidden="true" style={{ color: item.color }}>● </span>{item.name} {measured(history.at(-1)?.[item.key], '%')}
    </span>)}</figcaption>
  </figure>;
}

interface OperationsProps {
  operations?: Operations;
  jobs?: Job[];
  error?: string;
  session: string;
  onChange: () => void;
  onJob: (id: string) => void;
}

const counterIcons: Record<JobStatus, LucideIcon> = {
  queued: Hourglass, running: Activity, completed: CircleCheck, failed: CircleX, cancelled: Pause,
};

export function OperationsPage({ operations, jobs, error, session, onChange, onJob }: OperationsProps) {
  const [busy, setBusy] = useState<string | null>(null);
  const [issue, setIssue] = useState('');
  const effectivePause = operations?.paused;

  async function update(action: string, operation: () => Promise<unknown>) {
    setIssue('');
    setBusy(action);
    try {
      await operation();
    } catch (failure) {
      setIssue(message(failure));
    } finally {
      onChange();
      setBusy(null);
    }
  }

  async function togglePause() {
    await post<Operations>('/operations/pause', { paused: !effectivePause });
  }

  const pauseAction = <button type="button" className={effectivePause ? 'button primary' : 'button'}
    disabled={busy !== null || effectivePause == null} onClick={() => void update('pause', togglePause)}>
    {effectivePause ? <Play size={16} /> : <Pause size={16} />}{effectivePause ? '신규 요청 재개' : '신규 요청 일시 중지'}
  </button>;

  return <main className="main admin-main admin-stack">
    {heading(Activity, '관제 및 운영', '서비스 운영 관리', '현재 로컬 세션, 요청 상태와 실행 이력을 확인합니다.', pauseAction)}
    {(error || issue) && <div className="feedback feedback-error" role="alert">{issue || error}</div>}
    <div className="admin-metrics">
      <MetricCard icon={Database} label="전체 요청" value={operations?.counts.total ?? '—'} />
      {sessionStatuses.map(key => <MetricCard key={key} icon={counterIcons[key]} label={statuses[key]} value={operations?.counts[key] ?? '—'} />)}
    </div>
    <section className="panel table-panel">
      <PanelHeader icon={Users} title="현재 접속 세션"><span className="quiet-tag">{operations?.sessions.length ?? '—'}개</span></PanelHeader>
      <p className="event-content muted">로컬 브라우저 세션입니다. IFC 후보는 요청한 브라우저에서 승인하거나 거절할 수 있습니다.</p>
      <div className="table-scroll"><table>
        <thead><tr><th>세션 ID</th><th>최근 접속 확인</th><th>접속 구분</th></tr></thead>
        <tbody>{operations?.sessions.map(item => <tr key={item.id}>
          <td className="session-id">{item.id}</td><td>{date(item.last_seen)}</td><td>{item.id === session ? '현재 브라우저 세션' : '로컬 브라우저 세션'}</td>
        </tr>)}</tbody>
      </table></div>
      {!operations?.sessions.length && <div className="empty-state">{operations ? '최근 접속이 확인된 세션이 없습니다.' : '접속 세션을 불러오는 중입니다.'}</div>}
    </section>
    <section className="panel table-panel">
      <PanelHeader icon={History} title="요청 이력"><span className={`status-chip status-${effectivePause ? 'queued' : 'completed'}`}>
        {effectivePause == null ? '확인 중' : effectivePause ? '신규 요청 일시 중지' : '신규 요청 접수 중'}
      </span></PanelHeader>
      <div className="table-scroll"><table>
        <thead><tr><th>요청</th><th>모드</th><th>상태</th><th>접수</th><th>종료</th><th>관리</th></tr></thead>
        <tbody>{jobs?.map(job => <tr key={job.id} data-job={job.authorized === false ? undefined : job.id}>
          <td>{job.authorized === false ? '다른 브라우저의 요청' : <button className="table-link" type="button" onClick={() => onJob(job.id)}>{job.prompt}</button>}</td>
          <td>{mode(job)}</td><td>{status(job.status, job)}</td><td>{date(job.created_at)}</td><td>{date(job.finished_at)}</td>
          <td>{job.authorized !== false && (job.status === 'running' || job.status === 'queued') && <button className="button small" type="button" disabled={busy !== null}
            onClick={() => void update(job.id, () => post<Job>(`/jobs/${encodeURIComponent(job.id)}/cancel`, {}))}>작업 취소</button>}</td>
        </tr>)}</tbody>
      </table></div>
      {!jobs?.length && <div className="empty-state">{jobs ? '아직 처리 이력이 없습니다.' : '요청 이력을 불러오는 중입니다.'}</div>}
    </section>
  </main>;
}
