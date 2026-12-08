"""Chấm điểm toàn bộ bài tập bằng test tự động.

    python grade.py              # chấm tất cả
    python grade.py A1 R2        # chấm một vài bài

Điểm mỗi bài = điểm tối đa × (số test pass / tổng số test). Bài tổng hợp là điểm cộng.
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).parent

EXERCISES = [
    # mã, thư mục, tên, điểm tối đa
    ("A1", "a2a/a1-agent-card", "Agent Card & task một lượt", 15),
    ("A2", "a2a/a2-multi-turn", "Task nhiều lượt & huỷ task", 20),
    ("A3", "a2a/a3-router", "Router khám phá & giao việc", 15),
    ("R1", "agent-runtime/r1-durable-journal", "Durable execution bằng journal", 15),
    ("R2", "agent-runtime/r2-idempotency-ledger", "Idempotency ledger & đối soát", 15),
    ("R3", "agent-runtime/r3-langgraph-approval", "LangGraph duyệt qua restart", 20),
    ("C", "capstone", "Tổng hợp: agent A2A sống qua restart (+)", 20),
]


def run_tests(folder: str) -> tuple[int, int]:
    with tempfile.TemporaryDirectory() as tmp:
        report = Path(tmp) / "report.xml"
        subprocess.run([sys.executable, "-m", "pytest", folder, "-q", f"--junitxml={report}"],
                       cwd=HERE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=600)
        if not report.exists():
            return 0, 0
        root = ET.parse(report).getroot()
        suite = root if root.tag == "testsuite" else root.find("testsuite")
        total = int(suite.get("tests", 0))
        bad = sum(int(suite.get(k, 0)) for k in ("failures", "errors", "skipped"))
        return total - bad, total


def main(selected: list[str]) -> None:
    core, bonus = 0.0, 0.0
    for code, folder, name, points in EXERCISES:
        if selected and code not in selected:
            continue
        passed, total = run_tests(folder)
        score = points * passed / total if total else 0.0
        if code == "C":
            bonus += score
        else:
            core += score
        print(f"  {code:<3} {name:<44} {passed:>2}/{total:<2} test   {score:5.1f} / {points}", flush=True)
    print("  " + "-" * 72)
    print(f"  Điểm chính: {core:.1f} / 100        Điểm cộng (bài tổng hợp): {bonus:.1f} / 20")


if __name__ == "__main__":
    main([a.upper() for a in sys.argv[1:]])
