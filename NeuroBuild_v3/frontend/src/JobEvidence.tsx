import type { DesignContract, Job } from './api';

const number = new Intl.NumberFormat('ko-KR', { maximumFractionDigits: 6, useGrouping: false });
const xyz = (values: number[]) => values.map((n, i) => 'XYZ'[i] + ' ' + number.format(n)).join(' · ') + ' m';
const shapes = { box: '직육면체', circle: '원기둥', triangle: '삼각기둥', polygon: '다각기둥' };

function describe(rule: DesignContract['rule']) {
  if (rule.action === 'transform') return `선택한 ${rule.ifc_class} · 이동 ${xyz(rule.delta)} · 회전 ${number.format(rule.rotation_deg)}°`;
  const classes = [...new Set(rule.products.map(p => p.ifc_class))];
  const basis = rule.products[0];
  const count = rule.products.length;
  const placement = basis.footprint && basis.above
    ? `${basis.footprint}의 평면 외곽에 맞춰 ${basis.above} 상단(Z ${number.format(basis.min[2])} m)에 배치합니다.`
    : basis.inside ? `${basis.inside}의 평면 범위 안에 배치합니다.` : '표시한 월드 좌표에 배치합니다.';
  return `${classes.join(', ')} ${count}개를 추가합니다. ${placement}`;
}

export function ContractBrief({ plan, compact = false }: { plan: DesignContract; compact?: boolean }) {
  const rule = plan.rule;
  return <section className="contract-brief" aria-label="작업 조건 및 기본 가정">
    <strong>설계 조건</strong>
    <p>{describe(rule)}</p>
    {!compact && rule.action === 'add' && <div className="contract-basis">
      <strong>독립 검사 기준</strong>
      {rule.products.map((item, index) => <div key={index}>
        {item.name && <p>{item.name}</p>}
        <p>{item.ifc_class} · {shapes[item.shape]} · {item.size.map(n => number.format(n)).join(' × ')} m</p>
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

const guidance: Record<string, string> = {
  needs_info: '변경할 대상과 필요한 치수 또는 기준 위치를 구체적으로 알려주세요.',
  unverified: '요청 전체를 독립적으로 확인할 근거가 부족합니다. 대상과 치수, 기준 위치를 확인해 주세요.',
  validation_failed: '독립 검사 결과를 확인할 수 없습니다. 협업 기록에서 검사 오류를 확인하세요.',
  requirements_failed: '측정한 결과가 요청 조건에 맞지 않습니다. 협업 기록에서 미충족 항목을 확인하세요.',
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
  if (job.status !== 'failed') return null;
  const state = job.agent_result_status ?? '';
  const question = state === 'needs_info';
  const title = question ? '확인 질문' : state === 'unverified' ? '검증할 수 없는 조건' : '처리 중단';
  const detail = job.error?.trim();
  const reason = detail && /[가-힣]/.test(detail) ? detail : guidance[state] ?? '협업 기록에서 중단된 단계와 오류를 확인하세요.';
  return <div className={'job-guidance' + (question ? ' needs-info' : '')} role="status">
    <strong>{title}</strong>
    <p>{reason}</p>
    {job.mode === 'agent' && <p>{question ? '원래 요청에 답을 덧붙여 다시 보내세요.' : '승인할 후보가 생성되지 않았습니다.'}</p>}
    {job.mode === 'live' && <p>기존 LLM은 정해진 배치·이동·창문 기능만 지원합니다.</p>}
  </div>;
}
