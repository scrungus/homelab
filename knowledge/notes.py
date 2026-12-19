import collections
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import time
import uuid

from cards import SCHEMA, digest, enrich, generate, parse, validate

ROOT = Path("/vault")
STATE = Path("/data")


def engine(db, op, **params):
    result = subprocess.run(["/code/jev-engine", db], input=json.dumps(
        dict(scope="vault", op=op, **params)), text=True, capture_output=True,
        check=True, timeout=600)
    return json.loads(result.stdout)


def scan(root):
    def fail(exc):
        raise exc
    found = {}
    for folder, dirs, names in os.walk(root, onerror=fail):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        for name in names:
            f = Path(folder, name)
            if name.startswith(".") or f.suffix.lower() != ".md" or f.is_symlink() or not f.is_file():
                continue
            data = f.read_bytes()
            if data.strip():
                found[str(f.relative_to(root))] = digest(data)
    return found


def backlinks(meta):
    targets = collections.defaultdict(set)
    result = collections.defaultdict(set)
    for path, m in meta.items():
        for name in [path[:-3], Path(path).stem, *m["aliases"]]:
            targets[name.casefold()].add(path)
    for path, m in meta.items():
        for link in m["wikilinks"]:
            name = link.split("|")[0].split("#")[0].strip().removesuffix(".md")
            matches = targets[name.casefold()]
            if len(matches) == 1:
                result[next(iter(matches))].add(path)
    return result


def reconcile(root=ROOT, state=STATE):
    files = scan(root)
    sql = sqlite3.connect(state / "state.db", timeout=60)
    sql.executescript("""
      CREATE TABLE IF NOT EXISTS files(id TEXT PRIMARY KEY,path TEXT UNIQUE,sha TEXT,
          schema TEXT,meta TEXT,base TEXT,revision TEXT);
      CREATE TABLE IF NOT EXISTS parts(id TEXT,k TEXT,value TEXT,PRIMARY KEY(id,k));
    """)
    db = state / "jev.db"
    engine(db, "stats")
    old = {p: (i, h, s, json.loads(m), json.loads(b), r)
           for i,p,h,s,m,b,r in sql.execute("SELECT * FROM files")}
    missing = set(old) - set(files)
    by_hash = collections.defaultdict(list)
    for path in missing:
        by_hash[old[path][1]].append(path)
    new_counts = collections.Counter(files[p] for p in files.keys() - old.keys())
    meta, ids, failures = {}, {}, set()
    existing_ids = {r[0] for r in old.values()}
    for path, sha in files.items():
        if path not in old and len(by_hash[sha]) == new_counts[sha] == 1:
            src = by_hash[sha][0]
            old[path] = old.pop(src)
            missing.remove(src)
        row = old.get(path)
        # Stable even when a job stops after engine ingest but before checkpoint.
        ids[path] = row[0] if row else uuid.uuid5(uuid.NAMESPACE_URL, path + ":" + sha).hex
        if not row and ids[path] in existing_ids:
            ids[path] = uuid.uuid4().hex
        try:
            if row and row[1:3] == (sha, SCHEMA):
                meta[path] = row[3]
            else:
                data = (root / path).read_bytes()
                if digest(data) != sha:
                    raise ValueError("changed during scan")
                meta[path] = parse(data)
        except Exception:
            failures.add(path)
    with sqlite3.connect(db) as idx:
        indexed = {r[0] for r in idx.execute("SELECT id FROM docs WHERE scope='vault'")}
    for doc in indexed - set(ids.values()):
        engine(db, "delete", id=doc)
    with sql:
        for path in missing:
            sql.execute("DELETE FROM files WHERE id=?", (old[path][0],))
        active = set(ids.values())
        for doc, in sql.execute("SELECT DISTINCT id FROM parts").fetchall():
            if doc not in active:
                sql.execute("DELETE FROM parts WHERE id=?", (doc,))
    incoming = backlinks(meta)
    jobs = []
    for path, m in meta.items():
        refs = sorted(incoming[path])
        revision = digest(json.dumps([path, refs, files[path], SCHEMA]).encode())
        if path not in old or old[path][-1] != revision or ids[path] not in indexed:
            jobs.append((path, refs, revision))
    started = time.monotonic()
    done = generated = processed = 0
    work = sum(len(meta[path]["spans"]) for path, _, _ in jobs)
    total_spans = sum(len(m["spans"]) for m in meta.values())

    def report():
        elapsed = time.monotonic() - started
        status = dict(total=len(files), indexed=len(files)-len(jobs)+done-len(failures),
                      pending=len(jobs)-done, failed=len(failures), generated=generated,
                      docs_per_min=round(done*60/elapsed, 2) if done else 0,
                      passages=total_spans, remaining_passages=work-processed,
                      eta_seconds=round((work-processed)*elapsed/processed) if processed else
                      (None if work else 0), updated=int(time.time()))
        tmp = state / "progress.tmp"
        tmp.write_text(json.dumps(status))
        tmp.replace(state / "progress.json")
        return status

    def pending_parts():
        # Read at most one extra source at a time. Only the main thread uses SQLite.
        for path, _, _ in jobs:
            if path in failures or (path in old and old[path][1:3] == (files[path], SCHEMA)):
                continue
            try:
                raw = (root / path).read_bytes()
            except OSError:
                continue
            if digest(raw) != files[path]:
                continue
            seen = set()
            for a, b in meta[path]["spans"]:
                if path in failures:
                    break
                part = raw[a:b]
                key = (ids[path], SCHEMA + digest(part))
                if key not in seen and not sql.execute(
                        "SELECT 1 FROM parts WHERE id=? AND k=?", key).fetchone():
                    seen.add(key)
                    yield key, part

    parts = pending_parts()
    pool = ThreadPoolExecutor(max_workers=8)
    pending = {}

    def fill():
        while len(pending) < 16:
            item = next(parts, None)
            if item is None:
                break
            key, raw = item
            pending[key] = pool.submit(generate, raw.decode())

    report()
    fill()
    for path, refs, revision in jobs:
        doc = ids[path]
        before = processed
        used = set()

        def cached(raw):
            nonlocal generated, processed
            k = SCHEMA + digest(raw)
            used.add(k)
            hit = sql.execute("SELECT value FROM parts WHERE id=? AND k=?", (doc,k)).fetchone()
            if hit:
                processed += 1
                return json.loads(hit[0])
            task = pending.pop((doc, k), None)
            fill()
            obj = task.result() if task else generate(raw.decode())
            with sql:
                sql.execute("INSERT OR REPLACE INTO parts VALUES(?,?,?)", (doc,k,json.dumps(obj)))
            processed += 1
            generated += 1
            report()
            return obj

        try:
            data = (root / path).read_bytes()
            if digest(data) != files[path]:
                raise ValueError("changed during ingestion")
            m = meta[path]
            reuse = path in old and old[path][1:3] == (files[path], SCHEMA)
            base = old[path][4] if reuse else enrich(data, m, cached)
            card = dict(base, path=path, backlinks=refs, **{
                k: m[k] for k in ("tags","aliases","wikilinks","frontmatter")})
            card["entities"] = base["entities"] + [path] + m["aliases"] + m["wikilinks"] + refs
            card["topics"] = base["topics"] + m["tags"]
            validate(card, data)
            if (root/path).read_bytes() != data:
                raise ValueError("changed during generation")
            engine(db, "ingest", id=doc, text=data.decode(), card=card)
            with sql:
                sql.execute("INSERT OR REPLACE INTO files VALUES(?,?,?,?,?,?,?)",
                            (doc,path,files[path],SCHEMA,json.dumps(m),json.dumps(base),revision))
                if not reuse:
                    for k, in sql.execute("SELECT k FROM parts WHERE id=?", (doc,)).fetchall():
                        if k not in used:
                            sql.execute("DELETE FROM parts WHERE id=? AND k=?", (doc,k))
        except Exception as exc:
            failures.add(path)
            for key in list(pending):
                if key[0] == doc:
                    pending.pop(key).cancel()
            fill()
            print("failed", doc, type(exc).__name__, flush=True)
        processed = before + len(meta[path]["spans"])
        done += 1
        report()
    pool.shutdown()
    sql.close()
    return report()


def query(db, text, op="search"):
    return engine(db, op, query=text, predicate="is supported by",
                  max_docs=8, max_routes=12, max_passages=5)


def search(text):
    db = STATE / "jev.db"
    result = query(db, text)
    with sqlite3.connect(db) as con:
        for r in result["rows"]:
            card = con.execute("SELECT card FROM cards JOIN docs ON doc=docs.row WHERE id=?",
                               (r["id"],)).fetchone()
            if card:
                c = json.loads(card[0])
                if c["source_sha256"] == r["source_sha256"]:
                    r["path"] = str(ROOT / c["path"])
    result["rows"] = [r for r in result["rows"] if "path" in r]
    return result


if __name__ == "__main__":
    if sys.argv[1:] == ["benchmark"]:
        f = STATE / "benchmark-v1.json"
        print(f.read_text() if f.exists() else "Awaiting completed ingestion and evaluation")
    elif sys.argv[1:] == ["status"]:
        f = STATE / "progress.json"
        print(f.read_text() if f.exists() else "Awaiting initial sync")
    elif sys.argv[1:2] == ["search"] and len(sys.argv) > 2:
        print(json.dumps(search(" ".join(sys.argv[2:])), ensure_ascii=False))
    else:
        sys.exit("notes status | notes benchmark | notes search QUERY")
