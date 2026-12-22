"""Run the public search demo on fictional records from a single command."""

import argparse
import json
import mimetypes
import os
import subprocess
import sys
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from scripts.api import APIConfig, SearchAPIHandler, build_search_service


ROOT = Path(__file__).resolve().parents[1]
UI = ROOT / "ui"
RECORDS = (
    ("Temporary Protected Status extension", "This fictional notice extends Temporary Protected Status for eligible residents and describes how to renew work authorization."),
    ("Asylum interview scheduling", "This fictional guidance explains how applicants can reschedule asylum interviews and request an interpreter."),
    ("Citizenship application fees", "This fictional update describes fees and waivers for applications for naturalization."),
    ("Refugee resettlement assistance", "This fictional policy outlines housing and employment assistance for newly arrived refugees."),
)


def show_progress(completed: int, stage: str) -> None:
    bar = "#" * (completed * 5) + "-" * ((4 - completed) * 5)
    print(f"[{bar}] {completed}/4  {stage}", flush=True)


class DemoHandler(SearchAPIHandler):
    def do_GET(self) -> None:
        path = urlsplit(self.path).path
        if path in {"/health", "/search"}:
            super().do_GET()
            return
        if path in {"/", "/index.html"}:
            self.send_response(302)
            self.send_header("Location", "/search.html?query=temporary+protected+status&sort=score")
            self.end_headers()
            return

        asset = (UI / path.lstrip("/")).resolve()
        if not asset.is_relative_to(UI) or not asset.is_file():
            self._not_found()
            return
        body = asset.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", mimetypes.guess_type(asset.name)[0] or "application/octet-stream")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def prepare_demo(directory: Path, port: int) -> APIConfig:
    chunks = directory / "chunks.jsonl"
    with chunks.open("w", encoding="utf-8") as handle:
        for entry_id, (title, summary) in enumerate(RECORDS, start=1):
            policy = {
                "page_ptr_id": entry_id,
                "title": title,
                "announced_date": f"2025-01-0{entry_id}",
                "administration": "Demo",
            }
            for field, value in (("title", title), ("summary", summary)):
                chunk = {
                    "chunk_id": f"demo-{entry_id}-{field}",
                    "page_ptr_id": entry_id,
                    "page_start": 0,
                    "page_end": 0,
                    "source_type": f"policy_{field}",
                    "text": value,
                    "meta": {"policy": policy},
                }
                handle.write(json.dumps(chunk) + "\n")

    config_path = directory / "config.json"
    config = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
    for key, path in config["paths"].items():
        config["paths"][key] = str((ROOT if key == "stopwords_en_txt" else directory) / path)
    config["paths"]["chunks_jsonl"] = str(chunks)
    config_path.write_text(json.dumps(config), encoding="utf-8")

    embeddings = directory / "embeddings"
    run_dir = embeddings / "bge_mean_norm"
    commands = (
        ("Building the keyword index", ("scripts.bm25.build_bm25", "--config", str(config_path))),
        (
            "Loading the embedding model and encoding demo records (first run may download the model)",
            ("scripts.semantic.embed_chunks", "--chunks", str(chunks), "--out_dir", str(embeddings), "--normalize", "--device", "cpu"),
        ),
        ("Building the semantic index", ("scripts.semantic.build_faiss", "--run_dir", str(run_dir))),
    )
    for completed, (stage, command) in enumerate(commands):
        show_progress(completed, stage)
        try:
            subprocess.run(
                [sys.executable, "-m", *command], cwd=ROOT, check=True,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
            )
        except subprocess.CalledProcessError as error:
            print(error.stdout, file=sys.stderr, end="")
            raise
    return APIConfig(
        config_path=config_path,
        chunks_path=chunks,
        run_dir=run_dir,
        allow_origin=f"http://127.0.0.1:{port}",
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8010)
    args = parser.parse_args()
    try:
        with ThreadingHTTPServer(("127.0.0.1", args.port), DemoHandler) as server:
            with TemporaryDirectory(prefix="iptp-demo-") as directory:
                DemoHandler.api_config = prepare_demo(Path(directory), server.server_port)
                show_progress(3, "Warming up the search service")
                DemoHandler.search_service = build_search_service(DemoHandler.api_config)
                show_progress(4, "Demo ready")
                url = f"http://127.0.0.1:{server.server_port}/"
                if sys.stdout.isatty() and "NO_COLOR" not in os.environ:
                    url = f"\x1b[1;4;94m{url}\x1b[0m"
                print(f"\n  Open in your browser: {url}\n", flush=True)
                server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
