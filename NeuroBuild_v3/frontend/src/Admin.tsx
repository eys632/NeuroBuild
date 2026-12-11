import { useId, useState } from 'react';
import type { ReactNode } from 'react';
import {
  Activity, ArrowRight, CircleCheck, CircleX, Cpu, Database, Gauge, HardDrive, History,
  Hourglass, Layers3, MemoryStick, Network, Pause, Play, Radio, Server, Thermometer, Users, Zap,
} from 'lucide-react';
import type { LucideIcon } from 'lucide-react';
import { candidateStates, date, jobLabel, message, post, roles, statuses, time } from './api';
import type { AgentEvent, AgentStatus, Job, JobStatus, Monitoring, Operations, Role, Sample } from './api';
import { usePoll } from './hooks';
import SandboxDiagnostics from './SandboxDiagnostics';
import AgentDiagnostics from './AgentDiagnostics';
import { ContractBrief, JobGuidance } from './JobEvidence';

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
  const tone = value === 'failed' && job?.agent_result_status === 'needs_info' ? 'queued' : value;
  return <span className={`status-chip status-${tone}`}>{job ? jobLabel(job) : statuses[value]}</span>;
}

function mode(job: Job) {
  return <span className="quiet-tag">{job.direct_move ? '직접 편집' : job.mode === 'agent' ? 'IFC 에이전트' :
    job.mode === 'demo' ? 'DEMO' : '기존 LLM'}</span>;
}

const checkNames: Record<string, string> = {
  free_placement_has_clear_world_bounds: '기존 객체와 배치 범위 겹침', new_envelopes_do_not_overlap: '새 객체 간 배치 범위 겹침',
  changed_bytes: 'IFC 변경 여부', schema_preserved: '스키마 유지', units_preserved: '단위 유지',
  exact_new_element_count: '생성 수량', assigned_to_requested_storey: '층 배정',
  all_prior_rooted_objects_preserved: '기존 객체 보존', new_rooted_entities_are_in_scope: '변경 범위',
  one_to_one_class_dimension_shape_position_match: '조건별 객체 대응',
  selection: '선택 객체', same_all_identifiers: '객체 ID 유지',
  selected_0_class: '선택 객체 종류', selected_0_world_translation: '이동량', selected_0_world_orientation: '회전 방향',
  selected_0_world_vertices: '이동 후 형상', attributes_and_other_objects_preserved: '다른 객체 및 속성 보존',
  class: '객체 종류', size: '치수', min: '최소 좌표', centroid: '중심점', volume: '부피', prism: '단면 형상',
  name: '이름', footprint: '평면 범위', above: '기준 높이', inside: '내부 배치', support_bounds: '지지 범위',
};

function checkName(key: string) {
  const part = /^product_(\d+)_(.+)$/.exec(key);
  return part ? `객체 ${Number(part[1]) + 1} ${checkNames[part[2]] ?? part[2]}` : checkNames[key] ?? key;
}

function eventText(event: AgentEvent) {
  const data = event.payload;
  if (!data || typeof data !== 'object') return event.summary;
  if ('finding' in data && typeof data.finding === 'string' && data.finding) {
    const action = 'action' in data ? data.action : null;
    const decision = action === 'revise' ? '수정 요청' : action === 'accept' ? '검토 통과' :
      action === 'clarify' ? '추가 정보 필요' : '요구사항';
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
    if (data.passed === true) return '검증 통과';
    if ('unverified' in data && Array.isArray(data.unverified) && data.unverified.length)
      return '미검증 · ' + data.unverified.join(' ');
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
    return data.status;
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
          {job.candidate && <p>IFC {candidateStates[job.candidate.status]} · SHA-256 <code>{job.candidate.sha256}</code></p>}
          {job.mode === 'demo' && <p className="muted">고정 예제 시나리오입니다. 모델 호출 없이 요구 사항 전달과 검토를 재현합니다.</p>}
          {job.contract && <><ContractBrief plan={job.contract} />
            <code className="object-id">설계 조건 SHA-256 {job.contract.sha256}</code></>}
          <JobGuidance job={job} />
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
  const ownEvents = job?.events.filter(event => event.role === role) ?? [];
  const model = ownEvents.find(event => event.model)?.model ?? (job?.mode === 'agent' ? null : configuredModel);
  const current = ownEvents.at(-1);
  const latestResult = ownEvents.filter(event => ['requirements', 'contract', 'proposal', 'review', 'revision_request', 'failed', 'code', 'submit_code', 'repair'].includes(event.kind)).at(-1);
  const latestIncoming = job?.events.filter(event => event.recipient === role &&
    ['requirements', 'contract', 'proposal', 'revision_request', 'repair_request', 'review', 'evidence'].includes(event.kind)).at(-1);
  const pending = current?.kind === 'request' || current?.kind === 'demo_step';
  const phase: JobStatus = job && (pending || job.status === 'failed' || job.status === 'cancelled')
    ? job.status : current?.kind === 'failed' ? 'failed' : current ? 'completed' : 'queued';
  const startedAt = ownEvents[0]?.timestamp;
  const endedAt = current && (pending ? job?.finished_at : current.timestamp);
  const icon = role === 'design' ? Layers3 : Network;

  return <section className="panel agent-card">
    <PanelHeader icon={icon} title={roles[role]}>
      {phase === 'failed' && job?.status === 'failed' ? status(phase, job) :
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

function TimelineEvent({ event }: { event: AgentEvent }) {
  const payload = event.payload;
  const code = event.kind === 'code' && payload && typeof payload === 'object' && 'source' in payload &&
    typeof payload.source === 'string' ? payload.source : null;
  return <li className="event-item">
    <time className="event-rail" dateTime={event.timestamp}>{time(event.timestamp)}</time>
    <article className="event-body">
      <header className="event-header">
        <span className="quiet-tag">{event.kind === 'request' && event.sender === 'system' ? '작업 요청' : eventNames[event.kind] ?? event.kind}</span>
        <strong>{actor(event.sender)}</strong><ArrowRight size={13} aria-hidden="true" /><span>{actor(event.recipient)}</span>
        {event.proposal_version != null && event.proposal_version > 0 && <span className="revision-tag">설계안 {event.proposal_version}</span>}
        {event.model && <span className="quiet-tag">{event.model}</span>}
      </header>
      <p>{eventText(event)}{event.duration_ms != null && <small className="muted"> · {measured(event.duration_ms, 'ms')}</small>}</p>
      {code && <details className="event-details"><summary>생성된 Python 코드</summary><pre>{code}</pre></details>}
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
