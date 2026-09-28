import React, { useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { Viewer } from './Viewer';
import './style.css';

type Project = { project_id: string; name: string; head_revision_id: string | null };
type ObjectInfo = { global_id: string; name: string; revision_id: string; selectable: boolean };
type Revision = { revision_id: string; number: number; parent_revision_id: string | null;
  artifact: { sha256: string; size_bytes: number }; viewer: { ready: boolean; objects: ObjectInfo[] } };
type Review = { workflow_id: string; status: string; requirement: { source_text: string; target_description: string;
  base_revision_id: string; reason: string | null }; inventory: { name: string; target: { global_id: string; storey_global_id: string } }[];
  proposal: { proposal_id: string; target: { global_id: string }; operation: { coordinate_frame: string } } | null;
  proposal_fingerprint: string | null; movement_metres: { dx: string; dy: string } | null;
  confirmation: { target: { global_id: string } } | null; result_revision_id: string | null };
type Job = { job_id: string; kind: string; status: string; error_code: string | null; recovery_required: boolean;
  execution_id: string; workflow_id: string | null; proposal_id: string | null; result_revision_id: string | null; timeout_seconds: number };
type Snapshot = { project: Project; revisions: Revision[]; reviews: Review[]; jobs: Job[] };
let csrf = '';
const key = () => crypto.randomUUID();
async function api(path: string, options: RequestInit = {}) {
  const response = await fetch('/api' + path, { ...options, headers: {
    'X-NeuroBuild-Client': 'web', ...(csrf ? { 'X-CSRF-Token': csrf } : {}),
    ...(options.body && !(options.body instanceof File) ? { 'Content-Type': 'application/json' } : {}), ...options.headers,
  }});
  const value = await response.json();
  if (!response.ok) throw new Error(value.error?.code || `HTTP_${response.status}`);
  return value;
}
const post = (path: string, value: unknown) => api(path, { method: 'POST', body: JSON.stringify(value) });
const labels: Record<string, string> = { WAIT_TARGET: '대상 확인 대기', TARGET_CONFIRMED: '변경안 생성 대기',
  WAIT_APPROVAL: '변경안 승인 대기', APPROVED: '실행 대기', APPLIED: '변경 완료', WAIT_CLARIFICATION: '요청 보완 필요',
  UNSUPPORTED: '지원하지 않는 요청', TARGET_REJECTED: '대상 거절', PROPOSAL_REJECTED: '변경안 거절',
  queued: '대기', running: '처리 중', succeeded: '완료', failed: '실패', cancelled: '취소',
  timed_out: '시간 제한 초과', interrupted: '중단 · 확인 필요' };

function App() {
  const [authenticated, setAuthenticated] = useState(false), [checking, setChecking] = useState(true);
  const [password, setPassword] = useState(''), [error, setError] = useState(''), [busy, setBusy] = useState(false);
  const [projects, setProjects] = useState<Project[]>([]), [project, setProject] = useState(localStorage.getItem('neurobuild-project') || '');
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null), [name, setName] = useState('');
  const [request, setRequest] = useState(''), [axisConfirmed, setAxisConfirmed] = useState(false);
  const [choice, setChoice] = useState<string | null>(null), [reviewId, setReviewId] = useState('');
  const [currentId, setCurrentId] = useState(''), [previousId, setPreviousId] = useState('');
  const [operations, setOperations] = useState<Record<string, unknown> | null>(null);
  const [tab, setTab] = useState<'work' | 'operations'>('work');
  const textArea = useRef<HTMLTextAreaElement>(null);
  const review = snapshot?.reviews.find(item => item.workflow_id === reviewId) || snapshot?.reviews[0];
  const revisions = snapshot?.revisions || [];
  const current = revisions.find(item => item.revision_id === currentId) || revisions[revisions.length-1];
  const previous = revisions.find(item => item.revision_id === previousId) || revisions[Math.max(0, revisions.length-2)];
  const base = revisions.find(item => item.revision_id === review?.requirement.base_revision_id);
  const stale = !!review && review.requirement.base_revision_id !== snapshot?.project.head_revision_id;

  useEffect(() => { api('/session').then(value => { csrf = value.csrf_token; setAuthenticated(true); })
    .catch(() => {}).finally(() => setChecking(false)); }, []);
  useEffect(() => {
    if (!authenticated) return;
    let active = true;
    const refresh = async () => {
      try {
        const [list, info] = await Promise.all([api('/projects'), api('/operations')]);
        if (active) { setProjects(list); setOperations(info); }
        if (project) { const next = await api('/projects/' + project); if (active) setSnapshot(next); }
      } catch (problem) { if (active) setError((problem as Error).message); }
    };
    refresh(); const interval = setInterval(refresh, 1500);
    return () => { active = false; clearInterval(interval); };
  }, [authenticated, project]);
  useEffect(() => { setSnapshot(null); setReviewId(''); setChoice(null); setCurrentId(''); setPreviousId('');
    localStorage.setItem('neurobuild-project', project); }, [project]);
  useEffect(() => { setChoice(null); }, [review?.workflow_id]);

  async function act(action: () => Promise<void>) { setBusy(true); setError('');
    try { await action(); if (project) setSnapshot(await api('/projects/' + project)); }
    catch (problem) { setError((problem as Error).message); }
    finally { setBusy(false); }
  }
  const selectObject = (globalId: string, revision: string) => {
    if (review?.status === 'WAIT_TARGET' && revision === review.requirement.base_revision_id) setChoice(globalId);
  };
  const modify = () => { setRequest(review?.requirement.source_text || ''); textArea.current?.focus(); };

  if (checking) return <main className="login"><p>NeuroBuild 연결 확인 중…</p></main>;
  if (!authenticated) return <main className="login"><form onSubmit={event => { event.preventDefault(); act(async () => {
    const value = await post('/login', { password }); csrf = value.csrf_token; setPassword(''); setAuthenticated(true);
  }); }}><div className="brand">N<span>NeuroBuild</span></div><h1>Renovation Workspace</h1>
    <p>내부 기술 MVP · 승인한 변경만 IFC에 반영합니다.</p><label>운영자 비밀번호<input type="password" autoComplete="current-password"
      aria-label="운영자 비밀번호" value={password} onChange={event => setPassword(event.target.value)} required/></label>
    {error && <p role="alert" className="error">{error}</p>}<button disabled={busy} type="submit">로그인</button>
    <small>비공개 SSH / VS Code 포트 포워딩으로 접속하세요.</small></form></main>;

  return <div className="app-shell"><aside className="sidebar"><div className="brand">N<span>NeuroBuild</span></div>
    <div className="internal-badge">INTERNAL TECHNICAL MVP</div><nav><button className={tab === 'work' ? 'active' : ''} onClick={() => setTab('work')}>Renovation</button>
      <button className={tab === 'operations' ? 'active' : ''} onClick={() => setTab('operations')}>운영 상태</button></nav>
    <label className="section-label">PROJECT<select aria-label="프로젝트 선택" value={project} onChange={event => setProject(event.target.value)}>
      <option value="">프로젝트 선택</option>{projects.map(item => <option key={item.project_id} value={item.project_id}>{item.name}</option>)}</select></label>
    <form onSubmit={event => { event.preventDefault(); act(async () => { const item = await post('/projects', { name, request_key: key() });
      setProjects(await api('/projects')); setProject(item.project_id); setName(''); }); }}>
      <input aria-label="새 프로젝트 이름" placeholder="새 프로젝트 이름" value={name} onChange={event => setName(event.target.value)} maxLength={120} required/>
      <button className="secondary" disabled={busy}>+ 프로젝트 만들기</button></form>
    <div className="scope-note"><b>현재 지원 범위</b><p>IFC4 · 가구 1개 · 같은 층의 프로젝트 XY 상대 이동</p>
      <p>벽·문·창, 층 변경, 높이·회전·크기 변경은 지원하지 않습니다.</p><p>모델 품질: 사람 미검수</p></div>
    <button className="logout" onClick={() => act(async () => { await post('/logout', {}); csrf = ''; setAuthenticated(false); })}>로그아웃</button>
  </aside><main className="main"><header><div><div className="eyebrow">EXISTING BUILDING / RENOVATION</div>
    <h1>{tab === 'operations' ? '운영 상태' : snapshot?.project.name || 'Renovation Workspace'}</h1></div><span className="connection">● 내부 연결</span></header>
    {error && <div role="alert" className="error">{error}<button onClick={() => setError('')}>닫기</button></div>}
    {tab === 'operations' ? <section className="card"><h2>서비스와 실행 기록</h2><p>오류나 중단 작업은 아래 코드와 추적 ID로 확인하세요.</p>
      <pre data-testid="operations">{JSON.stringify(operations, null, 2)}</pre></section> : <>
    <div className="steps"><span>01 IFC 업로드</span><span>02 자연어 요청</span><span>03 대상 확인</span><span>04 변경안 승인</span><span>05 결과 확인</span></div>
    {!project ? <section className="empty card"><h2>기존 IFC에서 시작하세요</h2><p>프로젝트를 만들거나 선택한 다음 IFC를 업로드하세요.</p></section> : <>
    {!revisions.length && <section className="card upload"><h2>원본 IFC 업로드</h2><p>IFC4 · 최대 20 MiB. 원본은 Revision V0으로 보존됩니다.</p>
      <input aria-label="IFC 파일 업로드" type="file" accept=".ifc" disabled={busy || snapshot?.jobs.some(job => job.kind === 'IMPORT_IFC' && ['queued','running'].includes(job.status))}
        onChange={event => { const file = event.target.files?.[0]; if (!file) return; act(async () => {
          await api(`/projects/${project}/uploads`, { method: 'POST', body: file,
            headers: { 'Content-Type': 'application/octet-stream', 'Idempotency-Key': key() } });
        }); }}/></section>}
    {!!revisions.length && <><section className="card request-card"><div><div className="eyebrow">REQUEST</div><h2>무엇을 변경할까요?</h2>
      <p>현재 V{revisions[revisions.length-1].number}을 기준으로 해석합니다. 대상과 변경안은 각각 확인합니다.</p></div>
      <form onSubmit={event => { event.preventDefault(); act(async () => { await post(`/projects/${project}/requirements`, {
        source_text: request, base_revision_id: snapshot!.project.head_revision_id,
        axis_convention: axisConfirmed ? 'project_xy' : null, request_key: key() }); setReviewId(''); }); }}>
      <textarea aria-label="자연어 수정 요청" ref={textArea} placeholder="예: 창가 파란 책상을 프로젝트 +X축 방향으로 1m 이동해 줘."
        value={request} onChange={event => setRequest(event.target.value)} maxLength={16000} required/>
      <div className="request-actions"><label><input type="checkbox" checked={axisConfirmed} onChange={event => setAxisConfirmed(event.target.checked)}/>
        프로젝트 XY 좌표 기준임을 확인합니다</label><button disabled={busy || !request.trim()}>요청 해석</button></div></form></section>
    <div className="workspace-grid"><section className="card visual-card"><div className="card-title"><h2>Revision 비교</h2><span>IFC 원본 → GLB 표시</span></div>
      <p className="muted">마우스로 회전·확대하고 객체를 클릭하세요. 화면의 오른쪽은 프로젝트 +X축과 다를 수 있습니다.</p>
      <div className="viewer-pair">{[{ label: 'previous', title: '이전 Revision', item: previous, change: setPreviousId },
        { label: 'current', title: '현재 / 선택 Revision', item: current, change: setCurrentId }].map(({ label, title, item, change }) => item && <div className="revision-view" key={label}>
          <label>{title}<select aria-label={title} value={item.revision_id} onChange={event => change(event.target.value)}>
            {revisions.map(revision => <option key={revision.revision_id} value={revision.revision_id}>V{revision.number}{revision.revision_id === snapshot?.project.head_revision_id ? ' · 현재 Head' : ''}</option>)}</select></label>
          <Viewer project={project} revision={item.revision_id} checksum={item.artifact.sha256} ready={item.viewer.ready}
            selected={choice || review?.confirmation?.target.global_id || null} onSelect={selectObject} label={label}/>
          <small className="identity">{item.revision_id}</small><a href={`/api/projects/${project}/revisions/${item.revision_id}/ifc`} download>V{item.number} IFC 다운로드 ↓</a>
          <details><summary>Viewer 객체 · {item.viewer.objects.length}</summary>{item.viewer.objects.map(object => <button className="object-row" key={object.global_id}
            disabled={!object.selectable || review?.status !== 'WAIT_TARGET' || item.revision_id !== review?.requirement.base_revision_id}
            onClick={() => selectObject(object.global_id, item.revision_id)}>{object.name}<small>{object.global_id}</small></button>)}</details>
        </div>)}</div></section>
      <section className="card review-card"><div className="eyebrow">HUMAN REVIEW</div><h2>확인과 승인</h2>
        {!!snapshot?.reviews.length && <select aria-label="검토 기록 선택" value={review?.workflow_id || ''} onChange={event => setReviewId(event.target.value)}>
          {snapshot.reviews.map(item => <option value={item.workflow_id} key={item.workflow_id}>{labels[item.status]} · {item.requirement.source_text.slice(0,24)}</option>)}</select>}
        {!review ? <p className="muted">요청 해석 후 실제 IFC의 대상 후보를 표시합니다.</p> : <>
        <span className="status-badge">{labels[review.status] || review.status}</span><blockquote>{review.requirement.source_text}</blockquote>
        <dl><dt>기준 Revision</dt><dd>V{base?.number} <small>{review.requirement.base_revision_id}</small></dd><dt>해석된 대상</dt><dd>{review.requirement.target_description || '미확정'}</dd>
          <dt>이동량</dt><dd>{review.movement_metres ? `X ${review.movement_metres.dx} m / Y ${review.movement_metres.dy} m` : '실행 가능한 이동 없음'}</dd>
          <dt>좌표계</dt><dd>프로젝트 WORLD XY · 높이/회전/층 유지</dd></dl>
        {stale && review.status !== 'APPLIED' && <p className="warning">현재 Head가 변경되었습니다. 새 기준 Revision에서 다시 요청하세요.</p>}
        {review.status === 'WAIT_TARGET' && <><h3>1. 실제 대상 확인</h3><p className="muted">아래는 기준 IFC의 가구 목록입니다. 의미상 일치 여부를 직접 확인하고 한 개를 선택하세요.</p>
          <div className="candidates">{review.inventory.map(item => <label className={choice === item.target.global_id ? 'candidate chosen' : 'candidate'} key={item.target.global_id}>
            <input type="radio" name="target" checked={choice === item.target.global_id} onChange={() => setChoice(item.target.global_id)} disabled={stale}/>
            <span>{item.name || '이름 없는 가구'}<small>{item.target.global_id}</small></span></label>)}</div>
          <button disabled={!choice || busy || stale} onClick={() => act(async () => { await post(`/projects/${project}/reviews/${review.workflow_id}/target`,
            { global_id: choice, confirmed: true, request_key: key() }); })}>대상 확인 · 변경안 생성</button>
          <button className="secondary" disabled={!choice || busy || stale} onClick={() => act(async () => { await post(`/projects/${project}/reviews/${review.workflow_id}/target`,
            { global_id: choice, confirmed: false, request_key: key() }); })}>선택 대상 거절</button><p className="boundary-note">대상 확인만으로 IFC는 변경되지 않습니다.</p></>}
        {review.status === 'WAIT_APPROVAL' && review.proposal && <><h3>2. 변경안 별도 승인</h3><p>선택 객체 <code>{review.proposal.target.global_id}</code>에 위 이동량을 적용합니다.</p>
          <small className="identity">Proposal {review.proposal.proposal_id}</small><details><summary>승인 내용 식별값</summary><code>{review.proposal_fingerprint}</code></details>
          <button disabled={busy || stale} onClick={() => act(async () => { await post(`/projects/${project}/reviews/${review.workflow_id}/approval`,
            { proposal_id: review.proposal!.proposal_id, fingerprint: review.proposal_fingerprint, approved: true, request_key: key() }); setCurrentId(''); })}>변경안 승인 및 실행</button>
          <button className="secondary" disabled={busy || stale} onClick={() => act(async () => { await post(`/projects/${project}/reviews/${review.workflow_id}/approval`,
            { proposal_id: review.proposal!.proposal_id, fingerprint: review.proposal_fingerprint, approved: false, request_key: key() }); })}>변경안 거절</button></>}
        {review.requirement.reason && <p className="warning">{review.requirement.reason}</p>}
        {review.status === 'APPLIED' && <p className="success">새 Revision이 저장되었습니다. Viewer와 IFC 다운로드로 결과를 확인하세요.</p>}
        <button className="text-button" onClick={modify}>수정 요청 다시 작성</button></>}
      </section></div></>}
    <section className="card jobs"><div className="card-title"><h2>작업 기록</h2><span>{snapshot?.jobs.length || 0} jobs</span></div>
      <p className="muted">대기 작업만 취소할 수 있습니다. 시간 제한은 결과 공개를 차단하며, 실행 중 연산을 강제 종료하지 않습니다.</p>
      <div className="table-wrap"><table><thead><tr><th>작업</th><th>상태</th><th>오류 / 추적</th><th/></tr></thead><tbody>{snapshot?.jobs.map(job => <tr key={job.job_id} data-job-id={job.job_id}>
        <td>{job.kind}<small>{job.job_id}</small></td><td><span className={`job-status ${job.status}`}>{labels[job.status] || job.status}</span>{job.recovery_required && <b className="warning">자동 재실행 없음 · 상태 점검 필요</b>}</td>
        <td>{job.error_code || '—'}<details><summary>추적 ID</summary><small>Execution {job.execution_id}<br/>Review {job.workflow_id || '—'}<br/>Proposal {job.proposal_id || '—'}<br/>Revision {job.result_revision_id || '—'}</small></details></td>
        <td>{job.status === 'queued' && <button className="secondary" disabled={busy} onClick={() => act(async () => { await post(`/projects/${project}/jobs/${job.job_id}/cancel`, {}); })}>취소</button>}</td></tr>)}</tbody></table></div></section>
    </>}</>}
  </main></div>;
}

createRoot(document.getElementById('root')!).render(<App/>);
