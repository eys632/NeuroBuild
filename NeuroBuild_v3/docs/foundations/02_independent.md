# 기초 연구 2 · 독립 관찰 동결본

2026-12-14 KST. 외부 사전 실험 열람 전. 최초 규약 8414dda, 구현 0b550a6, 전이 3d31529, 별도 보완 기준 bc6a791. 기본·전이는 한 형상에 최초와 한 변수 변경을 각각 실행했다. 표의 순서는 A 상자, B 단면, C 확장 단면, D 직접 메시다. 합격은 표본 검사 통과를 뜻한다.

## 자료 식별자

로컬 기준 경로는 `runtime/foundations/02/`다. 기본·전이·제거·반례·보완 행은 manifest.json, 재검산은 rechecked.json, 원본 편집은 hashes.json의 SHA-256이다.

- `negative-20261214-213813-125297`  `db4be83064d8cdd694bab9b7247b2c28a6517b874901e160acb63769b0540fd5`
- `main-20261214-213847-149686`  `0050a749eeb6a2b9991d660f7e5c8238730a0713495730730e0fadbc4ecebcd1`
- `ablate-20261214-213934-137945`  `1f7a9bf642c553f45c408072df749f898b8271eeb4db7b429a768ce70c2ef76b`
- `transfer-20261214-214028-337299`  `16d20530fe67478fa3c6b444a6dc623343baad432f8a26490356812f45df6d70`
- `extra-20261214-214432-871609`  `c9a3d3249bcd74e10d2079fd4ef334736e98d95415c73d2222b6ba50d66b7c0c`
- `recheck-20261214-214521-289534`  `26460c141f7301f80fa4f5fcc6cb701b71507fc468dfc599bcc12bed8f6bc664`
- `20261214-213357-088087`  `1bb2a0bb512f79540e33156f30737a917a449d1e273b38374768aeceae5946b9`
- `integral-20261214-213528-897330`  `88889bdd136baff21c64866d1973ccf06c876e404e93edb321fb36166e4f8718`

## 고정 판정과 검산

각 칸은 최초 / 변경 순이다. 편집 이력을 사용한 별도 FCStd 시험은 제외한다.

|세트|형상|A|B|C|D|
|---|---|---|---|---|---|
|기본|직육면체|통과 / 통과|통과 / 통과|통과 / 통과|통과 / 통과|
|기본|원기둥|미달 / 미달|통과 / 통과|통과 / 통과|통과 / 통과|
|기본|원뿔|미달 / 미달|미달 / 미달|통과 / 통과|통과 / 통과|
|기본|ㄱ자 파티션|통과 / 통과|통과 / 통과|통과 / 통과|통과 / 통과|
|기본|경사 지붕|미달 / 미달|통과 / 통과|통과 / 통과|통과 / 통과|
|기본|계단|통과 / 통과|통과 / 통과|통과 / 통과|통과 / 통과|
|기본|원형 개구부|미달 / 미달|통과 / 통과|통과 / 통과|통과 / 통과|
|기본|아치 출입구|미달 / 미달|통과 / 통과|통과 / 통과|통과 / 통과|
|기본|곡선 벽|미달 / 미달|통과 / 통과|통과 / 통과|통과 / 통과|
|기본|채운 돔|미달 / 미달|미달 / 미달|통과 / 통과|통과 / 통과|
|기본|빈 돔 지붕|미달 / 미달|미달 / 미달|통과 / 통과|통과 / 통과|
|기본|나선 발판|미달 / 미달|통과 / 통과|통과 / 통과|통과 / 통과|
|기본|연속 나선 띠|미달 / 미달|미달 / 미달|통과 / 통과|통과 / 통과|
|기본|굽은 원형 봉|미달 / 미달|미달 / 미달|통과 / 통과|통과 / 통과|
|기본|크기가 바뀌는 단면|미달 / 미달|미달 / 미달|통과 / 통과|통과 / 통과|
|기본|형태가 바뀌는 단면|미달 / 미달|미달 / 미달|통과 / 통과|통과 / 통과|
|기본|비정형 곡면|미달 / 미달|미달 / 미달|통과 / 통과|통과 / 통과|
|신규|두 아치가 있는 벽|미달 / 미달|통과 / 통과|통과 / 통과|통과 / 통과|
|신규|폭이 좁아지는 U자 반환부|미달 / 미달|통과 / 미달|통과 / 통과|통과 / 통과|
|신규|편심 육각 기둥|미달 / 미달|통과 / 통과|통과 / 통과|통과 / 통과|
|신규|두 경사체의 겹침|미달 / 미달|통과 / 통과|통과 / 통과|통과 / 통과|
|배치 대조|배치 대조 · 직각 회전|통과 / 통과|통과 / 통과|통과 / 통과|통과 / 통과|
|보완|정사각형→사다리꼴|미달 / 미달|미달 / 미달|미달 / 통과|통과 / 통과|

## 연산 하나를 제외하거나 해상도를 낮춘 대조

|군·제거 조건|통과 / 배정|미통과|
|---|---|---|
|D no_index|0 / 17|box, cylinder, cone, elbow, roof, stairs, bore, arch, curve, dome, shell, spiral, helix, pipe, taper, morph, saddle|
|D no_vertex|0 / 17|box, cylinder, cone, elbow, roof, stairs, bore, arch, curve, dome, shell, spiral, helix, pipe, taper, morph, saddle|
|D coarse|4 / 10|curve, dome, shell, pipe, morph, saddle|
|C revolve|1 / 3|dome, shell|
|C sweep|1 / 1|없음|
|C loft|0 / 4|taper, morph, saddle, helix|
|C circular|7 / 8|pipe|
|C extrude|9 / 9|없음|
|C union|1 / 1|없음|
|C cut|2 / 2|없음|
|C boolean|3 / 3|없음|

정점 또는 연결을 비운 34회는 파일 작성 계약 거부다. boolean과 union·cut의 대체안은 중복된다.

## 부정 및 사후 보완 대조

- `negative/box-B-shift`  외곽, 단면적, 경계, 표면
- `negative/box-B-volume`  체적, 단면적, 경계
- `negative/bore-B-blind`  체적, 단면적, 경계, 표면, 관통
- `negative/bore-B-film`  관통
- `negative/spiral-B-missing`  성분, 외곽, 체적, 단면적, 경계, 표면
- `negative/box-D-open`  유효성, 체적
- `negative/box-D-flip`  유효성
- `extra/trapezoid-A-base`  외곽, 단면적, 경계, 표면
- `extra/trapezoid-A-edit`  외곽, 단면적, 경계, 표면
- `extra/trapezoid-B-base`  외곽, 단면적, 경계, 표면
- `extra/trapezoid-B-edit`  외곽, 단면적, 경계, 표면
- `extra/trapezoid-C-base`  단면적, 경계
- `extra/trapezoid-C-edit`  모든 표본 기준 통과
- `extra/trapezoid-D-base`  모든 표본 기준 통과
- `extra/trapezoid-D-edit`  모든 표본 기준 통과
- `extra/roof-A-planes`  모든 표본 기준 통과
- `extra/cross-A-planes`  모든 표본 기준 통과
- `extra/taper-A-planes`  모든 표본 기준 통과
- `extra/slant-A-planes`  모든 표본 기준 통과
- `extra/cross-C-replace`  모든 표본 기준 통과
- `extra/return-C-replace`  모든 표본 기준 통과
- `extra/taper-B-replace`  모든 표본 기준 통과
- `extra/elbow-B-scale_direct`  모든 표본 기준 통과
- `extra/elbow-B-scale_profile`  모든 표본 기준 통과
- `extra/elbow-B-mirror_direct`  모든 표본 기준 통과
- `extra/elbow-B-mirror_profile`  모든 표본 기준 통과
- `extra/spiral-B-array_copies`  모든 표본 기준 통과
- `extra/spiral-B-array_explicit`  모든 표본 기준 통과

총 279행 중 파일을 저장한 245개를 다시 측정했다. 판정 변화 1건은 extra/trapezoid-C-base이다. 최초 표를 유지한다.

## 기본 최초 17개 중앙값

|측정값|A|B|C|D|
|---|---:|---:|---:|---:|
|parameters|3|3|3|3|
|input_bytes|58|58|58|58|
|command_bytes|112|112|112|83|
|code_lines|94|110|131|57|
|code_bytes|4016|4708|5747|2191|
|expanded_bytes|1742|1159|183|17608|
|file_bytes|72153|26265|2781|15385|
|nvert|192|264|960|258|
|ntri|380|524|1872|512|
|init_ms|602.3014|607.717|607.8588|606.0391|
|gen_ms|38.8709|6.7561|1.3653|1.1099|
|save_ms|5.3125|1.7822|0.4535|1.2506|
|verify_ms|56.6468|60.3161|59.9962|35.5892|
|initial_mib|97.184|97.562|97.379|97.41|
|peak_gen_mib|106.074|102.984|99.453|97.832|
|peak_all_mib|109.562|107.523|106.879|100.941|
|bounds_mm|9.75623|0.07867|0.0|0.0|
|volume_pct|0.17059|0.0|0.0|0.03157|
|area_pct|2.31951|0.08554|0.01286|0.03888|
|hd_mm|24.00174|0.12435|0.11657|0.18081|
|surface_mm|14.05274|0.12179|0.11373|0.17915|

## 검토 자료

- `summary/measurements.csv`  `912ea4b85334af6f4d29bbb4ba00477f5f060df1e12ffa894d0f5bc8f3ac9dd2`
- `review/index.html`  `4b9330e10aef5aeeef4749ec29186d668514fd3b5e8a95537ec8048b7c76ba00`
- `view.json`  `5ccf70b98e9c5522a9b812764a567afc2c29e8378ff78cf1c333985a855a784a`
