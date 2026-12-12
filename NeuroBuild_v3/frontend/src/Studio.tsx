import { useEffect, useMemo, useRef, useState } from 'react';
import { ArrowDownToLine, ArrowRight, Box, Check, ChevronDown, Crosshair, FileUp, Layers3, MessageSquare, Move, Save, Send, Sparkles, X } from 'lucide-react';
import { ApiError, candidatePath, candidateStates, date, ifcUrl, importIfc, jobLabel, message, post, projectPath, request } from './api';
import type { Candidate, Command, DemoScenario, Job, Mode, Preview, Project } from './api';
import { usePoll } from './hooks';
import { Viewer } from './Viewer';
import type { BimObject } from './Viewer';
import { potentialOverlaps } from './previewBounds';
import { ContractBrief, DraftNotice, JobGuidance, MeasuredChanges } from './JobEvidence';

type Plan = Preview & { revision: number } & (
  | { command: Command; candidate?: never }
  | { candidate: Candidate; command?: never }
);
type JobDraft =
  | { mode: 'live' | 'agent'; prompt: string; selected_object_id: string | null }
  | { mode: 'demo'; demo_scenario: DemoScenario; selected_object_id: string | null };

interface StudioProps {
  project: Project;
  jobs: Job[];
  session: string;
  paused: boolean;
  agentEnabled: boolean;
  statusError?: string;
  onProject: (project: Project) => void;
  onRefreshProject: () => void;
  onJobs: () => void;
  onCollaboration: (jobId: string) => void;
}

const objectKind: Record<string, string> = {
  wall: '벽체', slab: '바닥', floor: '바닥', furniture: '가구', door: '문', window: '창문', element: 'IFC 요소', other: 'IFC 객체',
};
const metres = (value: number) => value.toLocaleString('ko-KR', { minimumFractionDigits: 2, maximumFractionDigits: 3 });
const rounded = (value: number) => Math.round(value * 1000) / 1000;
const previewable = (candidate: Candidate) => candidate.authorized &&
  (candidate.status === 'pending' || candidate.status === 'draft') && Date.parse(candidate.expires_at) > Date.now();

export default function Studio({ project, jobs, session, paused, agentEnabled, statusError, onProject, onRefreshProject, onJobs, onCollaboration }: StudioProps) {
  const [selection, setSelection] = useState<string | null>(null);
  const [view, setView] = useState<'3d' | '2d'>('3d');
  const [plan, setPlan] = useState<Plan | null>(null);
  const [busy, setBusy] = useState(false);
  const [jobBusy, setJobBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [prompt, setPrompt] = useState('');
  const [requestedMode, setMode] = useState<Mode>();
  const mode = project.ifc_native ? 'agent' : requestedMode ?? (agentEnabled ? 'agent' : 'demo');
  const [movingJob, setMovingJob] = useState<string | null>(null);
  const movement = usePoll<Job>(movingJob ? '/jobs/' + encodeURIComponent(movingJob) : null, 800);
  const [width, setWidth] = useState('8');
  const [depth, setDepth] = useState('6');
  const lock = useRef(false);
  const fileInput = useRef<HTMLInputElement>(null);
  const promptInput = useRef<HTMLTextAreaElement>(null);
  const originalObjects = project.objects ?? [];
  const activePlan = plan?.revision === project.revision ? plan : null;
  const objects = activePlan?.objects ?? originalObjects;
  const selected = objects.find(object => object.id === selection);
  const original = originalObjects.find(object => object.id === selection);
  const canMove = Boolean(selected?.movable && original && !movingJob && (!project.ifc_native || agentEnabled) &&
    (!activePlan || (activePlan.command?.type === 'move' && activePlan.command.object_id === selection)));
  const activeJobs = jobs.filter(job => job.project_id === project.id && job.authorized !== false);
  const candidate = activePlan?.candidate;
  const overlaps = useMemo(() => candidate && potentialOverlaps(objects, candidate.changes), [objects, candidate]);
  const candidateJob = candidate && activeJobs.find(job => job.candidate?.id === candidate.id);
  const currentCandidate = candidateJob?.candidate;
  const candidateStatus = candidate && (currentCandidate?.status ?? candidate.status);
  const stale = candidateStatus === 'stale';
  const isDraft = candidate?.status === 'draft' || candidateStatus === 'draft';
  const agentUnavailable = mode === 'agent' && (!agentEnabled || originalObjects.length === 0 || project.ifc_scene_bound === false);
  const canSave = !!activePlan && !busy && !isDraft && (!candidate || (agentEnabled && currentCandidate?.authorized &&
    !candidate.unverified?.length && !currentCandidate.unverified?.length &&
    currentCandidate.sha256 === candidate.sha256 && candidateStatus === 'pending' && !statusError &&
    (activePlan.contract_sha256 ?? undefined) === candidate.versions.contract &&
    currentCandidate.versions.contract === candidate.versions.contract &&
    candidateJob?.contract?.sha256 === candidate.versions.contract &&
    Date.parse(candidate.expires_at) > Date.now() &&
    Object.keys(candidate.checks).length > 0 && Object.values(candidate.checks).every(value => value === true)));
  const downloadPath = candidate ? '/api' + candidatePath(candidate.id) + '/ifc' : ifcUrl(project.id, project.revision);

  useEffect(() => {
    if (agentEnabled) setMode(previous => previous ?? 'agent');
  }, [agentEnabled]);

  useEffect(() => {
    if (!movingJob || lock.current) return;
    const job = movement.data;
    if (movement.error || job?.status === 'failed' || job?.status === 'cancelled') {
      setMovingJob(null);
      setError(movement.error || job?.error || '이동 요청이 취소되었습니다.');
    } else if (job?.status === 'completed') {
      setMovingJob(null);
      onJobs();
      void openCandidate(job);
    }
  }, [movement.data, movement.error, movingJob]);

  async function change(command: Command) {
    if (lock.current) return;
    lock.current = true;
    setBusy(true);
    setError('');
    setNotice('');
    const revision = project.revision;
    try {
      if (project.ifc_native) {
        if (!agentEnabled || command.type !== 'move') throw new Error('이 IFC는 현재 선택한 직접 편집을 지원하지 않습니다.');
        const job = await post<Job>(`/agent/projects/${encodeURIComponent(project.id)}/move`, { base_revision: revision, command });
        setMovingJob(job.id);
        onJobs();
        return;
      }
      const preview = await post<Preview>(projectPath(project.id) + '/preview', { base_revision: revision, command });
      setPlan({ ...preview, command, revision });
    } catch (problem) {
      handleError(problem);
    } finally {
      lock.current = false;
      setBusy(false);
    }
  }

  function handleError(problem: unknown) {
    setError(message(problem));
    if (problem instanceof ApiError && problem.status === 409) onRefreshProject();
  }

  async function openCandidate(job: Job) {
    if (lock.current || activePlan) return;
    const proposal = job.candidate;
    if (!proposal || !previewable(proposal) || job.project_id !== project.id ||
        job.base_revision !== project.revision || proposal.base_sha256 !== project.ifc_sha256) {
      setError('현재 Revision에서 열 수 있는 후보나 검토용 초안이 없습니다.');
      return;
    }
    lock.current = true;
    setBusy(true);
    setError('');
    setNotice('');
    try {
      const preview = await request<Preview>(candidatePath(proposal.id));
      if (preview.ifc_sha256 !== proposal.sha256) throw new Error('미리보기와 후보의 IFC 해시가 다릅니다.');
      if ((preview.contract_sha256 ?? undefined) !== proposal.versions.contract ||
          job.contract?.sha256 !== proposal.versions.contract) {
        throw new Error('작업 조건과 검증 결과의 해시가 다릅니다. 후보를 다시 요청하세요.');
      }
      const existing = new Set(originalObjects.map(object => object.id));
      const added = preview.objects.find(object => !existing.has(object.id));
      setSelection(added?.id ?? job.selected_object_id ?? selection);
      setPlan({ ...preview, revision: job.base_revision, candidate: proposal });
    } catch (problem) {
      handleError(problem);
    } finally {
      lock.current = false;
      setBusy(false);
    }
  }

  function moveTo(x: number, y: number) {
    if (!canMove || !original || !Number.isFinite(x) || !Number.isFinite(y)) return;
    const dx = rounded(x - original.x);
    const dy = rounded(y - original.y);
    if (dx === 0 && dy === 0) {
      setPlan(null);
      setNotice('');
      return;
    }
    void change({ type: 'move', object_id: original.id, dx, dy });
  }

  function moveBy(dx: number, dy: number) {
    if (selected && !lock.current) moveTo(selected.x + dx, selected.y + dy);
  }

  async function save(reject = false) {
    if (!activePlan || lock.current || (!reject && !canSave)) return;
    lock.current = true;
    setBusy(true);
    setError('');
    try {
      const decision = { project_id: project.id, base_revision: activePlan.revision, sha256: candidate?.sha256,
        contract_sha256: activePlan.contract_sha256 };
      if (candidate && reject) {
        await post<Job>(candidatePath(candidate.id) + '/reject', decision);
        setPlan(null);
        setNotice(isDraft ? '검토용 초안을 거절했습니다.' : '후보를 거절했습니다.');
        return;
      }
      const updated = candidate
        ? await post<Project>(candidatePath(candidate.id) + '/approve', decision)
        : await post<Project>(projectPath(project.id) + '/commit', {
          base_revision: activePlan.revision, command: activePlan.command,
        });
      if (candidate && updated.ifc_sha256 !== candidate.sha256) {
        onRefreshProject();
        throw new Error('저장 응답의 해시가 승인 대상과 다릅니다. Revision 이력을 확인하세요.');
      }
      onProject(updated);
      setPlan(null);
      setNotice(`Revision ${updated.revision}에 저장했습니다.`);
    } catch (problem) {
      handleError(problem);
    } finally {
      if (candidate) onJobs();
      lock.current = false;
      setBusy(false);
    }
  }

  async function upload(file?: File) {
    if (!file || lock.current) return;
    if (activePlan) {
      setError('열려 있는 미리보기를 저장하거나 취소한 뒤 IFC를 불러오세요.');
      return;
    }
    lock.current = true;
    setBusy(true);
    setError('');
    setNotice('');
    try {
      const updated = await importIfc(project.id, project.revision, file);
      setSelection(null);
      setPlan(null);
      onProject(updated);
      setNotice(`IFC를 Revision ${updated.revision}으로 불러왔습니다.`);
    } catch (problem) {
      handleError(problem);
    } finally {
      lock.current = false;
      setBusy(false);
    }
  }

  async function submit(draft: JobDraft) {
    if (jobBusy || paused || activePlan || movingJob || agentUnavailable) return;
    setJobBusy(true);
    setError('');
    try {
      await post<Job>('/jobs', {
        ...draft, project_id: project.id, base_revision: project.revision, session_id: session,
      });
      if (draft.mode !== 'demo') setPrompt(value => value.trim() === draft.prompt ? '' : value);
      onJobs();
    } catch (problem) {
      handleError(problem);
    } finally {
      setJobBusy(false);
    }
  }

  function showProposal(job: Job) {
    if (!job.command || job.base_revision !== project.revision || (job.mode === 'demo' && !job.demo_scenario)) return;
    if (job.command.type === 'move') setSelection(job.command.object_id);
    else setSelection(null);
    void change(job.command);
  }

  function reviseRequest(job: Job) {
    if (prompt.trim() || !agentEnabled || job.base_revision !== project.revision) return;
    setMode('agent');
    setSelection(job.selected_object_id ?? null);
    setPrompt(job.prompt);
    requestAnimationFrame(() => {
      promptInput.current?.focus();
      promptInput.current?.setSelectionRange(job.prompt.length, job.prompt.length);
    });
  }

  return <main className="main studio-main">
    <div className="page-heading studio-heading">
      <div>
        <div className="section-path"><Layers3 size={14} /> 설계 작업실</div>
        <div className="title-row"><h1>{project.name}</h1><span className="revision-tag">REV {String(project.revision).padStart(2, '0')}</span></div>
      </div>
      <div className="actions">
        <input hidden ref={fileInput} type="file" accept=".ifc" onChange={event => {
          const file = event.currentTarget.files?.[0];
          event.currentTarget.value = '';
          void upload(file);
        }} />
        <button className="button" disabled={busy || !!movingJob || !!activePlan} onClick={() => fileInput.current?.click()}><FileUp size={16} /> IFC 불러오기</button>
        {!isDraft && (!candidate || candidateStatus === 'pending') &&
          <a className="button" href={downloadPath} download><ArrowDownToLine size={16} />
            {candidate ? '후보 IFC 다운로드' : activePlan ? '원본 IFC 다운로드' : '다운로드'}</a>}
        {isDraft
          ? <span className="status-chip status-queued">검토용 초안 · 저장 불가</span>
          : <button className="button primary" onClick={() => void save()} disabled={!canSave}><Save size={16} /> {candidate ? '후보 승인 및 저장' : 'Revision 저장'}</button>}
      </div>
    </div>

    {error && <div role="alert" className="feedback feedback-error">{error}<button className="icon-button" type="button" aria-label="오류 닫기" onClick={() => setError('')}><X size={15} /></button></div>}
    {notice && <div role="status" className="feedback feedback-success"><Check size={16} /> {notice}<button className="icon-button" type="button" aria-label="알림 닫기" onClick={() => setNotice('')}><X size={15} /></button></div>}
    {statusError && <div className="feedback feedback-error" role="alert">작업 상태 확인 실패 · {statusError}</div>}
    {movingJob && <div role="status" className="feedback feedback-warning">선택한 객체의 이동 결과를 VM에서 검증하고 있습니다.</div>}
    {isDraft && <div role="status" className="feedback feedback-warning">검토용 초안입니다. 일부 요구사항을 확인하지 못해 현재 Revision에 반영할 수 없습니다.</div>}
    {stale && <div role="alert" className="feedback feedback-warning">현재 Revision이 변경되어 이 후보를 저장할 수 없습니다.
      <button className="button small" onClick={() => { setPlan(null); onRefreshProject(); }}>최신 Revision 열기</button>
    </div>}
    {overlaps && <div role="alert" className="feedback feedback-warning overlap-warning">
      변경한 객체와 다른 객체의 외접 상자가 {overlaps.count}쌍 겹칩니다. {!isDraft && '승인 전에 '}{overlaps.firstPair}의 실제 간섭 여부를 확인하세요.
    </div>}
    {(activePlan?.warnings ?? project.warnings)?.map(warning => <div className="feedback feedback-warning" key={warning}>{warning}</div>)}

    <div className="workspace-grid">
      <section className="panel chat-panel" aria-labelledby="chat-title">
        <header className="panel-header">
          <div className="panel-title"><MessageSquare size={17} /><h2 id="chat-title">AI 설계 대화</h2></div>
          <div className="select-inline"><select aria-label="AI 실행 모드" value={mode} disabled={project.ifc_native} onChange={event => setMode(event.target.value as Mode)}>
            {(agentEnabled || mode === 'agent') && <option value="agent">IFC 에이전트</option>}
            <option value="demo">DEMO</option><option value="live">기존 LLM</option>
          </select><ChevronDown size={12} /></div>
        </header>
        <div className="chat-body" aria-live="polite">
          {activeJobs.length === 0 ? <div className="chat-empty">
            <span className="welcome-icon"><Sparkles size={21} /></span>
            <h3>{mode === 'demo' ? '고정 예제를 실행하세요' : '변경을 요청하세요'}</h3>
            <p>{mode === 'demo' ? '아래에서 단층 배치 또는 가구 이동 예제를 선택하세요.' :
              mode === 'agent' ? '원하는 변경을 설명하세요. 기준이 되는 객체는 도면에서 선택할 수 있습니다.' :
                '가구 이동, 단층 배치 또는 외벽 창문 추가를 요청하세요.'}</p>
          </div> : activeJobs.map(job => <article className="chat-job" key={job.id} data-job={job.id}>
            <div className="chat-meta"><span>{job.direct_move ? '직접 편집' : job.mode === 'agent' ? 'IFC 에이전트' :
              job.mode === 'demo' ? 'DEMO' : '기존 LLM'}</span><time>{date(job.created_at)}</time></div>
            <p className="chat-prompt">{job.prompt}</p>
            <div className="chat-result">
              <span className={`status-chip status-${job.agent_result_status === 'needs_info' || job.candidate?.status === 'draft' ? 'queued' : job.status}`}>{jobLabel(job)}</span>
              <button className="text-button" type="button" onClick={() => onCollaboration(job.id)}>협업 기록 <ArrowRight size={12} /></button>
            </div>
            {job.contract && <ContractBrief plan={job.contract} compact />}
            <JobGuidance job={job} />
            {(job.status === 'failed' || job.candidate?.status === 'draft') && !job.direct_move && job.mode !== 'demo' && agentEnabled &&
              project.ifc_scene_bound !== false && job.base_revision === project.revision && job.prompt.length <= 2000 &&
              <button className="text-button" type="button" disabled={!!prompt.trim() || jobBusy || !!movingJob || busy || !!activePlan}
                onClick={() => reviseRequest(job)}>
                {job.mode === 'live' ? 'IFC 에이전트로 다시 작성' : '원래 요청 보완하기'} <ArrowRight size={12} />
              </button>}
            {job.candidate && (previewable(job.candidate) && job.base_revision === project.revision
              ? <button className="button small" type="button" disabled={!agentEnabled || !!movingJob || busy || !!activePlan}
                onClick={() => void openCandidate(job)}>{job.candidate.status === 'draft' ? '검토용 초안 미리보기' : 'IFC 후보 미리보기'}</button>
              : <small className="muted">기준 Revision {job.base_revision}</small>)}
            {job.command && <p className="chat-proposal">{proposalText(job.command, originalObjects)}</p>}
            {job.mode === 'demo' && !job.demo_scenario && <small className="muted">이전 DEMO에서 실행한 고정 예제</small>}
            {!project.ifc_native && job.command && job.status === 'completed' && (job.mode === 'live' || job.demo_scenario) && (
              job.base_revision === project.revision
                ? <button type="button" className="button small" disabled={busy || !!activePlan} onClick={() => showProposal(job)}>설계안 미리보기</button>
                : <small className="muted">Revision {job.base_revision} 기준 설계안</small>
            )}
          </article>)}
        </div>
        {mode === 'demo' ? <div className="chat-form">
          <span className="chat-context"><Crosshair size={14} />{original?.movable ? original.name : '이동할 가구를 선택하세요'}</span>
          <div className="demo-scenarios">
            <button type="button" className="button" disabled={jobBusy || paused || !!activePlan}
              onClick={() => void submit({ mode: 'demo', demo_scenario: 'create_layout', selected_object_id: null })}>
              8 × 6 m 단층 배치 예제
            </button>
            <button type="button" className="button" disabled={jobBusy || paused || !!activePlan || !original?.movable}
              onClick={() => void submit({ mode: 'demo', demo_scenario: 'move', selected_object_id: original?.id ?? null })}>
              선택 가구 X축 +1 m 이동 예제
            </button>
          </div>
          <p className="form-note">{paused ? '신규 요청이 일시 중지되었습니다.' : '고정 예제입니다. 문장으로 요청하려면 실행 모드를 바꾸세요.'}</p>
        </div> : <form className="chat-form" onSubmit={event => {
          event.preventDefault();
          if (prompt.trim()) void submit({ mode, prompt: prompt.trim(), selected_object_id: original?.id ?? null });
        }}>
          <div className="chat-context"><Crosshair size={14} />{selected ? selected.name : '선택한 객체 없음'}
            {selected && !activePlan && <button type="button" className="text-button" onClick={() => setSelection(null)}>선택 해제</button>}
          </div>
          {mode === 'live' && <button type="button" className="suggestion" onClick={() => setPrompt(original?.movable ? '선택한 가구를 X축으로 +0.5m 이동해 줘.' : '너비 8m, 깊이 6m의 직사각형 단층 개념 배치를 만들어 줘.')}>
            {original?.movable ? '가구 이동 요청 예시' : '단층 배치 요청 예시'} <ArrowRight size={13} />
          </button>}
          <label className="sr-only" htmlFor="prompt">설계 요청</label>
          <div className="composer">
            <textarea id="prompt" ref={promptInput} maxLength={mode === 'agent' ? 2000 : 4000} rows={3} placeholder="설계 또는 변경 요청을 입력하세요" value={prompt} onChange={event => setPrompt(event.target.value)}
              onKeyDown={event => { if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) event.currentTarget.form?.requestSubmit(); }} />
            <button className="button primary send-button" aria-label="설계 요청 보내기" type="submit"
              disabled={!prompt.trim() || jobBusy || paused || !!activePlan || !!movingJob || agentUnavailable}><Send size={17} /></button>
          </div>
          <p className="form-note">{paused ? '신규 요청이 일시 중지되었습니다.' : project.ifc_scene_bound === false ?
            '표시 데이터 검사 기록이 없습니다. IFC를 다시 가져오세요.' : agentUnavailable ?
            (agentEnabled ? '먼저 단층 배치를 저장하거나 IFC를 불러오세요.' : 'IFC 에이전트가 비활성 상태입니다.') :
            activePlan ? '미리보기를 닫은 뒤 요청하세요.' : mode === 'agent' ? '격리 환경에서 후보를 만듭니다. 검증 결과를 확인하고 직접 저장하세요.' :
            '단층 배치, 가구 한 개 이동, 생성한 배치의 외벽당 창문 하나 추가를 지원합니다.'}</p>
        </form>}
      </section>

      <Viewer objects={objects} selectedId={selected?.id ?? null} onSelect={setSelection} onMove={moveBy} preview={!!activePlan} view={view} onViewChange={setView} busy={busy} moveDisabled={!canMove} sceneKey={candidate?.id ?? project.id} />

      <section className="panel inspector" aria-labelledby="inspector-title">
        <header className="panel-header"><div className="panel-title"><Box size={17} /><h2 id="inspector-title">객체 속성</h2></div>
          <span className="quiet-tag">m</span>
        </header>
        <div className="inspector-content">
          {originalObjects.length === 0 && !activePlan && !project.ifc_native ? <form className="layout-form" onSubmit={event => {
            event.preventDefault();
            void change({ type: 'create_layout', width: Number(width), depth: Number(depth) });
          }}>
            <h3>단층 개념 배치</h3>
            <label className="field-label" htmlFor="layout-width">너비 (m)</label>
            <input id="layout-width" className="field" type="number" min={4} max={100} step="any" required value={width} onChange={event => setWidth(event.target.value)} />
            <label className="field-label" htmlFor="layout-depth">깊이 (m)</label>
            <input id="layout-depth" className="field" type="number" min={4} max={100} step="any" required value={depth} onChange={event => setDepth(event.target.value)} />
            <button className="button small" disabled={busy} type="submit">배치 미리보기</button>
          </form> : <>
          <label className="field-label" htmlFor="object-picker">도면 객체</label>
          <select id="object-picker" className="field" value={selected?.id ?? ''} onChange={event => setSelection(event.target.value || null)}>
            <option value="">객체 선택</option>
            {objects.map(object => <option key={object.id} value={object.id}>{object.name}</option>)}
          </select>
          {selected ? <>
            <div className="object-heading"><div className="object-symbol"><Box size={19} /></div><div><strong>{selected.name}</strong><small>{objectKind[selected.kind] ?? selected.kind}</small></div></div>
            <div className="property-group">
              <h3>위치</h3>
              <CoordinateForm key={selected.id} object={selected} disabled={!canMove || busy} onMove={moveTo} />
              {project.ifc_native && !selected.movable && <p className="form-note">이 객체는 좌표 직접 편집을 지원하지 않습니다.</p>}
            </div>
            <div className="property-group">
              <h3>크기</h3>
              <dl className="property-values"><div><dt>너비</dt><dd>{metres(selected.width)}</dd></div><div><dt>깊이</dt><dd>{metres(selected.depth)}</dd></div><div><dt>높이</dt><dd>{metres(selected.height)}</dd></div></dl>
            </div>
            <div className="property-group"><h3>IFC 객체 ID</h3><code className="object-id">{selected.id}</code></div>
          </> : <div className="inspector-empty"><Crosshair size={25} /><p>뷰어 또는 목록에서<br />객체를 선택하세요.</p></div>}
          </>}
        </div>
        <div className={`plan-panel${activePlan ? ' has-plan' : ''}`}>
          <div className="plan-title"><Move size={15} /><h3>변경 계획</h3>{activePlan && <span className="status-chip status-queued">미리보기</span>}</div>
          {activePlan ? <><p>{activePlan.description}</p>
            {activePlan.command?.type === 'create_layout' && originalObjects.length > 0 && <p>승인하면 이 배치가 새 Revision의 전체 도면이 됩니다.</p>}
            {candidate && <div className="candidate-summary" data-candidate={candidate.id} data-status={candidateStatus}>
              <p><strong>{candidateStates[candidateStatus ?? candidate.status]}</strong> · {date(candidate.expires_at)}까지</p>
              {isDraft && <DraftNotice candidate={candidate} />}
              <p>원본 {originalObjects.length}개 → 후보 {objects.length}개 · {isDraft ? '검사한 항목 중' : '독립 검사'} {Object.values(candidate.checks).filter(Boolean).length}/{Object.keys(candidate.checks).length}개 통과</p>
              <MeasuredChanges candidate={candidate} />
              {candidateJob?.contract && <ContractBrief plan={candidateJob.contract} />}
              {candidate.changes.height_basis === 'model_origin_assumption' &&
                <p>배치 가정 · 원본에 층 배치와 표고가 없어 확인된 프로젝트 원점 평면(Z 0m)을 사용했습니다.</p>}
              <details className="event-details"><summary>변경 내용 및 독립 검사</summary>
                <code className="object-id">기준 IFC SHA-256 {candidate.base_sha256}</code>
                <code className="object-id">후보 IFC SHA-256 {candidate.sha256}</code>
                {candidate.versions.contract && <code className="object-id">설계 조건 SHA-256 {candidate.versions.contract}</code>}
                <pre>{JSON.stringify({ 변경: candidate.changes, 검사: candidate.checks, 검증기: candidate.versions }, null, 2)}</pre>
              </details>
              {!activePlan.warnings?.length && <p>구조 안전·법규·시공성은 전문가 검토가 필요합니다.</p>}
            </div>}
            <div className="actions plan-actions">
            <button className="button small" disabled={busy} onClick={() => { setPlan(null); setError(''); }}>{candidate ? '닫기' : '취소'}</button>
            {candidate && <button className="button small" disabled={busy || !currentCandidate || !previewable(currentCandidate)} onClick={() => void save(true)}>거절</button>}
            {!isDraft && <button className="button small primary" disabled={!canSave} onClick={() => void save()}><Check size={14} /> 승인 및 저장</button>}
          </div></> : <p>승인 대기 중인 변경이 없습니다.</p>}
        </div>
      </section>
    </div>
  </main>;
}

function proposalText(command: Command, objects: BimObject[]) {
  if (command.type === 'create_layout') {
    return `단층 개념 배치 · ${command.width} × ${command.depth} m`;
  }
  if (command.type === 'add_exterior_windows') {
    return '외벽 창문 추가 · 외벽당 1개';
  }
  const name = objects.find(object => object.id === command.object_id)?.name ?? '가구';
  const signed = (distance: number) => (distance > 0 ? '+' : '') + distance;
  return `${name} 이동 · X ${signed(command.dx)} m · Y ${signed(command.dy)} m`;
}

function CoordinateForm({ object, disabled, onMove }: { object: BimObject; disabled: boolean; onMove: (x: number, y: number) => void }) {
  const [x, setX] = useState(String(rounded(object.x)));
  const [y, setY] = useState(String(rounded(object.y)));
  useEffect(() => {
    setX(String(rounded(object.x)));
    setY(String(rounded(object.y)));
  }, [object.x, object.y]);
  const valid = x.trim() !== '' && y.trim() !== '' && Number.isFinite(Number(x)) && Number.isFinite(Number(y));
  const changed = Number(x) !== rounded(object.x) || Number(y) !== rounded(object.y);
  return <form className="coordinate-form" onSubmit={event => {
    event.preventDefault();
    if (valid && changed) onMove(Number(x), Number(y));
  }}>
    <div className="coordinate-grid">
      <label><span className="axis-x">X</span><input aria-label="X 좌표" type="number" step="any" value={x} disabled={disabled} onChange={event => setX(event.target.value)} /></label>
      <label><span className="axis-y">Y</span><input aria-label="Y 좌표" type="number" step="any" value={y} disabled={disabled} onChange={event => setY(event.target.value)} /></label>
      <label><span>Z</span><input aria-label="Z 좌표" value={metres(object.z)} readOnly /></label>
    </div>
    {object.movable && <button className="button small" type="submit" disabled={disabled || !valid || !changed}>이동 미리보기</button>}
  </form>;
}
