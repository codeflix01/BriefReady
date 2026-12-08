"""Assemble and verify the BriefReady_V2_FINAL_DELIVERY package (Section 38)."""

from __future__ import annotations

import os
import shutil
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOCAL_DELIVERY = ROOT / "BriefReady_V2_FINAL_DELIVERY"
DOWNLOADS_DELIVERY = Path(os.path.expanduser("~")) / "Downloads" / "BriefReady_V2_FINAL_DELIVERY"

EXCLUDE_DIRS = {
    ".git", ".venv", "venv", "node_modules", "__pycache__", ".pytest_cache",
    "dist", "build", ".vite", "BriefReady_Final_Delivery", "BriefReady_V2_FINAL_DELIVERY", "_qa_pages",
}
EXCLUDE_EXTS = {".db", ".sqlite3", ".sqlite3-journal", ".db-wal", ".db-shm", ".sqlite3-wal", ".sqlite3-shm", ".pyc", ".log"}
EXCLUDE_FILES = {
    ".env", ".env.local", ".env.production",
    "BriefReady_Team_Pookie_Implementation_Report.pdf",
    "BriefReady_Editable_Report.docx",
    "BriefReady_V2_Team_Pookie_Implementation_Report.pdf",
    "BriefReady_V2_Editable_Report.docx",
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
                zf.write(fpath, arcname=str(Path("BriefReady_V2") / rel))
                count += 1

    # Strict archive verification
    with zipfile.ZipFile(dest_zip, "r") as zf:
        bad = zf.testzip()
        if bad is not None:
            raise RuntimeError(f"ZIP integrity failed on {bad}")
        names = [n.replace("\\", "/") for n in zf.namelist()]
        assert any("backend/app/main.py" in n for n in names), "Missing backend/app/main.py"
        assert any("backend/app/ai/models/neural_models.py" in n for n in names), "Missing V2 neural_models.py"
        assert any("frontend/src/components/GeometricArt.tsx" in n for n in names), "Missing V2 GeometricArt.tsx"
        assert not any(n.endswith((".db", "-wal", "-shm", "/.env")) for n in names), "Forbidden local DB or .env found in ZIP!"
    return count


def populate_delivery(target_dir: Path) -> None:
    if target_dir.exists():
        shutil.rmtree(target_dir)
    target_dir.mkdir(parents=True, exist_ok=True)

    zip_path = target_dir / "BriefReady_V2_Source.zip"
    zipped_files = create_clean_source_zip(zip_path)

    docs_to_copy = [
        "BriefReady_V2_Team_Pookie_Implementation_Report.pdf",
        "BriefReady_V2_Editable_Report.docx",
        "README.md",
        "RUN_LOCALLY.md",
        "DEPLOYMENT_GUIDE.md",
        "FEATURE_STATUS.md",
        "PRE_UPGRADE_AUDIT.md",
        "V2_CHANGELOG.md",
        "TEST_RESULTS.md",
        "AI_EVALUATION_REPORT.md",
        "KNOWN_LIMITATIONS.md",
        "AI_ASSISTANCE_DISCLOSURE.md",
        "THIRD_PARTY_NOTICES.md",
        "ROUND_2_SUBMISSION_ANSWERS.md",
        "START_BRIEFREADY.ps1",
    ]
    for name in docs_to_copy:
        src = ROOT / name
        if not src.exists():
            raise FileNotFoundError(f"Required V2 delivery file missing: {src}")
        shutil.copy2(src, target_dir / name)

    # Copy actual V2 screenshots & machine-readable evaluation JSON
    shutil.copytree(ROOT / "docs" / "screenshots", target_dir / "screenshots")
    shutil.copytree(ROOT / "docs" / "evaluation", target_dir / "evaluation_results")

    print(
        f"Created verified V2 delivery package: {target_dir} "
        f"({zipped_files} clean source files in ZIP, {len(docs_to_copy)} reports/docs + screenshots + evaluation JSON)"
    )


def main() -> None:
    populate_delivery(LOCAL_DELIVERY)
    populate_delivery(DOWNLOADS_DELIVERY)


if __name__ == "__main__":
    main()
