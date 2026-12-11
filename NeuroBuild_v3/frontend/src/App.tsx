import { useEffect, useState } from 'react';
import { Activity, AppWindow, Boxes, ChevronRight, CircleHelp, Database, FolderKanban, Network, Radio, Server, SquareKanban } from 'lucide-react';
import { date, message, post, projectPath, request } from './api';
import type { AgentStatus, Job, Operations, Project } from './api';
import { sessionId, usePoll } from './hooks';
import Studio from './Studio';
import Projects from './Projects';
import { CollaborationPage, MonitoringPage, OperationsPage } from './Admin';

const pages = [
  { key: 'studio', label: '설계 작업실', icon: SquareKanban },
  { key: 'projects', label: '프로젝트 관리', icon: FolderKanban },
  { key: 'collaboration', label: 'AI 협업 관제실', icon: Network },
  { key: 'monitoring', label: '서버 및 모델 관제실', icon: Server },
  { key: 'operations', label: '서비스 운영 관리', icon: Activity },
] as const;
type Page = typeof pages[number]['key'];

function currentPage(): Page {
  const key = window.location.hash.slice(1);
  return pages.find(page => page.key === key)?.key ?? 'studio';
}

export default function App() {
  const [page, setPage] = useState<Page>(currentPage);
  const [session] = useState(sessionId);
  const [projectId, setProjectId] = useState(() => localStorage.getItem('neurobuild-project') || 'demo');
  const [projectState, setProjectState] = useState<{ id: string; data?: Project; error?: string }>({ id: '' });
  const [projectGeneration, setProjectGeneration] = useState(0);
  const [jobId, setJobId] = useState<string | null>(null);
  const [sessionFailed, setSessionFailed] = useState<boolean | null>(null);
  const jobs = usePoll<Job[]>('/jobs', 1800);
  const agent = usePoll<AgentStatus>('/agent/status', 10000);
  const agentEnabled = !!agent.data?.enabled && !agent.error;
  const operations = usePoll<Operations>('/operations', 5000);
  const projects = usePoll<Project[]>('/projects', 5000);
  const project = projectState.id === projectId ? projectState.data : undefined;
  const projectError = projectState.id === projectId ? projectState.error : undefined;

  useEffect(() => {
    const update = () => setPage(currentPage());
    window.addEventListener('hashchange', update);
    return () => window.removeEventListener('hashchange', update);
  }, []);

  useEffect(() => {
    function heartbeat() {
      void post('/operations/session', { id: session }).then(
        () => setSessionFailed(false), () => setSessionFailed(true),
      );
    }
    heartbeat();
    const timer = window.setInterval(heartbeat, 12000);
    return () => window.clearInterval(timer);
  }, [session]);

  useEffect(() => {
    let disposed = false;
    const controller = new AbortController();
    request<Project>(projectPath(projectId), { signal: controller.signal }).then(
      data => { if (!disposed) setProjectState({ id: projectId, data }); },
      problem => { if (!disposed) setProjectState({ id: projectId, error: message(problem) }); },
    );
    return () => { disposed = true; controller.abort(); };
  }, [projectId, projectGeneration]);

  function navigate(next: Page) {
    setPage(next);
    window.location.hash = next;
  }

  function rememberProject(id: string) {
    localStorage.setItem('neurobuild-project', id);
    setProjectId(id);
  }

  function openProject(value: Project) {
    rememberProject(value.id);
    if (value.objects !== undefined) setProjectState({ id: value.id, data: value });
    setProjectGeneration(generation => generation + 1);
    navigate('studio');
  }

  function showJob(id: string) {
    setJobId(id);
    navigate('collaboration');
  }

  return <div className="app-shell">
    <aside className="sidebar">
      <a className="brand" href="#studio" aria-label="NeuroBuild 설계 작업실">
        <span className="brand-icon"><Boxes size={23} strokeWidth={1.8} /></span>
        <span><strong>NeuroBuild</strong><small>BIM WORKSPACE</small></span>
      </a>
      <nav className="navigation" aria-label="주 메뉴">
        <div className="nav-group"><span className="nav-label">작업공간</span>
          {pages.slice(0, 2).map(item => <NavItem key={item.key} item={item} active={page === item.key} />)}
        </div>
        <div className="nav-group"><span className="nav-label">관제 및 운영</span>
          {pages.slice(2).map(item => <NavItem key={item.key} item={item} active={page === item.key} />)}
        </div>
      </nav>
      <div className="sidebar-bottom"><AppWindow size={17} /><div><strong>로컬 작업공간</strong><small>NeuroBuild v3</small></div></div>
    </aside>
    <div className="app-body">
      <header className="topbar">
        <div className="breadcrumbs"><span>NeuroBuild</span><ChevronRight size={13} /><strong>{pages.find(item => item.key === page)?.label}</strong></div>
        <div className="topbar-meta">
          {operations.data?.paused && <span className="status-chip status-queued">신규 요청 일시 중지</span>}
          <span className={`server-pulse${sessionFailed === true ? ' offline' : sessionFailed === null ? ' checking' : ''}`}><Radio size={14} />{sessionFailed === true ? '서버 연결 끊김' : sessionFailed === null ? '연결 확인 중' : '로컬 서버 연결됨'}</span>
        </div>
      </header>
      {page === 'studio' && (
        project ? <Studio key={project.id} project={project} jobs={jobs.data ?? []} session={session} paused={operations.data?.paused ?? false}
          agentEnabled={agentEnabled} statusError={agent.error || jobs.error}
          onProject={data => { setProjectState({ id: data.id, data }); projects.refresh(); }}
          onRefreshProject={() => setProjectGeneration(value => value + 1)} onJobs={() => { jobs.refresh(); operations.refresh(); }} onCollaboration={showJob} />
          : <main className="main"><div className="page-heading"><h1>설계 작업실</h1></div><div role={projectError ? 'alert' : 'status'} className="panel empty-state">
            <CircleHelp size={24} /><p>{projectError || '작업공간을 불러오는 중입니다.'}</p>
            {projectError && <div className="actions"><button className="button" onClick={() => setProjectGeneration(value => value + 1)}>다시 연결</button><button className="button" onClick={() => navigate('projects')}>프로젝트 목록</button></div>}
          </div></main>
      )}
      {page === 'projects' && <Projects projects={projects.data} error={projects.error} currentId={projectId} onOpen={openProject}
        agentEnabled={agentEnabled} onChange={projects.refresh} />}
      {page === 'collaboration' && <CollaborationPage jobs={jobs.data} error={jobs.error} selectedId={jobId} onSelect={setJobId} />}
      {page === 'monitoring' && <MonitoringPage agent={agent.data} operations={operations.data} />}
      {page === 'operations' && <OperationsPage operations={operations.data} jobs={jobs.data} error={operations.error || jobs.error} session={session}
        onChange={() => { jobs.refresh(); operations.refresh(); }} onJob={showJob} />}
      <footer className="app-footer"><span><Database size={13} /> 로컬 데이터 저장</span><span>{project ? `Revision ${project.revision} · ${date(project.updated_at)}` : '127.0.0.1'}</span></footer>
    </div>
  </div>;
}

function NavItem({ item, active }: { item: typeof pages[number]; active: boolean }) {
  const Icon = item.icon;
  return <a className={`nav-link${active ? ' active' : ''}`} href={'#' + item.key} aria-current={active ? 'page' : undefined}><Icon size={17} /> <span>{item.label}</span></a>;
}
