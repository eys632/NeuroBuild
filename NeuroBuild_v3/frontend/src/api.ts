import type { BimObject } from './Viewer';

export type Command =
  | { type: 'move'; object_id: string; dx: number; dy: number }
  | { type: 'create_layout'; width: number; depth: number }
  | { type: 'add_exterior_windows' };

export interface Revision {
  revision: number;
  created_at: string;
  description: string;
}

export interface Project {
  id: string;
  name: string;
  created_at: string;
  updated_at: string;
  revision: number;
  objects?: BimObject[];
  revisions?: Revision[];
  warnings?: string[];
  ifc_native?: boolean;
  ifc_scene_bound?: boolean;
  ifc_sha256?: string;
}

export interface Preview {
  objects: BimObject[];
  description: string;
  warnings?: string[];
  ifc_sha256?: string;
  contract_sha256?: string | null;
}

export type Role = 'design' | 'review';
export type Mode = 'demo' | 'live' | 'agent';
export interface AgentStatus {
  enabled: boolean;
  models: Record<Role, string | null>;
}
interface ProductCondition {
  name?: string;
  ifc_class: string;
  shape: 'box' | 'circle' | 'triangle' | 'polygon';
  min: number[];
  size: number[];
  footprint?: string;
  above?: string;
  inside?: string;
}
export type DesignChange =
  | { op: 'add'; name: string; ifc_class: string; storey: string; min: number[]; size: number[];
      shape: ProductCondition['shape'] | 'open'; support?: string; cover?: string }
  | { op: 'edit'; guid: string; ifc_class: string; delta: number[]; rotation_deg: number; name?: string }
  | { op: 'delete'; guid: string; ifc_class: string };
export interface DesignContract {
  summary: string;
  assumptions: string[];
  sha256: string;
  intent?: {
    goal: string;
    requirements: string[];
    targets?: { quote: string; role: string; op: DesignChange['op']; ifc_class: string;
      physical_form: string; existing: string; reference: string; relation: string; count: number }[];
  };
  rule: { action: 'add'; products: ProductCondition[] } |
    { action: 'transform'; ifc_class: string; delta: number[]; rotation_deg: number } |
    { action: 'changes'; items: DesignChange[] };
}
export interface Candidate {
  id: string;
  authorized: boolean;
  status: 'pending' | 'draft' | 'approved' | 'rejected' | 'expired' | 'stale';
  unverified?: string[];
  sha256: string;
  base_sha256: string;
  expires_at: string;
  checks: Record<string, boolean>;
  changes: {
    height_basis?: 'storey_placement' | 'model_origin_assumption';
    new_objects?: { guid: string; ifc_class: string; name?: string; size_m?: number[]; min_m?: number[];
      volume_m3?: number; xy_contact_m2?: number; gap_m?: number; storey?: string }[];
    changes?: { guid: string; ifc_class: string; op?: 'edit' | 'delete'; name?: string; original_name?: string;
      translation_m?: number[]; orientation?: number[][] }[];
  };
  versions: { contract?: string; requirements: string; [key: string]: string | undefined };
}
export function candidatePath(id: string) {
  return '/agent/candidates/' + encodeURIComponent(id);
}
export const candidateStates: Record<Candidate['status'], string> = {
  pending: '승인 대기', draft: '검토용 초안', approved: '저장 완료', rejected: '거절됨', expired: '기한 만료', stale: '기준 변경',
};
export const resultStates: Record<string, string> = {
  needs_info: '추가 정보 필요', unverified: '미검증', draft: '검토용 초안', mismatch: '요청 불일치',
  requirements_failed: '조건 미충족', review_rejected: '검토 반려', validation_failed: '독립 검사 오류',
  python_failed: '코드 실행 실패', ifc_failed: 'IFC 무결성 실패', model_failed: '모델 호출 실패',
  tool_failed: '조사 실패', generation_failed: '코드 생성 실패', format_error: '응답 형식 오류',
  budget: '작업 한도 도달', execution_blocked: '실행 차단', infrastructure_failed: '환경 오류',
  duplicate_diagnostic: '오류 반복', duplicate_code: '코드 반복', review_failed: '검토 실패',
  expert: '전문가 검토 필요', expert_required: '전문가 검토 필요',
};
export function jobLabel(job: Job) {
  if (job.candidate) return candidateStates[job.candidate.status];
  if (job.status === 'failed' && job.agent_result_status) return resultStates[job.agent_result_status] ?? statuses.failed;
  return statuses[job.status];
}
export type DemoScenario = 'move' | 'create_layout';
export type JobStatus = 'queued' | 'running' | 'completed' | 'failed' | 'cancelled';

export interface AgentEvent {
  id: string | number;
  timestamp: string;
  sender: string;
  recipient?: string | null;
  kind: string;
  summary: string;
  role?: Role | null;
  model?: string | null;
  model_call?: boolean;
  payload?: unknown;
  proposal_version?: number | null;
  duration_ms?: number | null;
}

export interface Job {
  id: string;
  project_id: string;
  base_revision: number;
  prompt: string;
  mode: Mode;
  demo_scenario?: DemoScenario | null;
  status: JobStatus;
  created_at: string;
  started_at?: string | null;
  finished_at?: string | null;
  selected_object_id?: string | null;
  command?: Command | null;
  error?: string | null;
  events: AgentEvent[];
  model_calls?: Record<Role, number>;
  candidate?: Candidate | null;
  contract?: DesignContract | null;
  agent_result_status?: string;
  authorized?: boolean;
  direct_move?: boolean;
}

export interface Operations {
  paused: boolean;
  sessions: { id: string; last_seen: string }[];
  counts: Record<JobStatus | 'total', number>;
}

export interface Sample {
  timestamp: string;
  cpu_percent: number | null;
  gpu_percent: number | null;
  ram_percent: number | null;
}

export interface Model {
  role: Role;
  name: string | null;
  available: boolean | null;
  resident: boolean | null;
  inferring: boolean | null;
  recent_latency_ms: number | null;
  tokens_per_second: number | null;
  error: string | null;
  request_state?: string;
}

export interface Monitoring {
  timestamp: string;
  uptime_seconds: number;
  cpu_percent: number | null;
  ram_used: number | null;
  ram_total: number | null;
  disk_used: number | null;
  disk_total: number | null;
  gpu_percent: number | null;
  gpu_memory_used: number | null;
  gpu_memory_total: number | null;
  gpu_temperature: number | null;
  gpu_power: number | null;
  models: Model[];
  history: Sample[];
}

export class ApiError extends Error {
  constructor(message: string, public status: number) {
    super(message);
  }
}

export async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch('/api' + path, init);
  } catch {
    throw new Error('서버에 연결할 수 없습니다. 로컬 서버 상태를 확인하세요.');
  }
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    const detail = typeof body.detail === 'string' ? body.detail
      : Array.isArray(body.detail) ? body.detail.map((issue: { msg?: string }) => issue.msg).join(' · ')
      : '';
    throw new ApiError(detail || `요청이 실패했습니다 (HTTP ${response.status}).`, response.status);
  }
  if (response.status === 204) return undefined as T;
  return await response.json() as T;
}

export function post<T>(path: string, data: unknown) {
  return request<T>(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  });
}

export function projectPath(id: string) {
  return '/projects/' + encodeURIComponent(id);
}

export function ifcUrl(id: string, revision: number) {
  return '/api' + projectPath(id) + '/revisions/' + revision + '/ifc';
}

export function importIfc(id: string, revision: number, file: File) {
  if (!file.name.toLowerCase().endsWith('.ifc')) throw new Error('STEP .ifc 파일을 선택하세요.');
  if (!file.size || file.size > 16 * 1024 * 1024) throw new Error('0바이트보다 크고 16 MiB 이하인 IFC 파일을 선택하세요.');
  const params = new URLSearchParams({ filename: file.name, base_revision: String(revision) });
  return request<Project>(projectPath(id) + '/import?' + params.toString(), {
    method: 'POST',
    headers: { 'Content-Type': 'application/octet-stream' },
    body: file,
  });
}

export const roles: Record<Role, string> = { design: '건축설계팀', review: '기획·검토팀' };
export const statuses: Record<JobStatus, string> = {
  queued: '대기 중', running: '실행 중', completed: '완료', failed: '실패', cancelled: '취소',
};

const dateFormatter = new Intl.DateTimeFormat('ko-KR', {
  month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit',
});
const timeFormatter = new Intl.DateTimeFormat('ko-KR', {
  hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false,
});
export const date = (value?: string | null) => value ? dateFormatter.format(new Date(value)) : '—';
export const time = (value?: string | null) => value ? timeFormatter.format(new Date(value)) : '—';
export const message = (error: unknown) => error instanceof Error ? error.message : String(error);
