"""Capture the guided demo from a real backend, then pack it into one HTML file.

Run from the repository root, with the backend installed and `npm ci` done in frontend/:

    python scripts/record_demo.py

Writes frontend/dist-recorded/erasureproof-demo.html, which opens with no server.
"""

from __future__ import annotations

import base64
import copy
import json
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from fastapi.testclient import TestClient

from erasureproof.api.app import create_app
from erasureproof.config import Settings

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"
OUT = FRONTEND / "dist-recorded"
FACTS = ["maya-cardiology", "maya-hardship"]
KEPT = "maya-travel"
SEARCH = (
    '<meta name="claude:search" content="Interactive recorded demo of ErasureProof, which tests '
    "whether an AI agent really forgot someone. Follow a guided deletion request through lineage, "
    "a source-only delete that leaks, a full deletion plan, probes and a signed certificate. "
    'White panels on pale teal with a dark side menu. All data is synthetic.">'
)


class Recorder:
    def __init__(self, client: TestClient) -> None:
        self.client = client
        self.blobs: list[object] = []
        self.index: dict[str, int] = {}
        self.moments: list[dict[str, int]] = []

    def keep(self, value: object) -> int:
        key = json.dumps(value, sort_keys=True)
        if key not in self.index:
            self.index[key] = len(self.blobs)
            self.blobs.append(value)
        return self.index[key]

    def get(self, path: str) -> object:
        response = self.client.get(path)
        response.raise_for_status()
        return response.json()

    def post(self, path: str, body: object) -> dict:
        response = self.client.post(path, json=body)
        response.raise_for_status()
        return response.json()

    def moment(self, request_id: str | None) -> dict[str, int]:
        facts = self.get("/api/facts")
        paths = ["/api/users", "/api/facts", "/api/requests", "/api/connectors"]
        paths += ["/api/evaluation/latest"]
        paths += [f"/api/lineage/{f['user_id']}/{f['fact_id']}" for f in facts]
        if request_id:
            paths += [f"/api/requests/{request_id}", f"/api/requests/{request_id}/events"]
        entry = {p: self.keep(self.get(p)) for p in paths}
        for fact in facts:
            if fact["fact_id"] in (*FACTS, KEPT):
                question = fact["questions"]["direct"]
                ask = {"user_id": "maya", "question": question}
                entry[f"ask:{question}"] = self.keep(self.post("/api/assistant/ask", ask))
        self.moments.append(entry)
        return entry


def capture() -> dict[str, object]:
    with tempfile.TemporaryDirectory() as folder:
        settings = Settings(data_dir=Path(folder), assistant_mode="mock", pace_ms=180)
        with TestClient(create_app(settings)) as client:
            r = Recorder(client)
            while r.get("/api/evaluation/latest")["evaluation"] is None:
                time.sleep(0.2)
            r.moment(None)
            opened = r.post(
                "/api/requests", {"user_id": "maya", "fact_ids": FACTS, "faults": "transient"}
            )
            rid = opened["request_id"]
            r.moment(rid)
            for action in ("baseline", "plan"):
                r.post(f"/api/requests/{rid}/{action}", {})
                r.moment(rid)
            r.post(f"/api/requests/{rid}/execute", {})
            while (body := r.get(f"/api/requests/{rid}"))["job"]["status"] != "succeeded":
                time.sleep(0.2)
            r.moment(rid)
            r.post(f"/api/requests/{rid}/verify", {})
            r.moment(rid)
            certificate_id = r.post(f"/api/requests/{rid}/certificate", {})["certificate_id"]
            last = r.moment(rid)
            path = f"/api/certificates/{certificate_id}"
            genuine = r.get(path)
            altered = copy.deepcopy(genuine)
            altered["verification"]["leaked"] += 1
            last[path] = r.keep(genuine)
            last["verify:genuine"] = r.keep(r.post("/api/certificates/verify", genuine))
            last["verify:altered"] = r.keep(r.post("/api/certificates/verify", altered))
            run_ms = body["runs"][0]["wall_ms"]
    return {"blobs": r.blobs, "moments": r.moments, "run_ms": run_ms}


def pack(recording: dict[str, object]) -> Path:
    npx = shutil.which("npx")
    if not npx:
        raise SystemExit("npx not found. Install Node.js 20 or later.")
    subprocess.run(
        [npx, "vite", "build", "--mode", "recorded", "--outDir", "dist-recorded"],
        cwd=FRONTEND,
        check=True,
    )
    html = (OUT / "index.html").read_text(encoding="utf-8")
    script = re.search(r'<script type="module"[^>]*src="\./([^"]+)"></script>', html)
    style = re.search(r'<link rel="stylesheet"[^>]*href="\./([^"]+)">', html)
    icon = re.search(r'href="\./favicon\.svg"', html)
    if not (script and style and icon):
        raise SystemExit("The build output has an unexpected shape.")

    def font(match: re.Match[str]) -> str:
        data = (OUT / "assets" / match.group(1)).read_bytes()
        return f"url(data:font/woff2;base64,{base64.b64encode(data).decode()})"

    css = (OUT / style.group(1)).read_text(encoding="utf-8")
    css = re.sub(r"url\(\./([^)]+\.woff2)\)", font, css)
    code = (OUT / script.group(1)).read_text(encoding="utf-8").replace("</script", "<\\/script")
    data = json.dumps(recording, separators=(",", ":")).replace("<", "\\u003c")
    svg = base64.b64encode((OUT / "favicon.svg").read_bytes()).decode()
    html = html.replace(script.group(0), "").replace(style.group(0), f"<style>{css}</style>")
    html = html.replace(icon.group(0), f'href="data:image/svg+xml;base64,{svg}"')
    html = html.replace("</title>", f"</title>{SEARCH}")
    html = html.replace(
        "</body>",
        f'<script type="application/json" id="recording">{data}</script>'
        f'<script type="module">{code}</script></body>',
    )
    target = OUT / "erasureproof-demo.html"
    target.write_text(html, encoding="utf-8")
    return target


if __name__ == "__main__":
    packed = pack(capture())
    print(f"Wrote {packed} ({packed.stat().st_size / 1e6:.1f} MB)")
