"""Create an operator snapshot covering all finished, audited batches without input text."""
from collections import Counter
import json
from pathlib import Path
import shutil
from uuid import uuid4

from summarize_batches import inspect_batch


ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "runtime/autonomous"


def summarize(report):
    summary = report["summary"]
    roles = report["cost_by_role"]
    models = [m for m in roles.values() if m["calls"]]
    count = summary["completed"]
    return {
        "label":report["label"], "id":report["id"], "jobs":count,
        "first":summary["first_pass"], "final":summary["final_pass"], "recovered":summary["recovered"],
        "regressed":sum(row["first_pass"] and not row["final_pass"] for row in report["jobs"]),
        "cases":[k for k,v in report["per_case"].items() if v["final_pass"]],
        "avg_seconds":round(summary["total_job_ms"]/count/1000,2),
        "extra_seconds":round(summary["extra_mean_per_request_ms"]/1000,2),
        "load_s":round(sum(m["load_ms"] for m in models)/1000,2),
        "tokens":sum(m["generated_tokens"]+m["prompt_tokens"] for m in models),
        "max_vram_gib":round(max((m["max_vram_bytes"] or 0 for m in models),default=0)/2**30,2),
        "max_ram_gib":round(max((m["peak_host_ram_used_bytes"] or 0 for m in models),default=0)/2**30,2),
        "offload":sum(m["partial_gpu_residency_calls"] for m in models),
        "reasons":summary["outcomes"], "roles":roles,
    }


def main():
    rows = []
    issues = {}
    for file in sorted(DATA.glob("*/batch.json"),key=lambda p:p.stat().st_mtime):
        data = json.loads(file.read_bytes())
        if data["status"] != "finished":
            issues[file.parent.name] = data["status"]
            continue
        audited = inspect_batch(file.parent)
        if not audited["verified_complete"]:
            issues[file.parent.name] = audited["issues"]
            continue
        rows.append(summarize(audited))
    usage = Counter()
    for parent in (DATA,ROOT/"runtime/sandbox/runs"):
        for path in parent.rglob("*"):
            if path.is_file() and not path.is_symlink():
                usage[parent.name] += path.stat().st_size
    data = {"batches":rows,"incomplete_or_mismatched":issues,"usage_bytes":usage,
            "free":shutil.disk_usage(ROOT).free}
    path = DATA/("comparison-"+uuid4().hex)
    path.with_suffix(".json").write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf8")
    lines = ["# 배치별 집계", "", "독립 요구사항 최초 통과와 최종 승인 가능 건수를 분리했다. "
             "추가 시간은 수정 모델 호출, 게스트 실행, 독립 검사의 작업당 평균이다. "
             "적재와 토큰은 배치 합계이며 메모리는 호출 직후 관측 최대값이다.", "",
             "|실험|건수|최초|최종|회복|통과 후 미채택|평균 초|추가 초|적재 초|입출력 토큰|VRAM GiB|RAM GiB|",
             "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for row in rows:
        link = f'[{row["label"]}](metrics/{row["id"]}.md)'
        fields = ("jobs","first","final","recovered","regressed","avg_seconds","extra_seconds",
                  "load_s","tokens","max_vram_gib","max_ram_gib")
        lines.append("|"+link+"|"+"|".join(str(row[k]) for k in fields)+"|")
    if issues:
        lines += ["", "## 진행 중 또는 대조 실패", "", str(issues)]
    path.with_suffix(".md").write_text("\n".join(lines)+"\n",encoding="utf8")
    print(path, len(rows), issues, usage)


if __name__ == "__main__":
    main()
