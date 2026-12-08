"""Assemble and strictly verify the BriefReady V5 Final Round 2 Delivery Package."""

from __future__ import annotations

import os
import shutil
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOWNLOADS = Path(os.path.expanduser("~")) / "Downloads"
TARGETS = [
    ROOT / "BriefReady_V5_FINAL_ROUND2_SUBMISSION",
    DOWNLOADS / "BriefReady_V5_FINAL_ROUND2_SUBMISSION",
]

EXCLUDE_DIRS = {
    ".git", ".venv", "venv", "node_modules", "__pycache__", ".pytest_cache",
    "dist", "build", ".vite",
    "BriefReady_Final_Delivery", "BriefReady_V2_FINAL_DELIVERY",
    "BriefReady_V3_FINAL_DELIVERY", "BriefReady_V4_PRODUCTION_FINAL",
    "BriefReady_FINAL_ROUND2_DELIVERY", "BriefReady_V5_FINAL_ROUND2_SUBMISSION",
    "_qa_pages",
}
EXCLUDE_EXTS = {
    ".db", ".sqlite3", ".sqlite3-journal", ".db-wal", ".db-shm",
    ".sqlite3-wal", ".sqlite3-shm", ".pyc", ".log", ".bak",
}
EXCLUDE_FILES = {
    ".env", ".env.local", ".env.production",
    "BriefReady_Team_Pookie_Implementation_Report.pdf",
    "BriefReady_Editable_Report.docx",
    "BriefReady_V2_Team_Pookie_Implementation_Report.pdf",
    "BriefReady_V2_Editable_Report.docx",
    "BriefReady_V3_Implementation_Report.pdf",
    "BriefReady_V3_Editable_Report.docx",
    "BriefReady_Final_Round2_Implementation_Report.pdf",
    "BriefReady_V4_Editable_Report.docx",
    "BriefReady_V5_Final_Implementation_Report.pdf",
    "BriefReady_V5_Editable_Report.docx",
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
                if low.endswith(("-wal", "-shm", ".bak")) or ".db.bak" in low or Path(fname).suffix.lower() in EXCLUDE_EXTS:
                    continue
                fpath = Path(dirpath) / fname
                rel = fpath.relative_to(ROOT)
                zf.write(fpath, arcname=str(Path("BriefReady_V5") / rel))
                count += 1

    # Strict archive verification
    with zipfile.ZipFile(dest_zip, "r") as zf:
        bad = zf.testzip()
        if bad is not None:
            raise RuntimeError(f"ZIP integrity failed on {bad}")
        names = [n.replace("\\", "/") for n in zf.namelist()]
        for required in [
            "backend/requirements.txt",
            "backend/app/main.py",
            "backend/app/ai/agents/source_segments.py",
            "backend/app/ai/agents/alignai_agent.py",
            "backend/app/ai/agents/critic_agent.py",
            "backend/app/routers/alignai_router.py",
            "backend/migrations/versions/e5f9b032c8d3_v5_alignai_version_locking_idempotency.py",
            "frontend/src/components/AlignAIPanel.tsx",
            "backend/tests/test_v5_audit_fixes.py",
            "backend/tests/test_alignai.py",
            "backend/tests/test_v4_accuracy.py",
            "START_BRIEFREADY_V5.bat",
            "V5_FINAL_REAL_ENVIRONMENT_BUG_FIX_REPORT.md",
        ]:
            assert any(required in n for n in names), f"Missing {required} in ZIP!"
        assert not any(n.endswith((".db", "-wal", "-shm", "/.env", ".bak")) or ".db.bak" in n.lower() for n in names), "Forbidden DB, backup or .env found in ZIP!"
    return count


def populate_delivery(target_dir: Path) -> None:
    # CRITICAL: Update in-place so an extracted Source/BriefReady_V5 folder inside target_dir is NEVER deleted!
    target_dir.mkdir(parents=True, exist_ok=True)

    zip_path = target_dir / "BriefReady_V5_FINAL_Source.zip"
    zipped_files = create_clean_source_zip(zip_path)

    docs_to_copy = [
        "BriefReady_V5_Final_Implementation_Report.pdf",
        "BriefReady_V5_Editable_Report.docx",
        "V5_FINAL_REAL_ENVIRONMENT_BUG_FIX_REPORT.md",
        "V5_FINAL_ACCURACY_REPORT.md",
        "V5_SECURITY_CORRECTIONS.md",
        "V5_CRITICAL_ISSUE_TRACKER.md",
        "V5_FINAL_TEST_RESULTS.md",
        "V5_LIVE_BENCHMARK.json",
        "V5_FINAL_ACCEPTANCE_REPORT.md",
        "KNOWN_LIMITATIONS.md",
        "ROUND_2_SUBMISSION_ANSWERS.md",
        "README.md",
        "RUN_LOCALLY.md",
        "DEPLOYMENT_GUIDE.md",
        "DEPLOYMENT_VERIFICATION_REPORT.md",
        "ALIGNAI_IMPLEMENTATION_REPORT.md",
        "ALIGNAI_TEST_RESULTS.md",
        "SECURITY_AUDIT_REPORT.md",
        "DATABASE_VERIFICATION_REPORT.md",
        "FINAL_FEATURE_STATUS.md",
        "FAILED_CASES_AND_FIXES.md",
        "AI_ASSISTANCE_DISCLOSURE.md",
        "THIRD_PARTY_NOTICES.md",
        "START_BRIEFREADY_V5.bat",
        "START_BRIEFREADY.ps1",
    ]
    for name in docs_to_copy:
        src = ROOT / name
        if not src.exists():
            raise FileNotFoundError(f"Required V5 delivery file missing: {src}")
        shutil.copy2(src, target_dir / name)

    shutil.copytree(ROOT / "docs" / "screenshots", target_dir / "screenshots", dirs_exist_ok=True)
    shutil.copytree(ROOT / "docs" / "evaluation", target_dir / "evaluation_results", dirs_exist_ok=True)

    print(
        f"Created verified V5 delivery package: {target_dir} "
        f"({zipped_files} clean source files in ZIP, {len(docs_to_copy)} reports/docs + screenshots + evaluation_results)"
    )


def main() -> None:
    for t in TARGETS:
        populate_delivery(t)


if __name__ == "__main__":
    main()
