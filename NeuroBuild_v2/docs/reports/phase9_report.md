# Phase9 — 실제 API와 IFC Viewer 연결

2026-09-29 KST. React/TypeScript 화면은 project 생성·선택, binary IFC 업로드, 자연어 요청, 실제 inventory 후보, 별도 Target/Proposal 행위, Revision 비교·download를 실제 API에 연결한다. 화면 상태는 DB snapshot에서 복원하고 queued만 취소 가능하다. stale Proposal은 화면에서도 실행을 막으며 API/Worker가 다시 검증한다. Modify는 현재 head에서 새 요청을 작성하게 하며 기존 승인 내용을 바꾸지 않는다.

IFC Engine과 분리한 ViewerBuilder가 실제 IFC geometry를 tessellate하고 IFC(x,y,z)→glTF(x,z,-y), metre로 GLB를 만든다. 파생 artifact는 source checksum/revision/GlobalId metadata와 결합한다. 브라우저는 해당 매핑을 검사하고 raycast한 mesh를 실제 후보 선택·강조에 연결한다. IFC 정본과 기존 Revision은 수정하지 않는다. 서버 geometry가 없는 객체를 가짜 mesh로 성공 표시하지 않는다.

TypeScript/Vite build PASS. 실제 IFC GLB 경계3개, 최종 브라우저의 V0/V1·회전·raycast·highlight 검증 PASS. [Phase11](phase11_report.md)에 최종 증거를 한 번만 모았다. Three bundle875.58kB(minified)의 크기 경고는 남았으며 실제 페이지 script error는 없었다. 렌더링은 headless software WebGL로 GPU0을 사용하지 않았다.

Architecture/security review: 웹 계층은 기존 Application Service·정책·검증을 우회하지 않는다. mutation과 artifact는 인증·CSRF·Host/Origin으로 보호한다. 동일 공통 Application/Viewer code이며 A100 현장 브라우저 실행은 NOT_RUN이다.
