"""How long each step of the Denial Explanation Assistant takes, over HTTP, on one local computer (Phase 7).

    python -m scripts.measure_denial_performance --out data/evaluation/performance_v1/run.json

Starts its own backend with a fresh database (as scripts.benchmark_final does), raises the hourly limits for it, runs
the flow one request at a time, then a small number of people at once, large files and files that must be refused, and
stops the backend. Synthetic notices only. It is a bounded check, not a stress test, and says nothing about how much
traffic a deployment could take. psutil comes with the installed PyMuPDF tools and is only used for CPU and memory."""

from __future__ import annotations

import argparse
import json
import os
import platform
import statistics
import sys
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx
import psutil

from scripts.benchmark_final import BENCH_OVERRIDES, STATE, _scan_pdf, _text_pdf, password, prepare, stop

NAME, PORT = "denial_perf", 8722
BASE = f"http://127.0.0.1:{PORT}/api/v1"
MEMBERS = ("priya.member", "lee.member", "robin.member", "jordan.provider", "casey.provider")
LIMITS = ("DOCUMENT_UPLOADS_PER_HOUR", "DOCUMENT_ANALYSES_PER_HOUR", "EXPLANATIONS_PER_HOUR",
          "DOCUMENT_READS_PER_HOUR", "EVIDENCE_BUILDS_PER_HOUR", "REJECTED_UPLOADS_PER_HOUR",
          "SUPPORT_CASES_PER_HOUR", "CHAT_RATE_LIMIT_PER_MINUTE")
REASONS = (("Lumbar spine MRI", "Prior authorization was not obtained before the service."),
           ("Massage therapy", "Massage therapy is not covered by the plan."),
           ("Office visit", "This is a duplicate of a claim that was already processed."),
           ("Lumbar spine MRI", "The operative report was not received."))
QUERIES = {
    "notices of one person, newest first": "SELECT * FROM denial_notices WHERE owner_user_id = (SELECT id FROM users "
                                           "WHERE email = 'priya.member@example.test') ORDER BY created_at DESC "
                                           "LIMIT 21",
    "latest explanation of a notice": "SELECT * FROM denial_explanations WHERE denial_id = (SELECT denial_id FROM "
                                      "denial_explanations LIMIT 1) AND language = 'en' "
                                      "ORDER BY created_at DESC LIMIT 1",
    "latest evidence of a notice": "SELECT * FROM denial_evidence_packages WHERE denial_id = (SELECT denial_id FROM "
                                   "denial_evidence_packages LIMIT 1) ORDER BY created_at DESC LIMIT 1",
    "audit events of a notice": "SELECT * FROM audit_logs WHERE resource_ref = (SELECT id::text FROM denial_notices "
                                "LIMIT 1) ORDER BY id DESC LIMIT 50",
}


def lines(i: int) -> list[str]:
    service, reason = REASONS[i % len(REASONS)]
    return ["SYNTHETIC SAMPLE - fictional data", "Notice of Claim Denial", "Notice date: 2026-12-15",
            "Plan code: SYN-PLAN-GOLD-01", f"Claim number: SYN-CLM-2026-{880000 + i}", "Date of service: 2026-06-10",
            f"Requested service: {service}", "Decision: Denied", f"Reason for denial: {reason}",
            "Appeal deadline: 2027-02-01", f"Page mark {uuid4()}"]


class Recorder:
    def __init__(self) -> None:
        self.rows: dict[str, list[tuple[float, bool]]] = {}
        self.lock = threading.Lock()

    def time(self, name: str, call: Callable[[], httpx.Response], want: tuple[int, ...] = (200, 201)) -> httpx.Response:
        start = time.perf_counter()
        r = call()
        self.add(name, time.perf_counter() - start, r.status_code in want)
        return r

    def add(self, name: str, seconds: float, ok: bool) -> None:
        with self.lock:
            self.rows.setdefault(name, []).append((seconds, ok))

    def table(self) -> dict[str, dict[str, float]]:
        out = {}
        for name, rows in self.rows.items():
            ms = sorted(s * 1000 for s, _ in rows)
            out[name] = {"requests": len(ms), "average ms": round(statistics.fmean(ms), 1),
                         "median ms": round(statistics.median(ms), 1),
                         "p95 ms": round(ms[min(len(ms) - 1, int(0.95 * len(ms)))], 1), "slowest ms": round(ms[-1], 1),
                         "errors": sum(not ok for _, ok in rows)}
        return out


class Person:
    def __init__(self, name: str, rec: Recorder) -> None:
        self.http, self.rec = httpx.Client(base_url=BASE, timeout=120), rec
        r = rec.time("sign in", lambda: self.http.post("/auth/login", json={
            "email": f"{name}@example.test", "password": password()}))
        self.http.headers["Authorization"] = f"Bearer {r.json()['access_token']}"

    def upload(self, data: bytes, step: str, want: tuple[int, ...] = (201,)) -> str | None:
        r = self.rec.time(step, lambda: self.http.post("/documents", files={"file": ("n.pdf", data, "application/pdf")},
                                                       data={"declared_purpose": "DENIAL_NOTICE"}), want)
        return r.json().get("document_id")

    def read(self, document_id: str, step: str) -> str:
        """From the request until the details are there."""
        start = time.perf_counter()
        denial = self.http.post("/denials", json={"document_id": document_id, "denial_type": "NOT_SURE"}).json()
        while denial["status"] in ("PROCESSING", "UPLOADED", "QUEUED") and time.perf_counter() - start < 100:
            time.sleep(0.02)
            denial = self.http.get(f"/denials/{denial['denial_id']}").json()
        self.rec.add(step, time.perf_counter() - start, any(f["extracted_value"] for f in denial["fields"]))
        return denial["denial_id"]

    def flow(self, i: int, tag: str = "") -> str:
        d = self.read(self.upload(_text_pdf([lines(i)]), f"upload{tag}") or "", f"read the notice{tag}")
        post, rec = self.http.post, self.rec
        rec.time(f"find reasons and plan rules{tag}", lambda: post(f"/denials/{d}/evidence"))
        rec.time(f"explain in English{tag}", lambda: post(f"/denials/{d}/explanation", json={"language": "en"}))
        rec.time(f"explain in Telugu{tag}", lambda: post(f"/denials/{d}/explanation", json={"language": "te"}))
        for q in ("Why was it denied?", "Does lumbar spine imaging need notes from the clinic?"):
            step = "answer a question" if q.startswith("Why") else "answer with a new search"
            body = {"message": q, "client_message_id": str(uuid4())}
            rec.time(f"{step}{tag}", lambda b=body: post(f"/denials/{d}/explanation/questions", json=b))  # type: ignore[misc]
        return d


class Usage(threading.Thread):
    """CPU (100% is one core) and memory of the backend, sampled twice a second."""

    def __init__(self, pid: int) -> None:
        super().__init__(daemon=True)
        top = psutil.Process(pid)
        self.processes, self.done = [top, *top.children(recursive=True)], threading.Event()
        self.cpu: list[float] = []
        self.memory: list[float] = []

    def run(self) -> None:
        for p in self.processes:
            p.cpu_percent()
        while not self.done.wait(0.5):
            self.cpu.append(sum(p.cpu_percent() for p in self.processes))
            self.memory.append(sum(p.memory_info().rss for p in self.processes) / 2**20)


def database_times() -> dict[str, float]:
    from dotenv import dotenv_values
    from sqlalchemy import create_engine, text
    from sqlalchemy.engine import make_url

    url = make_url(str(dotenv_values(".env")["DATABASE_URL"])).set(database=f"ihsa_bench_{NAME}")
    out = {}
    with create_engine(url).connect() as db:
        for name, query in QUERIES.items():
            plan = db.execute(text(f"EXPLAIN (ANALYZE, FORMAT JSON) {query}")).scalar_one()[0]  # noqa: S608 - fixed text
            out[name] = round(plan["Execution Time"], 3)
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--notices", type=int, default=25)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    BENCH_OVERRIDES.update({name: "600" for name in LIMITS})
    prepare(NAME, Path.cwd(), PORT)
    rec = Recorder()
    try:
        usage = Usage(int((STATE / NAME / "pid").read_text()))
        idle = sum(p.memory_info().rss for p in usage.processes) / 2**20
        Person(MEMBERS[0], Recorder()).flow(999)  # loads the models; its times aren't counted
        usage.start()
        start = time.perf_counter()
        people = [Person(name, rec) for name in MEMBERS]
        for i in range(args.notices):
            people[0].flow(i)
        for _ in range(100):
            rec.time("open the history", lambda: people[0].http.get("/denials"))
        for _ in range(15):
            Person(MEMBERS[1], rec)
        one_by_one = time.perf_counter() - start

        start = time.perf_counter()
        with ThreadPoolExecutor(len(people)) as pool:
            for job in [pool.submit(p.flow, 100 + 10 * k + n, " (5 at once)") for n in range(4)
                        for k, p in enumerate(people)]:
                job.result()
        at_once = time.perf_counter() - start

        me = people[0]
        long_text = [["Terms and conditions of the synthetic plan, for reading only."] * 30] * 19
        for i in range(5):
            me.read(me.upload(_text_pdf([lines(200 + i), *long_text]), "upload, 20 pages") or "", "read 20 pages")
        for i in range(3):
            me.read(me.upload(_scan_pdf([lines(300 + i)]), "upload, scan") or "", "read a scan (local OCR)")
        good, closed_early = _text_pdf([lines(400)]), 0
        for bad in (good[:300], b"not a pdf at all", b"%PDF-1.7\n" + os.urandom(2000)):
            for _ in range(5):
                me.upload(bad, "refuse a damaged file", (400, 415, 422))
        for _ in range(3):
            start = time.perf_counter()
            try:
                refused = me.http.post("/documents", files={"file": ("n.pdf", good + b"0" * (11 * 2**20),
                                                                     "application/pdf")}).status_code in (413, 422)
            except (httpx.ReadError, httpx.WriteError):  # it answers and closes before the whole file was sent
                refused, closed_early = True, closed_early + 1
            rec.add("refuse a file that is too large", time.perf_counter() - start, refused)
        usage.done.set()
        usage.join()
        result: dict[str, Any] = {
            "run_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "computer": f"{platform.system()} {platform.release()}, {psutil.cpu_count()} logical processors, "
                        f"{round(psutil.virtual_memory().total / 2**30)} GB, database on the same computer",
            "language model": "none (fixed wording)", "seconds, one at a time": round(one_by_one, 1),
            "seconds, 5 people at once": round(at_once, 1),
            "too large: connection closed before the answer was read": closed_early, "steps": rec.table(),
            "backend memory MB": {"after start": round(idle), "highest": round(max(usage.memory))},
            "backend CPU %, 100 = one core": {"average": round(statistics.fmean(usage.cpu)),
                                              "highest": round(max(usage.cpu))},
            "database query ms": database_times()}
    finally:
        stop(NAME)
    text = json.dumps(result, indent=1)
    if args.out:
        args.out.write_text(text + "\n", encoding="utf-8", newline="\n")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
