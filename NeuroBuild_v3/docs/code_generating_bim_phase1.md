# NeuroBuild_v3 Phase 1 · Hyper-V 격리 실행 환경

2026년 12월 12일 · **Phase 1 완료.** 개발용 SSH와 네트워크를 회수한 실제 Ubuntu VM에서 IFC 생성·수정, 독립 검증, 파일·통신·자원 격리, 작업 종료 후 정리를 확인했다. 수정한 삼각 지붕은 기존 Three.js Viewer에서 선택과 새로고침까지 통과했다. [실행 결과](../runtime/sandbox/phase1-smoke-20261211-165707-79e619e4.json) · [실제 3D 화면](../runtime/sandbox/viewer-checks/run-HldFE5/sandbox-diagnostics-real.png)

## 1. 백업과 복구 확인

구현에 앞서 `D:\NeuroBuild_backups\phase0_baseline`에 새 백업을 만들었다. 기존 경로를 덮어쓰지 않는 방식으로 생성했다. 소스와 잠금 파일·테스트·문서·기존 웹 빌드, SQLite 5개(운영 1개 및 기존 검증 4개), 별도 IFC 1개를 포함해 원본 항목 45개, 1,703,687바이트다. 모델, 가상환경, 도구와 브라우저 캐시는 재설치 가능 항목으로 백업 범위에서 제외했다. [백업 검증 목록](D:/NeuroBuild_backups/phase0_baseline/backup_manifest.json)

- 운영 DB와 기존 검증 DB는 SQLite Online Backup API로 읽기 스냅숏을 복사했다. 대상 DB를 다시 열어 `integrity_check`와 `foreign_key_check`를 통과했고, IFC BLOB 16개(운영 1개 포함)를 재열어 `IfcProject` 존재와 원본 스냅숏의 Revision별 IFC 해시 일치를 확인했다. 별도 IFC 1개도 재열었다. [SQLite 백업 API](https://sqlite.org/backup.html)
- 백업 목록 전체의 SHA-256을 재검사했고 불일치가 없었다. 현재 작업 폴더의 소스·기존 웹 빌드·별도 IFC도 백업의 해시와 일치했다. 복구 검증은 백업 복제본에서 수행했다.
- Git으로 인식되는 저장소는 없다. 독립 프로젝트에서 로컬 Git을 도입할 경우 사용자 동의를 받아 루트에서 `git init -b main`을 실행하고, `.gitignore`와 스테이징 파일을 검토한 뒤 소스·잠금 파일·테스트·문서만 첫 로컬 커밋으로 남기는 방식을 제안한다. DB·IFC·가상 디스크·모델·Secret은 분리된 백업으로 관리한다. [기존 제외 설정](../.gitignore)

## 2. Hyper-V 설치 전제조건

| 항목 | 현재 확인 결과 |
| --- | --- |
| Windows | Windows 11 Pro 64비트, 빌드 26300 |
| CPU와 메모리 | Ryzen 7 9800X3D, CIM에서 코어 8개·논리 프로세서 8개와 펌웨어 가상화 활성으로 보고. 64 GiB 설치, OS 보고 약 61.61 GiB |
| 디스크 | D 드라이브 약 3,249.84 GiB 여유 |
| Windows 역할 | 22시 40분 19초 KST 재부팅 이후 `vmms` 실행, Hyper-V 관리 cmdlet 제공, CBS 재부팅 대기 해제를 이 세션에서 확인했다. 관리자는 전체 하위 구성 요소 활성, DISM ScanHealth 정상, `Get-VMHost` 성공, 빈 `Get-VM` 목록을 확인했다. |
| 가상화 검증 | `HypervisorPresent=True`. 사용자 관리자 세션에서 `Get-VMHost.LogicalProcessorCount` 8과 메모리 약 63,091.81 MiB를 보고했다. Ubuntu 부팅과 게스트 VM 권한·통신은 별도 검증 항목이다. |
| 관리자 권한 | 현재 세션에 관리자 및 Hyper-V Administrators 권한이 모두 없다. `Get-VMHost`와 `Get-VM`이 권한 부족을 반환하므로 관리자 PowerShell에서 지정 VM을 프로비저닝한다. |

Windows 구성 요소 서비스가 21시 30분 부팅 때 Hyper-V 설치 적용을 연기한 상태는 이후 업데이트 재부팅으로 해소됐다. AMD는 Ryzen 7 9800X3D를 8코어·16스레드로 명시한다. 현재 CIM의 `ThreadCount`는 16이고 `NumberOfLogicalProcessors`는 8이다. Windows API는 활성 코어 8개 각각에 논리 프로세서 한 개만 노출했고 Hyper-V 하이퍼바이저 성능 카운터도 논리 프로세서 8개를 보고했다. 따라서 8은 하이퍼바이저가 실제로 사용할 수 있는 수다. SMT의 효과가 호스트에 노출되지 않은 구체적인 원인(펌웨어 설정 또는 부팅 제한 등)은 미확인이다. 일반 세션의 읽기 전용 `bcdedit /enum`은 접근 거부됐으며 BIOS·CPU 설정 변경은 없었다. [AMD CPU 사양](https://www.amd.com/en/products/processors/desktops/ryzen/9000-series/amd-ryzen-7-9800x3d.html) · [Windows 논리 프로세서 API](https://learn.microsoft.com/en-us/windows/win32/api/sysinfoapi/nf-sysinfoapi-getlogicalprocessorinformation) · [Hyper-V 논리 프로세서 카운터](https://learn.microsoft.com/en-us/troubleshoot/windows-server/virtualization/hyper-v-limits-maximum-number-processors-host-os)

## 3. 설치 기록과 새 VM용 관리자 절차

기존 `NeuroBuild-Sandbox`는 설치와 최종 VSOCK 검증을 마쳤다. 현재 VM은 재설치할 필요가 없다. 아래 명령은 새 환경에서 Ubuntu와 BIM 실행기를 처음 설치할 때 사용한다. [실제 VM 최종 시험 결과](../runtime/sandbox/phase1-smoke-20261211-165707-79e619e4.json)

1. Ubuntu Server 24.04.5 AMD64 공식 ISO는 사용자 승인 후 `runtime/sandbox/media/ubuntu-24.04.5-live-server-amd64.iso`에 다운로드했다. 4,080,486,400바이트, SHA-256 `97f3d7ffb032c3eb3b23d2c8be9cc76e60c2c1f2c0146ba5ba9fe01cafae0fd8`, Canonical 체크섬 서명 및 키 지문이 일치했다. `-VerifyOnly`는 해당 파일과 검증 자료로 오프라인에서 재확인한다. [ISO 준비 스크립트](../scripts/sandbox/Get-NeuroBuildUbuntuIso.ps1) · [공식 체크섬](https://releases.ubuntu.com/24.04/SHA256SUMS) · [Ubuntu 이미지 검증](https://documentation.ubuntu.com/security/software-integrity/image-verification/)
2. 다음 관리자 명령은 `NeuroBuild-Sandbox`만 생성·검증하고 이 프로젝트의 Hyper-V 소켓 서비스 GUID `00009e3d-facb-11e6-bd58-64006a7986d3`를 등록한 뒤 오프라인 설치기를 시작한다. VMConnect 기본 세션에서 Ubuntu Server를 설치한다. 네트워크 없이 계속하고, 대상은 게스트의 40 GiB 가상 디스크 한 개다. 설치 화면에서 로컬 계정을 만들고 SSH 설치 항목을 건너뛴다. [VM 준비 스크립트](../scripts/sandbox/New-NeuroBuildSandbox.ps1) · [Hyper-V 소켓 등록](https://learn.microsoft.com/en-us/windows-server/virtualization/hyper-v/make-integration-service#register-a-new-application) · [VMConnect](https://learn.microsoft.com/en-us/windows-server/virtualization/hyper-v/virtual-machine-connection) · [Ubuntu Server 설치](https://ubuntu.com/tutorials/install-ubuntu-server)

   ```powershell
   powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File D:\NeuroBuild_v3\scripts\sandbox\New-NeuroBuildSandbox.ps1 -RegisterTransport -BootInstaller
   vmconnect.exe localhost NeuroBuild-Sandbox
   ```

3. 새로 설치할 때는 Ubuntu 설치 ISO를 분리하고 가상 디스크로 부팅한 뒤 BIM 전용 UDF `runtime/sandbox/media/neurobuild-bootstrap-ede645d0bc1db35f.iso`를 사용한다. 고정 휠 9개(64,430,710바이트)와 GEOS 검사 및 작업 프로세스의 `/run` 보호 설정을 담았다. 완성된 ISO는 65,667,072바이트이며 SHA-256은 `6296c9fb26b8e118535451ed67936768756af2258b23d0aeeb0f2bc2061cd40f`이다. 초기 DVD의 GEOS 오류와 원인은 6절에 기록했다. [미디어 준비](../scripts/sandbox/prepare_guest_media.py) · [UDF ISO 생성](../scripts/sandbox/New-NeuroBuildBootstrapIso.ps1) · [최종 UDF 내용 검증](../runtime/sandbox/preflight/neurobuild-bootstrap-ede645d0bc1db35f-udf.json)

   **Ubuntu**에서 이전 Bootstrap DVD가 `/mnt`에 마운트되어 있으면 먼저 해제한다.

   ```bash
   cd ~
   if mountpoint -q /mnt; then sudo umount /mnt; fi
   ```

   **Windows 관리자 PowerShell**에서 아래 스크립트를 실행한다. 스크립트가 VM ID·격리 설정·새 ISO 해시를 검사하고 DVD를 연결한 뒤 실제 경로를 다시 조회한다. 출력 `dvd_path`의 파일명은 `neurobuild-bootstrap-ede645d0bc1db35f.iso`여야 한다. [검사 및 연결 스크립트](../scripts/sandbox/Connect-NeuroBuildBootstrap.ps1) · [Microsoft DVD 연결 명령](https://learn.microsoft.com/en-us/powershell/module/hyper-v/set-vmdvddrive?view=windowsserver2025-ps)

   ```powershell
   powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File D:\NeuroBuild_v3\scripts\sandbox\Connect-NeuroBuildBootstrap.ps1 -Reload
   ```

   새 Ubuntu 게스트에서 DVD를 읽기 전용으로 마운트한 뒤 설치기 해시를 확인하고 실행한다.

   ```bash
   sudo mount -t udf -o ro,nosuid,nodev LABEL=NEUROBUILD_BOOTSTRAP /mnt
   set -o pipefail
   expected=728684f40225387baf92568bff656a54b59f2d503b8d067e38d6dc2729456cda
   printf '%s  /mnt/guest/install.sh\n' "$expected" | sha256sum -c - && sudo bash /mnt/guest/install.sh /mnt/wheelhouse 2>&1 | tee "$HOME/neurobuild-reload.log" && systemctl is-active neurobuild-sandbox.service
   ```

   각 단계가 성공한 뒤 다음 명령을 실행한다. 비밀번호는 Ubuntu의 sudo 프롬프트에만 입력한다. 서비스 상태가 `active`이면 Windows에서 4절의 VSOCK·격리 준비 검사를 실행한다. 오류가 발생하면 `sudo journalctl -u neurobuild-sandbox.service -b --no-pager -n 60`으로 확인한다.

4. **기존 VM의 설치 이력.** 사용자는 Ubuntu 24.04.5 LTS, 커널 `6.8.0-139-generic x86_64`, 호스트명 `neurobuild-sandbox`, 사용자 `neurobuild`, 일반 파티션, LVM·LUKS 미사용, OpenSSH 미설치, 설치 ISO 제거, 가상 디스크 부팅·로그인·sudo 성공 및 `systemd-networkd-wait-online.service` 비활성화를 보고했다. 설치 직후 호스트에서 실행 중인 Hyper-V 프로세스와 VHDX 파일 크기 5,305,794,560바이트를 관측했다. 이후 개발용 SSH 세션에서 실제 커널과 로그인 계정을 확인했고, 개발망 제거 후 같은 VM에서 VSOCK 호출과 IFC 생성을 검증했다. [게스트 커널 및 연산 결과](../runtime/sandbox/dev-ssh/probe-geos-20261211T163918Z.txt) · [개발 계정 확인](../runtime/sandbox/dev-ssh/ssh-first-login-20261212.json)

   00시 02분 KST의 관리자 검사에서는 VM ID `98bd03b2-a119-45ce-a798-ee0af4b4c9a6`, 실행 중, 2세대, 4 vCPU, 고정 RAM 8 GiB, 최대 40 GiB 동적 VHDX, NIC 0개, GPU 0개, 할당 장치 0개, 게스트 파일 복사 비활성, Secure Boot 활성 및 소켓 서비스 등록을 확인했다. 이 기록의 DVD 경로는 당시 연결된 초기 버전이다. [초기 VM 검사 기록](../runtime/sandbox/preflight/vm-audit-20261211T150224285Z-6ab3228c928f4aacabfa8f2484a226aa.json)

## 4. 구현과 검증 경로

1. **VM.** `NeuroBuild-Sandbox`를 Ubuntu Server 24.04 LTS, 2세대, 4 vCPU, RAM 8 GiB, 동적 VHDX 최대 40 GiB로 구성한다. 호스트 공유·GPU·네트워크 어댑터 없이 구성하고 VM 파일은 `runtime/sandbox`에 둔다. [Hyper-V Ubuntu 지원](https://learn.microsoft.com/en-us/windows-server/virtualization/hyper-v/supported-ubuntu-virtual-machines-on-hyper-v)
2. **제한된 전달.** Windows Python 3.11의 Winsock 클라이언트가 지정 VM UUID와 VSOCK 포트 40509에 연결한다. 길이 제한이 있는 프레임으로 작업 ID, 검토한 코드, 작업용 IFC와 한도를 보내고, IFC·출력·오류·실행시간·검증 결과를 받는다. Windows에는 별도 수신 포트를 열지 않는다. [호스트 실행기](../backend/sandbox_runner.py) · [Hyper-V 소켓](https://learn.microsoft.com/en-us/windows-server/virtualization/hyper-v/make-integration-service)
3. **실행과 독립 검증.** 게스트 관리자 프로세스가 별도 비권한 계정의 실행기와 검증기를 systemd 격리 환경에서 구동한다. 읽기 전용 합성 IFC와 작업마다 새로 만든 tmpfs를 사용한다. CPU quota, RAM·swap, 실행시간, 프로세스·파일 크기와 개수, 주소 패밀리를 제한한다. 별도 검증 프로세스가 IFC를 열어 검증하고 메시를 추출한다. 호스트는 제한된 JSON과 IFC 바이트를 검증·저장한다. [게스트 브로커](../scripts/sandbox/guest/broker.py) · [IFC 검증기](../scripts/sandbox/guest/verify_ifc.py)
4. **진단과 실제 시험.** `/#monitoring`의 읽기 전용 진단 패널에서 VM 상태와 실행·검증, 검증된 IFC 및 Three.js 메시를 확인한다. `.\.venv\Scripts\python.exe -B .\scripts\sandbox\verify_phase1.py`는 실제 VSOCK 준비 확인 뒤 합성 삼각 지붕 IFC 생성, 위치 이동, 원본 읽기 전용, 실행 오류, 파일·네트워크 격리, CPU·메모리·시간·디스크·inode 제한과 작업 정리를 검증한다. 작업 밖 쓰기 거부, 심볼릭 링크 결과 거부 및 자식 프로세스 종료 검사도 추가했다. 준비 검사 실패도 `allPassed: false`인 JSON으로 기록하며, 해당 경우 작업 코드를 제출하지 않는다. Windows에 실제 VM 검증 기록을 남긴 뒤 성공한 마지막 작업의 메시를 브라우저에서 확인한다. [실험 CLI](../scripts/sandbox/verify_phase1.py) · [진단 화면](../frontend/src/SandboxDiagnostics.tsx)
5. **실제 산출물의 브라우저 검사.** 게스트가 수정한 IFC를 기존 Three.js Viewer에서 열었다. Chrome WebGL에서 삼각 지붕의 꼭짓점 6개·삼각형 8개를 확인했고, 메시 업로드 1회와 그리기 6회를 기록했다. 객체 선택과 새로고침 후 표시가 통과했고 다운로드한 IFC의 SHA-256도 게스트 산출물과 일치했다. 시험 서버는 `127.0.0.1`과 별도 임시 DB를 사용했으며 운영 DB와 시험 프로젝트의 Revision이 유지됐다. [브라우저 검사 코드](../scripts/sandbox/verify_viewer.mjs) · [격리된 시험 서버](../scripts/sandbox/viewer_host.py) · [실제 Viewer 결과](../runtime/sandbox/viewer-checks/run-HldFE5/result.json)

   ```powershell
   .\.venv\Scripts\python.exe -B .\scripts\sandbox\verify_phase1.py
   # 위 명령에서 allPassed=true인 실제 증거 파일 경로를 다음 인자에 지정한다.
   .\.tools\node-v22.21.1-win-x64\node.exe .\scripts\sandbox\verify_viewer.mjs <실제-phase1-smoke-JSON-경로>
   ```

## 5. 최종 검증 결과

**2026년 12월 12일 01시 57분(KST), Phase 1 완료 조건을 모두 충족했다.** 개발 NIC를 제거한 Ubuntu VM에서 Windows 공통 실행기가 검토된 Python 코드와 합성 IFC를 Hyper-V 소켓으로 전달했다. 실행·검증 결과가 반환됐고 기존 Three.js Viewer에 표시됐다. [실제 VM 실험 결과](../runtime/sandbox/phase1-smoke-20261211-165707-79e619e4.json) · [브라우저 실험 결과](../runtime/sandbox/viewer-checks/run-HldFE5/result.json)

| 검증 항목 | 실제 관측 |
| --- | --- |
| A·C. IFC 건물과 새 형상 | IFC4 프로젝트·대지·건물·층과 삼각기둥 지붕을 생성했다. 독립 검증기가 IFC를 다시 열어 검증하고 꼭짓점 6개와 삼각형 8개를 추출했다. 생성 작업은 475ms였다. |
| B·E. 기존 객체 수정과 원본 보존 | 같은 객체의 GlobalId를 유지하며 X 위치를 0→2m로 이동했다. 수정 작업은 489ms였다. 읽기 전용 입력과 기존 산출물의 SHA-256 보존을 확인했다. |
| D. Three.js Viewer | 실제 수정 IFC를 진단 화면에 표시했다. Chrome WebGL 메시 업로드 1회, 그리기 6회, 객체 선택과 새로고침 후 표시를 확인했다. 브라우저에서 내려받은 IFC 해시가 VM 결과와 일치했다. |
| F. Python 오류와 독립 검증 | 합성 예외가 38ms 뒤 실패 상태와 stderr로 반환됐다. 잘못된 IFC는 별도 검증기에서 거부됐다. 심볼릭 링크 출력은 검증기에 보내기 전에 거부됐다. |
| G. CPU·시간·RAM·저장공간 | CPU 25% 설정에서 단일 코어 대비 25.1%를 측정했다. 시간 제한 2초인 작업은 2.250초에 종료됐다. 96MiB 메모리, 2MiB 작업 공간, 파일 수 제한을 넘긴 세 작업에서 각각 제한 위반을 반환했다. |
| H·I. 파일과 통신 격리 | 작업 계정이 격리 루트 밖의 합성 표식 파일을 열 수 없었다. `/`, `/tmp`, `/usr`, `/run`, `/dev/shm` 쓰기가 거부됐다. 호스트와 게스트 브로커는 통신하는 동안에도 작업 프로세스의 IPv4·IPv6·Unix·VSOCK 소켓 생성은 모두 거부됐다. |
| J. 종료·정리 | 자식 프로세스를 만든 작업이 290ms에 정리됐다. 다음 작업에서 새 작업 디렉터리가 비어 있음을 확인했다. |
| 기존 NeuroBuild 회귀 | 백엔드 테스트 27개와 프런트엔드 TypeScript·Vite 빌드 통과. 브라우저 시험에 별도 DB를 사용했고, 새로고침 뒤 프로젝트 Revision이 같았다. 운영 DB를 읽기 전용으로 다시 열어 기준 백업과 논리 SHA-256 일치, 무결성 정상, 외래 키 위반 0건을 확인했다. |

**산출물.** 원본 IFC와 수정 IFC는 각각 1,906바이트다. 원본의 SHA-256은 `f0dc1b93ccd95c3ed019b56987d2c7c9e34cf94fd12fbed54c7044ae5c6dd96c`, 수정본은 `a8ab5f4556744ff52e957d86a8633e9ff2e44da5e6363529450c95df2ca67bbe`다. [원본 IFC](../runtime/sandbox/runs/b23670e2-6af4-4618-8d83-857a19610374/candidate.ifc) · [수정 IFC](../runtime/sandbox/runs/c92eae49-4d74-4875-ab57-2990817b5252/candidate.ifc) · [3D 화면](../runtime/sandbox/viewer-checks/run-HldFE5/sandbox-diagnostics-real.png) · [운영 DB 대조](../runtime/sandbox/preflight/final-sqlite-20261212.json)

**범위와 한계.** 실험에는 검토된 코드와 합성 IFC만 사용했다. 기존 LLM 연동 코드는 회귀 시험 범위이며 이번 실행에서 Ollama의 실모델 추론을 재검증하지 않았다. Windows가 논리 프로세서 8개를 노출하는 구체적인 원인은 2절에 남겼다. 새 LLM 출력의 자동 실행과 Phase 2 작업은 수행하지 않았다. 00시 02분의 소켓 타임아웃, GEOS 검사와 쓰기 격리에서 발견된 문제는 각각 실패 당시 기록과 6·7절에 보존했다. [초기 실패 기록](../runtime/sandbox/phase1-smoke-20261211-150252-149ae40e.json)

## 6. Shapely와 GEOS 설치 오류

이전 DVD에서 `pip --target`은 스테이징 중인 `rootfs/opt/packages`에 Shapely 2.1.2를 포함한 패키지 8개를 풀었다. 그다음 `install.sh`가 Python 및 휠의 모든 공유 라이브러리를 각각 `ldd`로 검사하고, 필요한 Ubuntu 시스템 라이브러리를 같은 절대 경로로 격리 루트에 복사했다. 이 단계에서 `shapely.libs/libgeos_c-abcdd5fa.so.1.19.2`를 단독 검사할 때 중단됐다. 최종 디렉터리 이동과 systemd 서비스 등록은 이 반복문 뒤에 있어 해당 설치 시도의 `inactive`와 일치한다. 종료 처리기는 이번 시도의 임시 스테이징 디렉터리를 정리한다.

휠의 ELF 동적 섹션에서 Shapely 확장 모듈의 `DT_RPATH`가 `$ORIGIN/../shapely.libs`이고, `libgeos_c-abcdd5fa.so.1.19.2`의 `DT_NEEDED`에 `libgeos-3ef06f11.so.3.13.1`이 있음을 확인했다. 두 라이브러리는 이미 같은 `shapely.libs` 디렉터리에 들어 있다. `libgeos_c` 자체의 `DT_RPATH`와 `DT_RUNPATH`는 비어 있어 `ldd`가 이 파일에서 시작하면 상위 확장 모듈이 제공하던 검색 경로를 잃는다. 검사할 파일의 순서를 바꿔도 이 검색 경로는 생기지 않는다. 게스트 설치가 성공하면 두 파일의 실제 저장 경로는 `/opt/neurobuild-sandbox/rootfs/opt/packages/shapely.libs/`이며 작업 프로세스에서는 `/opt/packages/shapely.libs/`로 보인다. [휠의 ELF와 ISO 검사 결과](../runtime/sandbox/preflight/geos-wheel-and-media-d1f97ad78417e5c0.json) · [동적 로더 검색 규칙](https://man7.org/linux/man-pages/man8/ld.so.8.html)

수정한 설치기는 휠에 포함된 `*.libs` 안의 파일을 검사하는 `ldd` 프로세스에만 해당 파일의 디렉터리를 검색 경로로 넘긴다. 의존성이 누락되면 `ldd` 결과를 출력하고 설치를 중단한다. 휠 사본은 원래 위치에 두고 필요한 시스템 라이브러리를 복사한 뒤, 서비스 등록 전에 비권한 계정으로 완성된 `rootfs`에 `chroot`하여 런타임을 검사한다. 이 검사에서는 `LD_LIBRARY_PATH`를 넘기지 않는다. Shapely `Point.buffer()` 도형 면적, NumPy 벡터 길이, IFC4 객체 생성, IfcOpenShell 형상 및 검증 모듈 로딩이 모두 성공해야 다음 단계로 진행한다. [설치 스크립트](../scripts/sandbox/guest/install.sh)

게스트 브로커의 systemd 255 임시 서비스 정의도 수정했다. 작업의 `socket` 및 `socketpair` 호출을 차단하고 두 호출 모두 준비 검사에서 실측한다. 준비 검사 실패 시 브로커가 표준 오류를 제한된 길이로 반환하고 종료 코드 78로 정지하도록 했다. 이 변경은 GEOS 오류 이후에 도달하는 실행 단계에 해당한다. [게스트 브로커](../scripts/sandbox/guest/broker.py) · [서비스 정의](../scripts/sandbox/guest/neurobuild-sandbox.service)

호스트에서 휠 체크섬 9개, ISO 전체 SHA-256, UDF 표식 및 스테이징 파일 15개의 전체 내용·이름을 확인했다. 12월 12일 00시 31분 KST의 Hyper-V 기록에서 `d1f97ad78417e5c0.iso` 연결과 해시를 확인했다. Ubuntu 터미널 사진의 `neurobuild-bootstrap-geos.log`에는 패키지 설치 성공 후 `A runtime library is missing` 오류와 `shapely.libs/libgeos_c-abcdd5fa.so.1.19.2` 경로가 보인다. 이 오류는 서비스 등록 전 발생한다. `systemctl`은 `inactive`였으며 호스트 준비 요청은 시간 초과였다. [새 ISO 연결 기록](../runtime/sandbox/preflight/vm-audit-20261211T153136526Z-7c8d7412cf8b4d98b4025ed497865b0b.json)

양쪽 ISO의 UDF 디렉터리를 따라 `guest/install.sh`를 직접 열어 비교했다. 이전 설치기는 7,044바이트(SHA-256 `c356a7785d6f243252b046908778f6321387dfe96dfd1598614b8b68f6c4f0b0`), 새 설치기는 8,308바이트(`1b178b19fb2e4f7cc95cc4f66a2d4567509cd248f4951795018a35c227acd099`)다. 새 설치기가 해당 오류를 출력할 때는 바로 앞에 `ldd` 출력도 남긴다. 사진에서는 pip 경고 다음에 이 중간 출력 없이 오류가 이어져 이전 설치기의 출력 형식과 일치한다. 실제 실행 시점의 설치기와 현재 게스트 마운트가 같은지 확인하기 위해 `findmnt -T /mnt/guest/install.sh -o SOURCE,TARGET,FSTYPE`와 `sha256sum /mnt/guest/install.sh`를 요청했다. 현재 게스트 파일과 기존 로그가 서로 다른 시점의 것일 수도 있다. [UDF 디렉터리 및 파일 검사 기록](../runtime/sandbox/preflight/geos-udf-file-entries.json)

후속 Ubuntu 화면에서 `findmnt` 출력은 `/dev/sr0 /mnt udf`였고 `sha256sum /mnt/guest/install.sh`는 이전 DVD의 7,044바이트 파일과 같은 전체 해시 `c356a7785d6f243252b046908778f6321387dfe96dfd1598614b8b68f6c4f0b0`였다. 호스트에서 새 ISO를 지정해도 게스트에서 이전 파일이 읽힌 사례다. 정확히 어느 계층에서 이전 내용이 유지됐는지는 미확인이다. 기존 `-Attach`는 호스트 경로가 같으면 아무 동작도 하지 않았다. 3절의 `-Reload`는 기존 VM에서 DVD를 비웠다는 응답을 확인한 뒤 같은 경로라도 수정본을 다시 연결한다. 게스트에서는 마운트 후 전체 설치 파일 해시가 일치해야만 설치와 서비스 상태 확인을 이어간다. 재마운트 후에도 불일치하면 `sudo sha256sum /dev/sr0`로 장치 전체의 SHA-256을 두 ISO와 비교한다.

## 7. 개발 전용 SSH와 오프라인 환경 복귀

2026년 12월 12일 사전 확인에서 Windows의 OpenSSH 클라이언트는 9.5p2였고 VMMS는 실행 중이었다. 기존 관리자 감사 기록의 VM UUID는 `98bd03b2-a119-45ce-a798-ee0af4b4c9a6`이고 NIC는 0개였다. Codex의 일반 Windows 토큰은 `Get-VM` 권한이 없다. VMConnect 콘솔은 최초 Ubuntu sudo 작업에 사용할 수 있다. PowerShell Direct는 Windows 게스트용이며, 기존 Hyper-V 소켓 브로커는 격리된 BIM 작업만 처리한다. 개발 기간에는 별도 Internal Switch에만 연결되는 SSH를 사용한다. [Microsoft의 PowerShell Direct 설명](https://learn.microsoft.com/en-us/windows-server/virtualization/hyper-v/powershell-direct) · [Hyper-V 스위치 종류](https://learn.microsoft.com/en-us/windows-server/virtualization/hyper-v/features-terminology)

|항목|선택과 검증 방법|
|---|---|
|주소|기존 호스트 LAN·Default Switch 경로와 겹치지 않는 `192.168.247.0/30`을 선택했다. Windows는 `.1`, Ubuntu는 `.2`이다. 관리자 스크립트가 적용 직전에 경로 및 NAT 충돌을 다시 검사한다.|
|통신|전용 Internal Switch와 해당 VM의 개발 NIC에만 적용한다. 호스트가 시작한 TCP 22와 그 응답만 허용하는 Hyper-V ACL, 해당 인터페이스의 Windows 인바운드 차단, Ubuntu의 인터페이스별 방화벽을 사용한다. 새 NIC에는 게이트웨이·DNS·NAT·포워딩·공유 폴더를 설정하지 않는다.|
|패키지|기존 Ubuntu ISO의 Canonical 서명과 전체 해시를 오프라인으로 검증한 뒤 Release, Packages.gz, 개별 패키지의 해시와 크기를 대조했다. `openssh-server` 511,342바이트, `openssh-sftp-server` 37,122바이트, `libwrap0` 47,874바이트이며 합계는 596,338바이트다. 게스트가 실제로 갖춘 의존성은 설치 시 APT 시뮬레이션으로 검사한다. [패키지 준비](../scripts/sandbox/stage_dev_packages.py)|
|키와 계정|호스트 개인 키는 Git 제외 경로 `runtime/sandbox/dev-ssh/identity`에 두고 Windows ACL을 제한했다. 개발 DVD에는 클라이언트 공개 키만 넣는다. 첫 접속 전 Ubuntu 콘솔에 출력된 **서버** Ed25519 지문을 대조한 뒤 고정한다. 지정된 VM의 별도 개발 계정 `nb-dev`로 접속하며 작업 계정·IFC 검증기·LLM에 개발 키를 제공하지 않는다. [Windows 개발 클라이언트](../scripts/sandbox/dev_ssh.py)|

프로젝트 루트의 관리자 Windows PowerShell에서 실행한다. 실제 적용 결과 및 실패 단계는 `runtime/sandbox/dev-ssh/network-audit-*.jsonl`에 기록한다. 두 번째 DVD 이름은 `NB_DEVSSH`이며 기존 BIM DVD와 구분한다. [호스트 설정 및 회수](../scripts/sandbox/Set-NeuroBuildDevNetwork.ps1)

```powershell
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File D:\NeuroBuild_v3\scripts\sandbox\Set-NeuroBuildDevNetwork.ps1 -Mode Setup
```

VMConnect의 Ubuntu 콘솔에서 개발 DVD를 읽기 전용으로 마운트한 후 초기 설치를 실행한다. 콘솔의 sudo 입력과 서버 지문 확인은 최초 연결에 필요하다.

12일 01시 17분(KST)에 사용자가 UAC를 승인한 뒤 관리자 스크립트가 실제 VM에서 `ready`를 반환했다. VM UUID는 `98bd03b2-a119-45ce-a798-ee0af4b4c9a6`이다. 개발용 스위치와 NIC, TCP 22 ACL, 호스트 방화벽과 공유 설정, SCSI 0번 컨트롤러 62번 슬롯의 두 번째 DVD를 검사했다. 일반 Windows 세션에서도 `vEthernet (NeuroBuild-DevSSH)`의 `192.168.247.1/30`과 기본 게이트웨이 부재를 확인했다. [설정 감사 로그](../runtime/sandbox/dev-ssh/network-audit-20261211T161747163Z-cb96dd40aa044ecabffddfb5d02a2453.jsonl)

연결된 `nb-devssh-7610b99ffdafd241.iso`는 66,387,968바이트이며 SHA-256은 `80e960c48ea11929e8ef31ac97b045d9b75e464b4a3c04efb8747cafb1d9e59e`다. 생성된 UDF를 독립적으로 읽어 디렉터리 4개·파일 28개와 매니페스트를 대조했다. 실제 DVD에서 최신 GEOS·rootfs 검사 코드와 개발 공개 키를 확인했다. 백엔드 테스트 27개와 프런트엔드 프로덕션 빌드도 통과했다. [UDF 검증 결과](../runtime/sandbox/preflight/nb-devssh-7610b99ffdafd241-udf.json)

```bash
sudo mkdir -p /media/nb-devssh
sudo mount -t udf -o ro,nosuid,nodev LABEL=NB_DEVSSH /media/nb-devssh
sudo bash /media/nb-devssh/dev/setup.sh
```

서버 지문을 받은 뒤 Codex가 일반 Windows 세션에서 `dev_ssh.py pin`으로 고정하고 `exec id`로 실제 사용자와 접속을 검증한다. 그다음 개발 계정으로 읽기 전용 DVD의 `dev/probe_geos.py`를 실행해 실제 Ubuntu에서 독립 `ldd`의 누락 항목, 수정한 경로에서 찾아낸 GEOS, Shapely 도형 면적과 IFC4 점 생성을 기록한다. 개발 NIC가 연결된 동안 BIM 작업 서비스의 NIC 0개 조건을 유지한다. [GEOS 진단](../scripts/sandbox/dev-ssh/probe_geos.py)

일반 개발 셸에서 코드를 수정해 `/home/nb-dev`에서 시험할 수 있다. SSH 키 소유자가 sudo로 실행할 수 있는 진입점은 인수를 받지 않는 `/usr/local/lib/neurobuild-devssh/check-rootfs.sh`와 `arm-offline.sh` 두 개다. 전자는 root 소유 매체 사본을 재검증하고 지정된 설치기를 사설 네트워크 네임스페이스와 임시 파일시스템에서 실행한다. 개인 계정이나 서비스를 만들기 전에 GEOS 연산까지 실행하고 결과를 SSH 터미널로 반환한다. [루트 파일시스템 검사](../scripts/sandbox/dev-ssh/check-rootfs.sh)

개발 종료 시 변경한 소스와 로그를 호스트 프로젝트에 보존한 뒤, 아래 순서로 전용 계정·홈·접속 권한과 네트워크를 회수한다. `arm-offline.sh`는 종료 준비만 하고 NIC가 사라질 때까지 기다린다. Windows의 `Remove`는 개발 NIC·스위치·DVD·Windows 방화벽 규칙을 회수한다. 게스트는 SSH를 정리한 뒤 보존한 루트 소유 매체 사본으로 오프라인 BIM 설치를 수행한다. 운영 프로젝트의 DB와 IFC는 이 과정의 입력이 아니다. [실제 VM 시험](../scripts/sandbox/verify_phase1.py)

```powershell
.\.venv\Scripts\python.exe -B scripts/sandbox/dev_ssh.py exec sudo -n /usr/local/lib/neurobuild-devssh/arm-offline.sh
# 관리자 Windows PowerShell
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File D:\NeuroBuild_v3\scripts\sandbox\Set-NeuroBuildDevNetwork.ps1 -Mode Remove
# 일반 Windows PowerShell에서 제거 감사 기록 확인 후 실행
.\.venv\Scripts\python.exe -B scripts/sandbox/dev_ssh.py retire
.\.venv\Scripts\python.exe -B scripts/sandbox/verify_phase1.py
```

### OpenSSH 오프라인 설치 중단

Ubuntu 콘솔에서 `NB_DEVSSH` 설치기가 기본 `ssh.service`와 `ssh.socket`을 마스크하고 패키지 세 개를 신규 설치 대상으로 선택했다. 제안된 변경은 업그레이드 0개, 신규 3개, 제거 0개였다. 실제 설치 단계에서 APT는 `openssh-sftp-server_1%3a9.6p1-3ubuntu13.19_amd64.deb`라는 상대 경로를 보고 `Pathname to install is not absolute`로 중단했다. 설치기에 전달된 원본 DVD 경로는 절대 경로였다. 패키지 선택까지 통과한 뒤 `--no-download`로 실제 설치를 시도한 단계에서 난 오류다. 이 옵션은 이미 APT가 내려받은 패키지를 사용할 때 쓰인다. [Ubuntu apt-get 매뉴얼](https://manpages.ubuntu.com/manpages/noble/man8/apt-get.8.html)

같은 화면의 GEOS 오류는 이전 BIM 설치 로그다. 이때 실패한 명령은 OpenSSH 설치기이며 SSH 서버 키를 만들기 전에 종료됐다. 이후 Windows에서 전용 NIC에 바인딩해 확인했을 때 Ubuntu 주소 `192.168.247.2`가 계획된 MAC 주소 `00:15:5d:7a:47:02`로 응답했고 TCP 22 연결은 거절됐다. 이번 수정 작업 중 기존 백엔드 테스트 27개와 프런트엔드 빌드를 다시 확인했다.

수정 설치기는 비어 있는 로컬 APT 소스와 목록으로 설치 계획을 검사한다. 승인한 버전과 일치하는 신규 패키지만 추려 의존 패키지부터 절대 경로로 `dpkg --install`에 전달하고, 세 패키지 모두의 구성 상태와 버전을 다시 검사한다. `--resume-apt`는 이전 설치기의 SHA-256, 두 매체의 나머지 파일과 공개 키, 이전 설치 기록, 계정·서비스·패키지 상태가 이번 중단 단계와 일치할 때만 복구를 진행한다. [게스트 설치기](../scripts/sandbox/dev-ssh/setup.sh)

수정한 ISO는 `nb-devssh-ec76643f924a258e.iso`, 66,387,968바이트, SHA-256 `da9588190b62ab59672c21c0fc26cff5ea6b635fd92d57a9d5b1bce553faeec9`이다. UDF 내부 파일 28개를 다시 대조했다. 변경된 파일은 `dev/setup.sh`와 그 해시가 들어 있는 최상위 매니페스트 두 개였다. 01시 28분(KST) 첫 교체에서는 Hyper-V가 이전 DVD의 배출을 확인하지 못해 중단했다. 이 시도에서 스위치·NIC·BIM DVD를 수정하거나 새 DVD가 연결됐다고 기록하지 않았다. [수정 DVD 검증 기록](../runtime/sandbox/preflight/nb-devssh-ec76643f924a258e-udf.json) · [첫 교체 기록](../runtime/sandbox/dev-ssh/network-audit-20261211T162848157Z-7ba8711d807d42d5becf222ac7340ecb.jsonl)

Ubuntu가 `/media/nb-devssh: not mounted`를 반환한 뒤, 12월 12일 01시 35분(KST) Hyper-V에서 SCSI 0:62의 기존 개발 DVD 장치에 수정 ISO를 연결했다. 관리자 실행 기록의 전체 해시와 일반 Windows 세션에서 계산한 파일 해시가 일치했고, 호스트 개발망 상태가 `ready`로 돌아왔다. 이후 Ubuntu에서 `NB_DEVSSH`를 다시 마운트하고 `dev/setup.sh --resume-apt`를 실행했다. [DVD 교체 성공 기록](../runtime/sandbox/dev-ssh/network-audit-20261211T163553909Z-a34b3eb2b6b448c6ad5b84e527c3d3be.jsonl)

### 실제 SSH 로그인과 GEOS 재현

Ubuntu 콘솔에서 세 패키지가 구성됐고 개발 서비스가 시작됐다. Windows 기본 `ssh-keyscan`은 게스트와의 키 교환에서 `unsupported KEX method`로 실패했다. 클라이언트를 수정해 전용 소스 IP에서 사용자 인증 없이 서버 공개 키를 받아 임시 파일에 보관하고 콘솔 사진의 지문과 일치할 때만 저장하게 했다. 고정한 키로 별도 SSH 연결을 열어 `uid=1001(nb-dev)`, 커널 `6.8.0-139-generic`, 유일한 IPv4 경로 `192.168.247.0/30`을 확인했다. 개발 서비스는 `active`, 기본 `ssh.service`와 `ssh.socket`은 `masked/inactive`였다. `sudo -nl`에는 고정된 진단·종료 명령 두 개만 있었다. [실제 로그인 기록](../runtime/sandbox/dev-ssh/ssh-first-login-20261212.json)

같은 VM의 비권한 계정으로 검증된 휠을 임시 디렉터리에 풀었다. GEOS C 라이브러리를 단독으로 `ldd`에 넘기면 `libgeos-3ef06f11.so.3.13.1 => not found`가 재현됐고, 라이브러리가 들어 있는 디렉터리를 그 검사에 지정하면 같은 휠의 실제 파일로 해석됐다. 별도 Python 프로세스에서 Shapely 2.1.2·GEOS 3.13.1이 계산한 단위 원 버퍼의 면적은 `3.136548490545939`였다. NumPy 2.2.6 연산과 IfcOpenShell 0.8.4의 IFC4 점 `(1.0, 2.0)` 생성도 통과했다. [게스트 GEOS 출력](../runtime/sandbox/dev-ssh/probe-geos-20261211T163918Z.txt)

격리 루트 진단은 별도로 실행했으며 첫 시도에서 설치 전 검사에 걸렸다. systemd 255에서는 동일 경로의 마운트 옵션이 중복되면 `ReadWritePaths=/opt`가 `TemporaryFileSystem=/opt`에 우선한다. 진단 스크립트에서 중복 선언을 제거했다. 사설 네트워크, 임시 파일시스템과 자원 제한 및 검증 조건은 계속 적용한다. [첫 진단 결과](../runtime/sandbox/dev-ssh/check-rootfs-20261211T163918Z.txt) · [systemd의 마운트 우선순위](https://github.com/systemd/systemd/blob/v255/src/core/namespace.c#L49-L73)

게스트 관리자가 수정한 진단 래퍼의 해시가 검토한 소스와 일치했다. 재실행에서 사설 네트워크·임시 파일시스템 검사를 통과하고 실제 chroot 안에서 UID 65534로 Shapely 2.1.2·GEOS 3.13.1, NumPy 2.2.6, IfcOpenShell 0.8.4 연산 및 IFC4 점 생성을 마쳤다. 종료 코드는 0이었다. 실제 SSH 서버에 고의로 다른 지문을 제시한 검사에서도 인증 전에 불일치를 거부하고 기존 고정 키 파일의 해시가 보존됐다. [격리 루트 검사 출력](../runtime/sandbox/dev-ssh/check-rootfs-20261211T164627Z.txt)

12월 12일 01시 47분(KST), 사용자 승인 후 게스트 정리 서비스를 예약하고 Windows에서 전용 NIC·스위치·개발 DVD·방화벽 규칙을 회수했다. VM NIC 0개를 확인한 뒤 호스트의 개발 키와 호스트 지문 파일을 삭제했다. 이후 Windows의 실제 Hyper-V 소켓 상태 요청에 게스트 브로커가 응답했다. 브로커는 작업 시작 전 시험에서 `assert not os.access("/run", os.W_OK)`가 실패했다고 반환하고 종료했다. 검사를 보존하고 작업·독립 검증기 공통 단위의 `/run`에 읽기 전용 tmpfs를 명시하도록 호스트 소스를 수정했다. [회수 및 NIC 확인 기록](../runtime/sandbox/dev-ssh/network-audit-20261211T164725890Z-3c50e1b7aad34a5ab1e874690b04f3f7.jsonl) · [공통 작업 단위 설정](../scripts/sandbox/guest/broker.py)

수정 사항을 새 BIM 전용 ISO `neurobuild-bootstrap-ede645d0bc1db35f.iso`에 반영했다. ISO의 SHA-256은 `6296c9fb26b8e118535451ed67936768756af2258b23d0aeeb0f2bc2061cd40f`이며, 매체에서 읽은 브로커 파일의 SHA-256은 `ed49187b472054e8bf8f9794121d98a705b07e19781c019911ceb6de05c4800b`이다. 이 ISO는 향후 오프라인 설치에 쓸 수 있다. 개발 SSH가 다시 필요하면 `New-NeuroBuildDevMedia.ps1`로 새 개발 키와 해당 공개 키가 포함된 매체를 준비해야 한다. [BIM ISO 내부 검증](../runtime/sandbox/preflight/neurobuild-bootstrap-ede645d0bc1db35f-udf.json)

사용자가 기존 VM에 읽기 전용 `/run` 설정을 적용하고 브로커를 재시작한 뒤, 같은 실제 준비 검사가 통과했다. 합성 작업에서도 `/run` 파일 생성이 `EROFS`(오류 번호 30)로 거부됐다. 이어 5절의 전체 시험과 실제 브라우저 검사를 통과했다. 최종 작업 경로는 개발 SSH를 사용하지 않는 Hyper-V 소켓이다.
