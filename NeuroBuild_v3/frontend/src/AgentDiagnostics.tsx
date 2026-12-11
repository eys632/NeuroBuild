import { useEffect, useState } from 'react';
import { Code2 } from 'lucide-react';
import { message, request } from './api';
import { usePoll } from './hooks';
import { ResultViewer } from './SandboxDiagnostics';

const states: Record<string, string> = {
  pending: '작업 진행 중', preflight_failed: '실행 준비 확인 실패', model_failed: '모델 호출 실패',
  tool_failed: '도구 호출 실패', generation_failed: '코드 생성 실패', format_error: '코드 형식 오류',
  python_failed: 'Python 실행 실패', ifc_failed: 'IFC 구조 검증 실패',
  requirements_failed: '요구사항 검증 실패', requirements_unassessed: '요구사항 미판정', validation_failed: '독립 검증 실행 오류',
  passed: '요구사항 검증 통과', archive_error: '기록 확인 불가',
};
const root = '/agent-experiments';
const pageSize = 24;
const seconds = (ms?: number | null) => typeof ms === 'number' ? `${(ms / 1000).toLocaleString('ko-KR', { maximumFractionDigits: 3 })}초` : '미측정';
const format = (value: unknown) => typeof value === 'string' ? value : JSON.stringify(value, null, 2);
const origins: Record<string, string> = {
  initial_context: '초기 정보 조회', model: '모델 요청', model_submission: '모델 제출', executor: '실행기',
};

type Summary = { job_id: string; batch_id?: string; case_id?: string; repeat?: number; created_at?: string; status: string; custom_request?: boolean };
interface Detail extends Summary {
  attempt_id: string; request: string; revision: unknown; input_sha256: string | null;
  model: { name?: string; digest?: string }; plan: string; error: string | null;
  tools: { origin?: string; name: string; arguments: unknown; result: unknown; error?: string }[];
  raw_response: string; code: string; code_sha256: string | null; candidate_sha256: string | null;
  model_calls: unknown[]; conditions?: unknown; selected_ids?: string[];
  model_ms: number | null; execution_ms: number | null; validation: unknown; has_candidate: boolean;
  runner: null | { job_id: string; status: string; error: string | null; stderr: string; stdout: string;
    resource_violation: string | null; verification: { status: string; detail: string } };
}

function TextRecord({ title, value }: { title: string; value: unknown }) {
  if (value == null || value === '') return null;
  return <details className="event-details"><summary>{title}</summary><pre>{format(value)}</pre></details>;
}

function Attempt({ row }: { row: Summary }) {
  const [data, setData] = useState<Detail>();
  const [error, setError] = useState('');
  const path = `${root}/${encodeURIComponent(row.job_id)}`;
  useEffect(() => {
    const controller = new AbortController();
    let timer: number;
    async function refresh() {
      try {
        const value = await request<Detail>(path, { signal: controller.signal });
        if (controller.signal.aborted) return;
        setData(value);
        setError('');
        if (value.status === 'pending') timer = window.setTimeout(refresh, 4000);
      } catch (cause) {
        if (controller.signal.aborted) return;
        setError(message(cause));
        timer = window.setTimeout(refresh, 10000);
      }
    }
    void refresh();
    return () => { controller.abort(); window.clearTimeout(timer); };
  }, [path, row.status]);

  if (error) return <p className="feedback feedback-error" role="alert">{error}</p>;
  if (!data) return <p className="event-content muted" role="status">실험 기록을 불러오는 중입니다.</p>;
  let state = states[data.status] ?? data.status;
  if (data.status === 'pending') {
    if (data.runner) state = 'VM 실행 종료 · 검증 결과 대기';
    else if (data.code) state = '코드 제출 완료 · VM 결과 대기';
    else if (data.plan) state = '작업 계획 수신 · 코드 제출 대기';
    else if (data.tools.length) state = '모델 입력 정보 준비 중';
    else state = '실행 준비 확인 중';
  }
  return <article className="phase2-attempt" data-experiment={data.job_id} aria-label="선택한 실험 기록">
    <p className="event-content"><strong>{data.request}</strong></p>
    <dl className="agent-meta">
      <div><dt>설계·코딩 모델</dt><dd>{data.model.name || '모델 정보 없음'}{data.model.name && !data.model_calls.length && ' (응답 미확인)'}</dd></div>
      <div><dt>판정</dt><dd>{state}</dd></div>
      <div><dt>모델 응답 시간</dt><dd>{seconds(data.model_calls.length ? data.model_ms : null)}</dd></div>
      <div><dt>VM 실행시간</dt><dd>{seconds(data.runner ? data.execution_ms : null)}</dd></div>
    </dl>
    {data.error && <p className="feedback feedback-error" role="alert">{data.error}</p>}
    <TextRecord title="작업 조건 및 선택 객체" value={{ 조건: data.conditions, '선택 GlobalId': data.selected_ids }} />
    {data.plan && <p className="event-content"><strong>작업 계획</strong> {data.plan}</p>}
    {data.tools.length > 0 && <details className="event-details"><summary>도구 호출 및 조회 결과 ({data.tools.length})</summary>
      <ol>{data.tools.map((call, i) => <li key={i}><TextRecord title={call.origin ? `${call.name} · ${origins[call.origin] ?? call.origin}` : call.name}
        value={{ 입력: call.arguments, 결과: call.result, 오류: call.error }} /></li>)}</ol>
    </details>}
    <TextRecord title="모델 응답 원문" value={data.raw_response} />
    {data.model_calls.length > 0 && <TextRecord title="호출별 모델 측정값" value={data.model_calls} />}
    <TextRecord title="생성된 Python 코드" value={data.code} />
    {data.runner && <TextRecord title="격리 실행 및 IFC 구조 검증" value={data.runner} />}
    <TextRecord title="요구사항 독립 검증 결과" value={data.validation} />
    <TextRecord title="작업 식별자 및 SHA-256" value={{
      '작업 ID': data.job_id, '시도 ID': data.attempt_id, '실험 배치': data.batch_id, '기준 Revision': data.revision,
      '기준 IFC': data.input_sha256, '생성 코드': data.code_sha256, '후보 IFC': data.candidate_sha256,
      '모델 정보': data.model,
    }} />
    {data.has_candidate && <ResultViewer jobId={row.job_id} path={path} />}
  </article>;
}

export default function AgentDiagnostics() {
  const [offset, setOffset] = useState(0);
  const [chosen, setChosen] = useState('');
  const { data, error } = usePoll<{ attempts: Summary[]; total: number }>(`${root}?offset=${offset}&limit=${pageSize}`, 5000);
  const row = data?.attempts.find(attempt => attempt.job_id === chosen) ?? data?.attempts[0];
  const batches = new Map<string, Summary[]>();
  for (const attempt of data?.attempts ?? []) {
    const key = attempt.batch_id || '';
    const group = batches.get(key);
    if (group) group.push(attempt);
    else batches.set(key, [attempt]);
  }
  return <section className="panel" aria-labelledby="agent-diagnostics-title">
    <header className="panel-header"><div className="panel-title"><Code2 size={17} />
      <h2 id="agent-diagnostics-title">코드 생성 Agent 실험</h2></div>
      <span className="quiet-tag">Ollama · 합성 IFC</span>
    </header>
    {error && <p className="feedback feedback-error" role="alert">{error}</p>}
    {row && data ? <div className="sandbox-run">
      <label className="job-select"><span>실험 기록</span><select value={row.job_id} onChange={event => setChosen(event.target.value)}>
        {Array.from(batches, ([batch, attempts]) => <optgroup key={batch} label={batch ? `실험 배치 ${batch.slice(0, 8)}` : '미분류 기록'}>
          {attempts.map(attempt => <option key={attempt.job_id} value={attempt.job_id}>{attempt.case_id
          ? `${attempt.custom_request ? '사용자 요청 · 합성 IFC' : '실험'} ${attempt.case_id} · ${attempt.repeat}회차 · ${states[attempt.status] ?? attempt.status}`
          : states.archive_error} · {attempt.created_at ? new Date(attempt.created_at).toLocaleString('ko-KR') : attempt.job_id}</option>)}
        </optgroup>)}
      </select></label>
      {(offset > 0 || data.total > offset + pageSize) && <div className="actions">
        <button className="button small" disabled={offset === 0} onClick={() => setOffset(v => Math.max(0, v - pageSize))}>더 최근 기록</button>
        <button className="button small" disabled={offset + pageSize >= data.total} onClick={() => setOffset(v => v + pageSize)}>이전 기록</button>
      </div>}
      <Attempt key={row.job_id} row={row} />
    </div> : !error && <p className="empty-state">{data ? '기록된 실험이 없습니다.' : '실험 목록을 불러오는 중입니다.'}</p>}
  </section>;
}
