import { useEffect, useState } from 'react';
import { Download, Shield } from 'lucide-react';
import { message, request } from './api';
import { usePoll } from './hooks';
import Viewer from './Viewer';
import type { BimObject } from './Viewer';

type RunState = 'running' | 'succeeded' | 'failed' | 'timed_out' | 'resource_limited';
type VerificationState = 'passed' | 'failed' | 'not_run';

interface SandboxRun {
  job_id: string;
  status: RunState;
  duration_ms: number | null;
  stdout: string;
  stderr: string;
  error: string | null;
  resource_violation: string | null;
  verification: { status: VerificationState; detail: string };
  artifact_available: boolean;
}

interface SandboxStatus {
  status: 'ready' | 'unconfigured' | 'unavailable';
  detail: string;
  latest: SandboxRun | null;
}

interface Scene {
  objects: BimObject[];
  warnings: string[];
}

const runStates: Record<RunState, string> = {
  running: '실행 중', succeeded: '완료', failed: '실패',
  timed_out: '실행시간 초과', resource_limited: '자원 제한 초과',
};
const verificationStates: Record<VerificationState, string> = {
  passed: '검증 통과', failed: '검증 실패', not_run: '미검증',
};
const duration = new Intl.NumberFormat('ko-KR', { maximumFractionDigits: 2 });

export default function SandboxDiagnostics({ scoped = false }: { scoped?: boolean }) {
  const { data, error } = usePoll<SandboxStatus>('/sandbox/status', 5000);
  const run = data?.latest;
  const hasArtifact = run?.artifact_available && run.status === 'succeeded' && run.verification.status === 'passed';
  let connection = 'VM 연결 확인 중';
  if (error || data?.status === 'unavailable') connection = 'VM 연결 미확인';
  else if (data?.status === 'ready') connection = 'VM 준비 완료';
  else if (data?.status === 'unconfigured') connection = 'VM 미설정';

  return <section className="panel" aria-labelledby="sandbox-diagnostics-title">
    <header className="panel-header">
      <div className="panel-title"><Shield size={17} /><h2 id="sandbox-diagnostics-title">Hyper-V 샌드박스</h2></div>
      <span className="status-chip">{connection}</span>
    </header>
    {(error || data?.detail) && <p className="event-content muted">{error || data?.detail}</p>}
    {run ? <div className="sandbox-run">
      <dl className="agent-meta">
        <div><dt>최근 격리 작업</dt><dd>{run.job_id}</dd></div>
        <div><dt>실행 상태</dt><dd>{runStates[run.status]}</dd></div>
        <div><dt>실행시간</dt><dd>{run.duration_ms == null ? '미측정' : `${duration.format(run.duration_ms / 1000)}초`}</dd></div>
        <div><dt>IFC 검증</dt><dd>{verificationStates[run.verification.status]}</dd></div>
      </dl>
      {run.verification.detail && <p className="event-content">{run.verification.detail}</p>}
      {run.resource_violation && <p className="feedback feedback-warning">자원 제한 {run.resource_violation}</p>}
      {run.error && <p className="feedback feedback-error" role="alert">{run.error}</p>}
      {run.stdout && <details className="event-details"><summary>표준 출력</summary><pre>{run.stdout}</pre></details>}
      {run.stderr && <details className="event-details"><summary>표준 오류</summary><pre>{run.stderr}</pre></details>}
      {hasArtifact && <ResultViewer key={run.job_id} jobId={run.job_id} />}
    </div> : <div className="empty-state">{scoped ? '내 작업의 VM 실행 결과는 AI 협업 관제실에서 확인하세요.' :
      data ? '기록된 격리 작업이 없습니다.' : '격리 작업의 결과를 확인할 수 없습니다.'}</div>}
  </section>;
}

export function ResultViewer({ jobId, path = `/sandbox/jobs/${encodeURIComponent(jobId)}` }: { jobId: string; path?: string }) {
  const [result, setResult] = useState<{ scene?: Scene; error?: string }>({});
  const [selected, setSelected] = useState<string | null>(null);
  const [view, setView] = useState<'3d' | '2d'>('3d');

  useEffect(() => {
    const controller = new AbortController();
    request<Scene>(`${path}/scene`, { signal: controller.signal }).then(
      scene => { if (!controller.signal.aborted) setResult({ scene }); },
      cause => { if (!controller.signal.aborted) setResult({ error: message(cause) }); },
    );
    return () => controller.abort();
  }, [path]);

  return <div className="sandbox-result">
    {result.scene && <div className="actions">
      <a className="button small" href={`/api${path}/ifc`} download><Download size={15} /> 검증 IFC 다운로드</a>
    </div>}
    {result.error && <p className="feedback feedback-error" role="alert">{result.error}</p>}
    {!result.scene && !result.error && <p className="event-content" role="status">검증된 형상을 불러오는 중입니다.</p>}
    {result.scene && <>
      <Viewer objects={result.scene.objects} selectedId={selected} onSelect={setSelected} onMove={() => {}}
        preview={false} view={view} onViewChange={setView} moveDisabled sceneKey={jobId} />
      {result.scene.warnings.length > 0 && <ul className="event-content">
        {result.scene.warnings.map((warning, index) => <li key={`${index}:${warning}`}>{warning}</li>)}
      </ul>}
    </>}
  </div>;
}
