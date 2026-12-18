"""Atomic callback helper invoked by Antigravity tasks/automations to report results back to Orbi.

Usage:
    python secretary_report.py --kind task|todo --id <id> --status done|needs_attention|failed|running \
        --summary "<one-line summary>" [--report "<abs_report_path>"] [--conv-id "<conversation_id>"]
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime
from pathlib import Path


def _now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def update_record(
    data_path: Path,
    kind: str,
    item_id: str,
    status: str,
    summary: str,
    report_path: str = "",
    conv_id: str = "",
) -> bool:
    if not data_path.exists():
        return False

    try:
        raw = json.loads(data_path.read_text(encoding="utf-8"))
    except Exception:
        return False

    bucket_key = "scheduled_tasks" if kind == "task" else "todos"
    items = raw.get(bucket_key)
    if not isinstance(items, list):
        return False

    now = _now_str()
    effective_conv = conv_id.strip() or os.environ.get("ANTIGRAVITY_CONVERSATION_ID", "").strip()
    found = False

    for item in items:
        if not isinstance(item, dict) or str(item.get("id", "")) != item_id:
            continue
        item["status"] = status
        item["last_summary"] = summary.strip()
        if kind == "task":
            item["last_run_at"] = now
        else:
            if status == "done":
                item["completed_at"] = now
        if report_path.strip():
            item["last_report_path"] = report_path.strip()
        if effective_conv:
            item["last_conversation_id"] = effective_conv

        hist = item.get("history")
        if not isinstance(hist, list):
            hist = []
        hist.insert(
            0,
            {
                "time": now,
                "status": status,
                "summary": summary.strip(),
                "report": report_path.strip(),
                "conversation_id": effective_conv,
            },
        )
        item["history"] = hist[:10]
        found = True
        break

    if not found:
        return False

    raw["updated_at"] = now
    tmp = data_path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(raw, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, data_path)
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description="Report Antigravity task result back to Orbi Secretary.")
    parser.add_argument("--kind", choices=("task", "todo"), required=True)
    parser.add_argument("--id", required=True, dest="item_id")
    parser.add_argument("--status", choices=("done", "needs_attention", "failed", "running"), required=True)
    parser.add_argument("--summary", required=True)
    parser.add_argument("--report", default="")
    parser.add_argument("--conv-id", default="")
    parser.add_argument("--data-file", default="")
    args = parser.parse_args()

    if args.data_file:
        data_path = Path(args.data_file)
    else:
        data_path = Path(__file__).resolve().parent / "data" / "secretary.json"

    ok = update_record(
        data_path=data_path,
        kind=args.kind,
        item_id=args.item_id,
        status=args.status,
        summary=args.summary,
        report_path=args.report,
        conv_id=args.conv_id,
    )
    if not ok:
        print(f"Orbi secretary item not found: {args.kind}:{args.item_id}", file=sys.stderr)
        return 1
    print(f"OK: updated {args.kind}:{args.item_id} -> {args.status}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
