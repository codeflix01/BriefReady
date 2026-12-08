"""Assemble and verify the BriefReady V4 Final Round 2 Delivery Packages."""

from __future__ import annotations

import os
import shutil
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOWNLOADS = Path(os.path.expanduser("~")) / "Downloads"
TARGETS = [
    ROOT / "BriefReady_V4_PRODUCTION_FINAL",
    DOWNLOADS / "BriefReady_V4_PRODUCTION_FINAL",
    DOWNLOADS / "BriefReady_FINAL_ROUND2_DELIVERY",
]

EXCLUDE_DIRS = {
    ".git", ".venv", "venv", "node_modules", "__pycache__", ".pytest_cache",
    "dist", "build", ".vite",
    "BriefReady_Final_Delivery", "BriefReady_V2_FINAL_DELIVERY",
    "BriefReady_V3_FINAL_DELIVERY", "BriefReady_V4_PRODUCTION_FINAL",
    "BriefReady_FINAL_ROUND2_DELIVERY", "_qa_pages",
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
    "BriefReady_Final_Round2_Implementation_Report.pdf",
    "BriefReady_V4_Editable_Report.docx",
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
                zf.write(fpath, arcname=str(Path("BriefReady_V4") / rel))
                count += 1

    # Strict archive verification
    with zipfile.ZipFile(dest_zip, "r") as zf:
        bad = zf.testzip()
        if bad is not None:
            raise RuntimeError(f"ZIP integrity failed on {bad}")
        names = [n.replace("\\", "/") for n in zf.namelist()]
        for required in [
            "backend/app/main.py",
            "backend/app/ai/agents/source_segments.py",
            "backend/app/ai/agents/alignai_agent.py",
            "backend/app/routers/alignai_router.py",
            "frontend/src/components/AlignAIPanel.tsx",
            "backend/tests/test_alignai.py",
            "backend/tests/test_v4_accuracy.py",
        ]:
            assert any(required in n for n in names), f"Missing {required} in ZIP!"
        assert not any(n.endswith((".db", "-wal", "-shm", "/.env")) for n in names), "Forbidden DB or .env found in ZIP!"
    return count


def populate_delivery(target_dir: Path) -> None:
    if target_dir.exists():
        shutil.rmtree(target_dir)
    target_dir.mkdir(parents=True, exist_ok=True)

    zip_path = target_dir / "BriefReady_V4_Final_Source.zip"
    zipped_files = create_clean_source_zip(zip_path)

    docs_to_copy = [
        "BriefReady_Final_Round2_Implementation_Report.pdf",
        "BriefReady_V4_Editable_Report.docx",
        "README.md",
        "RUN_LOCALLY.md",
        "DEPLOYMENT_GUIDE.md",
        "CRITICAL_ISSUE_TRACKER.md",
        "ACCURACY_COMPARISON_REPORT.md",
        "ALIGNAI_IMPLEMENTATION_REPORT.md",
        "ALIGNAI_TEST_RESULTS.md",
        "SECURITY_AUDIT_REPORT.md",
        "DATABASE_VERIFICATION_REPORT.md",
        "DEPLOYMENT_VERIFICATION_REPORT.md",
        "V4_PRODUCTION_EXCELLENCE_REPORT.md",
        "FINAL_REGRESSION_TEST_RESULTS.md",
        "FINAL_LIVE_BENCHMARK.json",
        "FINAL_FEATURE_STATUS.md",
        "HARDCODING_AUDIT.md",
        "ANTI_HARDCODING_REPORT.md",
        "FAILED_CASES_AND_FIXES.md",
        "KNOWN_LIMITATIONS.md",
        "AI_ASSISTANCE_DISCLOSURE.md",
        "THIRD_PARTY_NOTICES.md",
        "ROUND_2_SUBMISSION_ANSWERS.md",
        "START_BRIEFREADY.ps1",
    ]
    for name in docs_to_copy:
        src = ROOT / name
        if not src.exists():
            raise FileNotFoundError(f"Required V4 delivery file missing: {src}")
        shutil.copy2(src, target_dir / name)

    shutil.copytree(ROOT / "docs" / "screenshots", target_dir / "screenshots")
    shutil.copytree(ROOT / "docs" / "evaluation", target_dir / "evaluation_results")

    print(
        f"Created verified V4 delivery package: {target_dir} "
        f"({zipped_files} clean source files in ZIP, {len(docs_to_copy)} reports/docs + screenshots + evaluation_results)"
    )


def main() -> None:
    for t in TARGETS:
        populate_delivery(t)


if __name__ == "__main__":
    main()
