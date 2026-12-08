"""Assemble and verify the BriefReady_Final_Delivery package (Section 39)."""

from __future__ import annotations

import os
import shutil
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOCAL_DELIVERY = ROOT / "BriefReady_Final_Delivery"
DOWNLOADS_DELIVERY = Path(os.path.expanduser("~")) / "Downloads" / "BriefReady_Final_Delivery"

EXCLUDE_DIRS = {
    ".git", ".venv", "venv", "node_modules", "__pycache__", ".pytest_cache",
    "dist", "build", ".vite", "BriefReady_Final_Delivery", "_qa_pages",
}
EXCLUDE_EXTS = {".db", ".sqlite3", ".sqlite3-journal", ".pyc", ".log"}
EXCLUDE_FILES = {".env", ".env.local", ".env.production", "BriefReady_Team_Pookie_Implementation_Report.pdf", "BriefReady_Editable_Report.docx"}


def create_clean_source_zip(dest_zip: Path) -> int:
    count = 0
    with zipfile.ZipFile(dest_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for dirpath, dirnames, filenames in os.walk(ROOT):
            dirnames[:] = [d for d in dirnames if d not in EXCLUDE_DIRS and not d.startswith("_br_")]
            for fname in filenames:
                if fname in EXCLUDE_FILES:
                    continue
                fpath = Path(dirpath) / fname
                if fpath.suffix.lower() in EXCLUDE_EXTS:
                    continue
                rel = fpath.relative_to(ROOT)
                zf.write(fpath, arcname=str(Path("BriefReady") / rel))
                count += 1
    # Verify archive integrity
    with zipfile.ZipFile(dest_zip, "r") as zf:
        bad = zf.testzip()
        if bad is not None:
            raise RuntimeError(f"ZIP integrity check failed on {bad}")
        names = zf.namelist()
        assert any("backend/app/main.py" in n.replace("\\", "/") for n in names)
        assert any("frontend/src/App.tsx" in n.replace("\\", "/") for n in names)
        assert not any(n.endswith("/.env") or n.endswith("\\.env") for n in names)
    return count


def populate_delivery(target_dir: Path) -> None:
    if target_dir.exists():
        shutil.rmtree(target_dir)
    target_dir.mkdir(parents=True, exist_ok=True)

    zip_path = target_dir / "BriefReady_Source.zip"
    zipped_files = create_clean_source_zip(zip_path)

    copies = [
        ("BriefReady_Team_Pookie_Implementation_Report.pdf", "BriefReady_Implementation_Report.pdf"),
        ("BriefReady_Team_Pookie_Implementation_Report.pdf", "BriefReady_Team_Pookie_Implementation_Report.pdf"),
        ("BriefReady_Editable_Report.docx", "BriefReady_Editable_Report.docx"),
        ("README.md", "README.md"),
        ("RUN_LOCALLY.md", "RUN_LOCALLY.md"),
        ("DEPLOYMENT_GUIDE.md", "DEPLOYMENT_GUIDE.md"),
        ("FEATURE_STATUS.md", "FEATURE_STATUS.md"),
        ("TEST_RESULTS.md", "TEST_RESULTS.md"),
        ("AI_EVALUATION_REPORT.md", "AI_EVALUATION_REPORT.md"),
        ("KNOWN_LIMITATIONS.md", "KNOWN_LIMITATIONS.md"),
        ("AI_ASSISTANCE_DISCLOSURE.md", "AI_ASSISTANCE_DISCLOSURE.md"),
        ("ROUND_2_SUBMISSION_ANSWERS.md", "ROUND_2_SUBMISSION_ANSWERS.md"),
    ]
    for src_name, dst_name in copies:
        src = ROOT / src_name
        if not src.exists():
            raise FileNotFoundError(f"Required delivery file missing: {src}")
        shutil.copy2(src, target_dir / dst_name)

    print(f"Created verified delivery folder: {target_dir} ({zipped_files} source files in ZIP, {len(copies)} docs/reports)")


def main() -> None:
    populate_delivery(LOCAL_DELIVERY)
    try:
        populate_delivery(DOWNLOADS_DELIVERY)
    except Exception as exc:
        print(f"Note: Could not copy to Downloads ({exc}); delivery package is ready at {LOCAL_DELIVERY}")


if __name__ == "__main__":
    main()
