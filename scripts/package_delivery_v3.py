"""Assemble and verify the BriefReady_V3_FINAL_DELIVERY package."""

from __future__ import annotations

import os
import shutil
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOCAL_DELIVERY = ROOT / "BriefReady_V3_FINAL_DELIVERY"
DOWNLOADS_DELIVERY = Path(os.path.expanduser("~")) / "Downloads" / "BriefReady_V3_FINAL_DELIVERY"

EXCLUDE_DIRS = {
    ".git", ".venv", "venv", "node_modules", "__pycache__", ".pytest_cache",
    "dist", "build", ".vite",
    "BriefReady_Final_Delivery", "BriefReady_V2_FINAL_DELIVERY", "BriefReady_V3_FINAL_DELIVERY",
    "_qa_pages",
}
EXCLUDE_EXTS = {".db", ".sqlite3", ".sqlite3-journal", ".db-wal", ".db-shm", ".sqlite3-wal", ".sqlite3-shm", ".pyc", ".log"}
EXCLUDE_FILES = {
    ".env", ".env.local", ".env.production",
    "BriefReady_Team_Pookie_Implementation_Report.pdf",
    "BriefReady_Editable_Report.docx",
    "BriefReady_V2_Team_Pookie_Implementation_Report.pdf",
    "BriefReady_V2_Editable_Report.docx",
    "BriefReady_V3_Implementation_Report.pdf",
    "BriefReady_V3_Editable_Report.docx",
}


def create_clean_source_zip(dest_zip: Path) -> int:
    count = 0
    with zipfile.ZipFile(dest_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for dirpath, dirnames, filenames in os.walk(ROOT):
            dirnames[:] = [d for d in dirnames if d not in EXCLUDE_DIRS and not d.startswith("_br")]
            for fname in filenames:
                if fname in EXCLUDE_FILES:
                    continue
                low = fname.lower()
                if low.endswith(("-wal", "-shm")) or Path(fname).suffix.lower() in EXCLUDE_EXTS:
                    continue
                fpath = Path(dirpath) / fname
                rel = fpath.relative_to(ROOT)
                zf.write(fpath, arcname=str(Path("BriefReady_V3") / rel))
                count += 1

    # Strict archive verification
    with zipfile.ZipFile(dest_zip, "r") as zf:
        bad = zf.testzip()
        if bad is not None:
            raise RuntimeError(f"ZIP integrity failed on {bad}")
        names = [n.replace("\\", "/") for n in zf.namelist()]
        assert any("backend/app/main.py" in n for n in names), "Missing backend/app/main.py"
        assert any("backend/app/ai/agents/priority_engine.py" in n for n in names), "Missing V3 priority_engine.py"
        assert any("backend/app/ai/agents/decision_state_agent.py" in n for n in names), "Missing V3 decision_state_agent.py"
        assert any("backend/app/ai/agents/critic_agent.py" in n for n in names), "Missing V3 critic_agent.py"
        assert any("backend/tests/test_dynamic_intelligence.py" in n for n in names), "Missing V3 dynamic tests"
        assert not any(n.endswith((".db", "-wal", "-shm", "/.env")) for n in names), "Forbidden local DB or .env found in ZIP!"
    return count


def populate_delivery(target_dir: Path) -> None:
    if target_dir.exists():
        shutil.rmtree(target_dir)
    target_dir.mkdir(parents=True, exist_ok=True)

    zip_path = target_dir / "BriefReady_V3_Source.zip"
    zipped_files = create_clean_source_zip(zip_path)

    docs_to_copy = [
        "BriefReady_V3_Implementation_Report.pdf",
        "BriefReady_V3_Editable_Report.docx",
        "README.md",
        "RUN_LOCALLY.md",
        "DEPLOYMENT_GUIDE.md",
        "FEATURE_STATUS.md",
        "HARDCODING_AUDIT.md",
        "V3_CHANGELOG.md",
        "ACCURACY_AUDIT.md",
        "ANTI_HARDCODING_REPORT.md",
        "DYNAMIC_INTELLIGENCE_TEST_RESULTS.md",
        "DYNAMIC_QUESTION_EVALUATION.md",
        "PRIORITY_ACCURACY_REPORT.md",
        "LIVE_LLM_EVALUATION_REPORT.md",
        "LIVE_AI_BENCHMARK.json",
        "REQUIREMENT_VERIFICATION_RESULTS.csv",
        "REGRESSION_TEST_RESULTS.md",
        "FAILED_CASES_AND_FIXES.md",
        "FINAL_ACCEPTANCE_REPORT.md",
        "KNOWN_LIMITATIONS.md",
        "AI_ASSISTANCE_DISCLOSURE.md",
        "THIRD_PARTY_NOTICES.md",
        "ROUND_2_SUBMISSION_ANSWERS.md",
        "START_BRIEFREADY.ps1",
    ]
    for name in docs_to_copy:
        src = ROOT / name
        if not src.exists():
            raise FileNotFoundError(f"Required V3 delivery file missing: {src}")
        shutil.copy2(src, target_dir / name)

    shutil.copytree(ROOT / "docs" / "screenshots", target_dir / "screenshots")
    shutil.copytree(ROOT / "docs" / "evaluation", target_dir / "evaluation_results")

    print(
        f"Created verified V3 delivery package: {target_dir} "
        f"({zipped_files} clean source files in ZIP, {len(docs_to_copy)} reports/docs + screenshots + evaluation_results)"
    )


def main() -> None:
    populate_delivery(LOCAL_DELIVERY)
    populate_delivery(DOWNLOADS_DELIVERY)


if __name__ == "__main__":
    main()
