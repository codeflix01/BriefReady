"""Adaption AI Adaptive Data Sync CLI (uses documented https://api.prod.adaptionlabs.ai/api/v1/datasets).

Uploads ONLY non-confidential reviewed synthetic evaluation cases when ADAPTION_AI_API_KEY is configured.
Never fabricates remote API responses or model training runs.
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.ai.adaption_client import adaption_client


async def main() -> None:
    status = adaption_client.status()
    print("Adaption AI Status:", json.dumps(status, indent=2))
    if not status["configured"]:
        print("\nBlocked: ADAPTION_AI_API_KEY is not configured. Export ptlive_* key from Adaption Labs dashboard to run sync.")
        return

    ds_path = ROOT / "datasets" / "development" / "development_requests.json"
    data = json.loads(ds_path.read_text(encoding="utf-8"))
    res = await adaption_client.upload_synthetic_dataset("briefready-v2-synthetic-dev", data.get("cases", []))
    print("Upload Result:", json.dumps(res, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
