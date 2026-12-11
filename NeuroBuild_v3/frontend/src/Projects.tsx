import { useState } from 'react';
import type { FormEvent } from 'react';
import { ArrowDownToLine, ArrowUpRight, Box, FileUp, FolderKanban, History, Plus } from 'lucide-react';
import { date, ifcUrl, importIfc, message, post, projectPath, request } from './api';
import type { Project } from './api';
import { usePoll } from './hooks';
import Viewer from './Viewer';

interface Props {
  projects?: Project[];
  error?: string;
  currentId: string;
  agentEnabled: boolean;
  onOpen: (project: Project) => void;
  onChange: () => void;
}

export default function Projects({ projects, error, currentId, agentEnabled, onOpen, onChange }: Props) {
  const [selectedId, setSelectedId] = useState<string | null>(currentId);
  const [creating, setCreating] = useState(false);
  const [name, setName] = useState('');
  const [busy, setBusy] = useState(false);
  const [issue, setIssue] = useState('');
  const [history, setHistory] = useState<{ snapshot: Project; head: number }>();
  const [upload, setUpload] = useState<{ file: File; project: Project }>();
  const selected = projects?.find(project => project.id === selectedId) ?? projects?.[0];
  const detail = usePoll<Project>(selected ? projectPath(selected.id) : null, 5000);
  const historyVisible = agentEnabled && history && history.snapshot.id === selected?.id;

  async function uploadRevision() {
    if (!upload || busy || !agentEnabled || upload.project.id !== selected?.id) return;
    setBusy(true);
    setIssue('');
    try {
      const imported = await importIfc(upload.project.id, upload.project.revision, upload.file);
      setUpload(undefined);
      onOpen(imported);
    } catch (problem) {
      setIssue(message(problem));
    } finally {
      setBusy(false);
      onChange();
      detail.refresh();
    }
  }

  async function inspectRevision(head: Project, revision: number) {
    setUpload(undefined);
    setBusy(true);
    setIssue('');
    try {
      const snapshot = await request<Project>(projectPath(head.id) + '/revisions/' + revision);
      setHistory({ snapshot, head: head.revision });
    } catch (problem) {
      setIssue(message(problem));
    } finally {
      setBusy(false);
    }
  }

  async function revert() {
    if (!history || !historyVisible || busy) return;
    setIssue('');
    setBusy(true);
    const { snapshot, head } = history;
    try {
      const restored = await post<Project>(`/agent/projects/${encodeURIComponent(snapshot.id)}/revert`, {
        base_revision: head, revision: snapshot.revision,
      });
      if (!snapshot.ifc_sha256 || restored.ifc_sha256 !== snapshot.ifc_sha256) {
        throw new Error('복원 응답의 IFC 해시가 선택한 Revision과 다릅니다. 변경 이력을 확인하세요.');
      }
      setHistory(undefined);
      onOpen(restored);
    } catch (problem) {
      setIssue(message(problem));
    } finally {
      onChange();
      detail.refresh();
      setBusy(false);
    }
  }

  async function create(event: FormEvent) {
    event.preventDefault();
    if (!name.trim() || busy) return;
    setBusy(true);
    setIssue('');
    try {
      const project = await post<Project>('/projects', { name: name.trim() });
      onChange();
      onOpen(project);
    } catch (problem) {
      setIssue(message(problem));
    } finally {
      setBusy(false);
    }
  }

  return <main className="main admin-main">
    <div className="page-heading">
      <div><div className="section-path"><FolderKanban size={15} /> 작업공간</div><h1>프로젝트 관리</h1><p className="page-description">프로젝트를 열고 IFC Revision 이력을 확인합니다.</p></div>
      <button className="button primary" onClick={() => setCreating(value => !value)} aria-expanded={creating}><Plus size={17} /> 새 프로젝트</button>
    </div>
    {creating && <form className="panel inline-form" onSubmit={create}>
      <label htmlFor="project-name">프로젝트 이름</label>
      <input className="field" id="project-name" value={name} maxLength={100} autoFocus required onChange={event => setName(event.target.value)} />
      <button className="button primary" type="submit" disabled={!name.trim() || busy}>생성하고 열기</button>
      <button className="button" type="button" onClick={() => setCreating(false)} disabled={busy}>취소</button>
    </form>}
    {(error || detail.error || issue) && <div className="feedback feedback-error" role="alert">{issue || error || detail.error}</div>}
    {historyVisible && <RevisionPreview key={history.snapshot.id + history.snapshot.revision} project={history.snapshot}
      active={history.head === detail.data?.revision} head={history.head}
      busy={busy} onClose={() => setHistory(undefined)} onRevert={() => void revert()} />}
    <div className="admin-split">
      <section className="panel table-panel">
        <header className="panel-header"><div className="panel-title"><FolderKanban size={17} /><h2>프로젝트 목록</h2></div><span className="quiet-tag">{projects?.length ?? '—'}</span></header>
        <div className="table-scroll"><table>
          <thead><tr><th>프로젝트</th><th>생성</th><th>최근 변경</th><th>Revision</th><th><span className="sr-only">작업실 열기</span></th></tr></thead>
          <tbody>{projects?.map(project => <tr key={project.id} className={project.id === selected?.id ? 'selected-row' : undefined}>
            <td><button className="table-link" type="button" disabled={busy} onClick={() => {
              setSelectedId(project.id); setHistory(undefined); setUpload(undefined); setIssue('');
            }}><Box size={16} />{project.name}</button></td>
            <td>{date(project.created_at)}</td><td>{date(project.updated_at)}</td><td><span className="revision-tag">REV {project.revision}</span></td>
            <td><button className="button small" type="button" disabled={busy} onClick={() => onOpen(project)}>열기 <ArrowUpRight size={13} /></button></td>
          </tr>)}</tbody>
        </table></div>
        {(!projects || projects.length === 0) && <div className="empty-state">{projects ? '생성된 프로젝트가 없습니다.' : '프로젝트를 불러오는 중입니다.'}</div>}
      </section>
      <section className="panel">
        <header className="panel-header"><div className="panel-title"><History size={17} /><h2>Revision 이력</h2></div></header>
        {selected && <div className="history-list">
          <strong>{selected.name}</strong>
          {agentEnabled && detail.data && !historyVisible && <div className="history-import">
            <label className="field-label" htmlFor="history-file">새 Revision에 IFC 가져오기</label>
            <input id="history-file" type="file" accept=".ifc" disabled={busy} key={selected.id + '/' + detail.data.revision}
              onChange={event => {
                const file = event.currentTarget.files?.[0];
                setUpload(file && detail.data ? { file, project: detail.data } : undefined);
              }} />
            {upload && upload.project.id === selected.id && (upload.project.revision === detail.data.revision ?
              <button className="button small" type="button" disabled={busy} onClick={() => void uploadRevision()}>
                <FileUp size={14} />{busy ? '처리 중' : `Revision ${upload.project.revision + 1}로 가져오기`}
              </button> : <p className="form-note">기준이 변경되었습니다. 이력을 확인하고 파일을 다시 선택하세요.</p>)}
          </div>}
          {detail.data?.revisions?.slice().sort((left, right) => right.revision - left.revision).map(revision => <article className="history-item" key={revision.revision}>
            <div><span className="revision-tag">REV {revision.revision}</span><time>{date(revision.created_at)}</time><p>{revision.description}</p></div>
            <div className="actions">
              {agentEnabled && <button className="button small" disabled={busy} type="button" aria-label={`Revision ${revision.revision} 조회`}
                onClick={() => detail.data && void inspectRevision(detail.data, revision.revision)}>조회</button>}
              <a className="button icon-button" aria-label={`Revision ${revision.revision} IFC 다운로드`} href={ifcUrl(selected.id, revision.revision)} download><ArrowDownToLine size={16} /></a>
            </div>
          </article>)}
          {!detail.data && <p className="muted">이력을 불러오는 중입니다.</p>}
        </div>}
      </section>
    </div>
  </main>;
}

interface RevisionPreviewProps {
  project: Project;
  head: number;
  active: boolean;
  busy: boolean;
  onClose: () => void;
  onRevert: () => void;
}

function RevisionPreview({ project, head, active, busy, onClose, onRevert }: RevisionPreviewProps) {
  const [selection, setSelection] = useState<string | null>(null);
  const [view, setView] = useState<'3d' | '2d'>('3d');
  return <section className="panel revision-preview" aria-label="Revision 조회">
    <header className="panel-header">
      <div className="panel-title"><History size={17} /><h2>{project.name} · Revision {project.revision}</h2></div>
      <div className="actions">
        <button className="button small" disabled={busy} type="button" onClick={onClose}>닫기</button>
        {project.revision < head && <button className="button primary small" disabled={!active || busy || !project.ifc_sha256}
          type="button" onClick={onRevert}>Revision {head + 1}로 복원</button>}
      </div>
    </header>
    <div className="event-content">
      {active ? '읽기 전용입니다. 복원하면 선택한 IFC가 새 Revision에 저장됩니다.' : '현재 Revision이 변경되었습니다. 이력을 다시 조회하세요.'}
      {project.ifc_sha256 && <code className="object-id">IFC SHA-256 {project.ifc_sha256}</code>}
      {project.warnings?.map(warning => <p key={warning}>{warning}</p>)}
    </div>
    <Viewer objects={project.objects ?? []} selectedId={selection} onSelect={setSelection}
      onMove={() => {}} moveDisabled preview={false} view={view} onViewChange={setView} sceneKey={project.id} />
  </section>;
}
