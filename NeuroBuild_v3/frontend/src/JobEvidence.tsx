import type { Candidate, DesignChange, DesignContract, Job } from './api';
import { jobLabel } from './api';

const number = new Intl.NumberFormat('ko-KR', { maximumFractionDigits: 6, useGrouping: false });
const xyz = (values: number[]) => values.map((n, i) => 'XYZ'[i] + ' ' + number.format(n)).join(' · ') + ' m';
const shapes = { box: '직육면체', circle: '원기둥', triangle: '삼각기둥', polygon: '다각기둥', open: '자유 형상' };
const size = (values: number[]) => values.map(n => number.format(n)).join(' × ') + ' m';
const operations = { add: '추가', edit: '수정', delete: '삭제' };

function describe(rule: DesignContract['rule']) {
  if (rule.action === 'changes') {
    const groups = new Map<string, number>();
    for (const item of rule.items) {
      const label = item.ifc_class + ' ' + operations[item.op];
      groups.set(label, (groups.get(label) ?? 0) + 1);
    }
    return [...groups].map(([label, count]) => label + ' ' + count + '개').join(' · ');
  }
  if (rule.action === 'transform') return `선택한 ${rule.ifc_class} · 이동 ${xyz(rule.delta)} · 회전 ${number.format(rule.rotation_deg)}°`;
  const classes = [...new Set(rule.products.map(p => p.ifc_class))];
  const basis = rule.products[0];
  const count = rule.products.length;
  const placement = basis.footprint && basis.above
    ? `${basis.footprint}의 평면 외곽에 맞춰 ${basis.above} 상단(Z ${number.format(basis.min[2])} m)에 배치합니다.`
    : basis.inside ? `${basis.inside}의 평면 범위 안에 배치합니다.` : '표시한 월드 좌표에 배치합니다.';
  return `${classes.join(', ')} ${count}개를 추가합니다. ${placement}`;
}

function PlannedChange({ item }: { item: DesignChange }) {
  return <div>
    <p><b>{operations[item.op]}</b> · {item.ifc_class}{item.op !== 'delete' && item.name && ' · ' + item.name}</p>
    {item.op === 'add' ? <>
      <p>{shapes[item.shape]} · {size(item.size)}</p><p>최소 좌표 {xyz(item.min)}</p>
      <p>소속 층 · <code>{item.storey}</code></p>
      {item.support && <p>접촉 대상 · <code>{item.support}</code></p>}
      {item.cover && <p>외곽 기준 · <code>{item.cover}</code></p>}
    </> : <>
      <p>대상 · <code>{item.guid}</code></p>
      {item.op === 'edit' && <>
        {item.delta.some(v => v !== 0) && <p>이동 {xyz(item.delta)}</p>}
        {item.rotation_deg !== 0 && <p>회전 {number.format(item.rotation_deg)}°</p>}
      </>}
    </>}
  </div>;
}

export function ContractBrief({ plan, compact = false }: { plan: DesignContract; compact?: boolean }) {
  const rule = plan.rule;
  return <section className="contract-brief" aria-label="작업 조건 및 기본 가정">
    {rule.action === 'changes' && <div className="plan-intent">
      <strong>에이전트가 이해한 요청</strong>
      <p>{plan.intent?.goal || plan.summary}</p>
      {!compact && !!plan.intent?.requirements?.length && <ul>{plan.intent.requirements.map((s, i) => <li key={i}>{s}</li>)}</ul>}
      {!compact && plan.intent?.targets?.map((target, i) => <div className="intent-target" key={i}>
        <p><b>원문 표현</b> · {target.quote} · {operations[target.op]} {target.count}개</p>
        <p>용도 · {target.role}</p>
        <p>형태 · {target.physical_form}</p>
        {target.existing && <p>수정 대상 · {target.existing}</p>}
        {target.reference && <p>참조 객체 · {target.reference} {target.relation}</p>}
      </div>)}
    </div>}
    <strong>설계 조건</strong>
    <p>{describe(rule)}</p>
    {!compact && rule.action === 'changes' && <div className="contract-basis">
      <strong>코드 제출 전 검사 기준</strong>
      {rule.items.map((item, index) => <PlannedChange key={index} item={item} />)}
    </div>}
    {!compact && rule.action === 'add' && <div className="contract-basis">
      <strong>독립 검사 기준</strong>
      {rule.products.map((item, index) => <div key={index}>
        {item.name && <p>{item.name}</p>}
        <p>{item.ifc_class} · {shapes[item.shape]} · {size(item.size)}</p>
        <p>최소 좌표 {xyz(item.min)}</p>
        {item.footprint && <p>평면 범위 기준 · {item.footprint}</p>}
        {item.above && <p>높이 기준 · {item.above} 상단</p>}
        {item.inside && <p>배치 범위 · {item.inside} 내부</p>}
      </div>)}
    </div>}
    {plan.assumptions.length > 0 && <div className="contract-assumptions">
      <strong>기본 가정</strong>
      <ul>{plan.assumptions.map((note, index) => <li key={index}>{note}</li>)}</ul>
    </div>}
    {!compact && <p className="contract-limit">표시한 조건을 확인하세요. 구조 안전, 법규, 시공 가능성은 별도 검토가 필요합니다.</p>}
  </section>;
}

export function MeasuredChanges({ candidate }: { candidate: Candidate }) {
  const { new_objects = [], changes = [] } = candidate.changes;
  if (!new_objects.length && !changes.length) return null;
  return <section className="measured-changes" aria-label="후보 IFC 실측 결과">
    <strong>후보 IFC 실측 결과</strong>
    {new_objects.map(item => <div key={item.guid}>
      <p><b>추가</b> · {item.ifc_class} {item.name}</p>
      {item.size_m && <p>실측 {size(item.size_m)}</p>}
      {item.min_m && <p>최소 좌표 {xyz(item.min_m)}</p>}
      {item.volume_m3 != null && <p>체적 {number.format(item.volume_m3)} ㎥</p>}
      {item.xy_contact_m2 != null && <p>접촉면 투영 {number.format(item.xy_contact_m2)} ㎡</p>}
      {item.gap_m != null && <p>기준면과 높이 차이 {number.format(item.gap_m)} m</p>}
      <code className="object-id">{item.guid}</code>
    </div>)}
    {changes.map(item => <div key={item.guid}>
      <p><b>{item.op === 'delete' ? '삭제' : '수정'}</b> · {item.ifc_class} {item.name}</p>
      {item.original_name && item.original_name !== item.name && <p>이전 이름 · {item.original_name}</p>}
      {item.translation_m && <p>이동 {xyz(item.translation_m)}</p>}
      <code className="object-id">{item.guid}</code>
    </div>)}
  </section>;
}

export function DraftNotice({ candidate }: { candidate: Candidate }) {
  return <div className="job-guidance needs-info" role="status">
    <strong>미검증 항목</strong>
    {candidate.unverified?.length
      ? <ul>{candidate.unverified.map((s, i) => <li key={i}>{s}</li>)}</ul>
      : <p>일부 설계 조건을 확인하지 못했습니다.</p>}
    <p>검토용 초안은 승인하거나 다운로드할 수 없습니다. 기존 도면은 유지됩니다.</p>
  </div>;
}

const guidance: Record<string, string> = {
  needs_info: '변경할 대상과 필요한 치수 또는 기준 위치를 구체적으로 알려주세요.',
  expert: '요청한 판단에는 전문가의 검토가 필요합니다.',
  expert_required: '요청한 판단에는 전문가의 검토가 필요합니다.',
  unverified: '요청 전체를 독립적으로 확인할 근거가 부족합니다. 대상과 치수, 기준 위치를 확인해 주세요.',
  validation_failed: '독립 검사 결과를 확인할 수 없습니다. 협업 기록에서 검사 오류를 확인하세요.',
  requirements_failed: '측정한 결과가 요청 조건에 맞지 않습니다. 협업 기록에서 미충족 항목을 확인하세요.',
  mismatch: '요청한 대상이나 조건과 결과가 일치하지 않습니다. 협업 기록에서 차이를 확인하세요.',
  tool_failed: '도면이나 설치된 API를 조사하며 오류가 발생했습니다. 협업 기록에서 조사 결과를 확인하세요.',
  review_failed: '요청과 설계 조건을 대조하지 못했습니다. 협업 기록에서 검토 단계를 확인하세요.',
  generation_failed: '설계 프로그램을 완성하지 못했습니다. 협업 기록에서 생성 단계를 확인하세요.',
  format_error: '모델이 반환한 작업 내용이 필요한 형식과 다릅니다.',
  review_rejected: '검토 단계에서 수정이 필요하다고 판단했습니다. 검토 의견을 확인하세요.',
  duplicate_diagnostic: '같은 검증 문제가 반복되어 수정을 중단했습니다. 협업 기록에서 측정값을 확인하세요.',
  duplicate_code: '같은 코드가 다시 제출되어 수정을 중단했습니다.',
  budget: '허용된 작업 한도에 도달했습니다. 요청 범위를 나누어 주세요.',
  python_failed: '격리 환경에서 코드를 실행하지 못했습니다. 협업 기록에서 오류를 확인하세요.',
  ifc_failed: '생성한 IFC가 구조 또는 형상 검사를 통과하지 못했습니다.',
  execution_blocked: '권한 또는 자원 제한으로 실행을 중단했습니다.',
  model_failed: '모델 호출에 실패했습니다. 서버 및 모델 관제실을 확인하세요.',
  infrastructure_failed: '모델과 격리 실행 환경의 준비 상태를 확인하세요.',
};

export function JobGuidance({ job }: { job: Job }) {
  if (job.candidate?.status === 'draft') return <DraftNotice candidate={job.candidate} />;
  if (job.status !== 'failed') return null;
  const state = job.agent_result_status ?? '';
  const question = state === 'needs_info';
  const title = question ? '확인 질문' : state === 'unverified' ? '검증할 수 없는 조건' : state ? jobLabel(job) : '처리 중단';
  const detail = job.error?.trim();
  const reason = detail && /[가-힣]/.test(detail) ? detail : guidance[state] ?? '협업 기록에서 중단된 단계와 오류를 확인하세요.';
  return <div className={'job-guidance' + (question ? ' needs-info' : '')} role="status">
    <strong>{title}</strong>
    <p>{reason}</p>
    {job.mode === 'agent' && <p>{question ? '원래 요청에 답을 덧붙여 다시 보내세요.' : '승인할 후보가 생성되지 않았습니다.'}</p>}
    {job.mode === 'live' && <p>기존 LLM은 정해진 배치·이동·창문 기능만 지원합니다.</p>}
  </div>;
}
