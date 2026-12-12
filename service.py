"""Queue and recovery journal for local title changes."""

from __future__ import annotations

import contextlib
import json
import os
import sqlite3
import subprocess
import threading
import time
import uuid
from pathlib import Path

import engine as E
from stores import PATHS, Conflict, Store, available


def initialize():
    E.DATA.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not E.SETTINGS.exists():
        E.save(E.config())


@contextlib.contextmanager
def journal():
    initialize()
    db = sqlite3.connect(E.DATA / "journal.sqlite", timeout=4)
    db.row_factory = sqlite3.Row
    db.execute("""create table if not exists jobs(
      store text,sid text,status text,stamp integer,title text,plan text,primary key(store,sid))""")
    try:
        with db:
            yield db
    finally:
        db.close()


def record(p, status):
    with journal() as d:
        d.execute(
            "insert or replace into jobs values(?,?,?,?,?,?)",
            (p["store"], p["id"], status, int(time.time()), None, json.dumps(p, ensure_ascii=False)),
        )


def history():
    with journal() as d:
        return [
            dict(r)
            for r in d.execute(
                "select * from jobs where plan is not null order by stamp desc,rowid desc limit 100"
            )
        ]


def undo(p):
    if p["store"] == "codex":
        with server() as rpc:
            if rpc("thread/read", threadId=p["id"])["thread"].get("name") != p["new"]:
                raise Conflict("标题已变化")
            if not p["old"]:
                raise Conflict("客户端没有提供原标题")
            rpc("thread/name/set", threadId=p["id"], name=p["old"])
    else:
        Store(p["store"]).change(p, True)
    record(p, "restored")


def apply(p):
    record(p, "pending")
    try:
        Store(p["store"]).change(p)
    except Exception:
        record(p, "conflict")
        raise
    record(p, "done")


def baseline(s):
    ids = s.ids()
    with journal() as d:
        d.executemany(
            "insert or ignore into jobs values(?,?,'existing',0,null,null)", ((s.name, i) for i in ids)
        )
        d.execute("insert or replace into jobs values(?,'','baseline',0,null,null)", (s.name,))
    return len(ids)


def proposals(s, c, automatic=False):
    now = int(time.time())
    if automatic:
        with journal() as d:
            known = {
                r["sid"]: r
                for r in d.execute("select sid,status,stamp,title from jobs where store=?", (s.name,))
            }
        if "" not in known:
            baseline(s)
            return
    entries = s.entries()
    attempts = 0
    for e in reversed(entries):
        sid = e["id"]
        if not sid:
            continue
        if automatic:
            row = known.get(sid)
            if not row:
                with journal() as d:
                    d.execute(
                        "insert or ignore into jobs values(?,?,'waiting',?,?,null)",
                        (s.name, sid, now, e["title"]),
                    )
                continue
            if row["status"] != "waiting" or now - row["stamp"] < c["delay"]:
                continue
            if row["title"] != e["title"]:
                with journal() as d:
                    d.execute(
                        "update jobs set status='changed',title=null where store=? and sid=?",
                        (s.name, sid),
                    )
                continue
            if not available(s.path) or (s.peer and not available(s.peer)):
                return
        try:
            s.plan(sid, e["title"], "")
            text = s.prompt(sid)
            if not text:
                continue
            attempts += 1
            if attempts > 5:
                return
            if automatic:
                with journal() as d:
                    d.execute(
                        "update jobs set status='attempt',title=null where store=? and sid=?",
                        (s.name, sid),
                    )
            new = E.generate(c, s.kind, text, Path(e["folder"] or "").name)
            if not new or new == e["title"]:
                if automatic:
                    with journal() as d:
                        d.execute(
                            "update jobs set status='skip',title=null where store=? and sid=?",
                            (s.name, sid),
                        )
                continue
            yield s.plan(sid, e["title"], new)
        except (Conflict, UnicodeError, json.JSONDecodeError):
            continue


def watch_once(c):
    errors = []
    for name in PATHS:
        if name == "zcli":
            continue
        s = Store(name)
        if s.kind not in c["watch"] or not s.path.exists():
            continue
        try:
            for i, p in enumerate(proposals(s, c, True)):
                if not (E.DATA / "watch.enabled").exists():
                    return errors
                apply(p)
                if i >= 4:
                    break
        except Exception as ex:
            errors.append(name + " " + type(ex).__name__)
    return errors


def watcher():
    initialize()
    import msvcrt

    with (E.DATA / "watch.lock").open("a+b") as f:
        f.seek(0)
        try:
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            return
        flag = E.DATA / "watch.enabled"
        while flag.exists():
            try:
                c = E.config()
                errors = watch_once(c)
                wait = c["interval"]
            except Exception as ex:
                errors = [type(ex).__name__]
                wait = 30
            (E.DATA / "watch.status").write_text(json.dumps([time.time(), errors]), "utf8")
            for _ in range(wait):
                if not flag.exists():
                    return
                time.sleep(1)


@contextlib.contextmanager
def server():
    p = subprocess.Popen(
        [E.codex_exe(), "app-server"],
        cwd=E.DATA,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        creationflags=E.FLAGS,
    )
    timer = threading.Timer(75, p.kill)
    timer.start()

    def rpc(method, **params):
        q = {"method": method, "params": params}
        if method != "initialized":
            q["id"] = 1
        p.stdin.write(json.dumps(q).encode() + b"\n")
        p.stdin.flush()
        if "id" not in q:
            return
        for line in p.stdout:
            obj = json.loads(line)
            if obj.get("id") == 1 and "method" not in obj:
                if "error" in obj:
                    raise RuntimeError("Codex " + method)
                return obj["result"]
        raise EOFError()

    try:
        rpc(
            "initialize",
            clientInfo={"name": "agent_session_namer", "version": "1.0.0"},
            capabilities={"experimentalApi": True},
        )
        rpc("initialized")
        yield rpc
    finally:
        timer.cancel()
        p.stdin.close()
        try:
            p.wait(timeout=2)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait()
        p.stdout.close()


def hook(d, delay=8):
    if os.environ.get("ASN_GENERATING") or d.get("agent_id") or d.get("agent_type"):
        return
    text = d.get("prompt", "").strip()
    if not text:
        return
    sid = str(uuid.UUID(d["session_id"]))
    initialize()
    since = E.DATA / "since"
    if not since.exists():
        since.write_text(str(int(time.time()) - 60), "ascii")
    with journal() as db:
        if db.execute("select 1 from jobs where store='codex' and sid=?", (sid,)).fetchone():
            return
    lock = E.DATA / (sid + ".lock")
    if lock.exists() and time.time() - lock.stat().st_mtime > 120:
        lock.unlink(missing_ok=True)
    try:
        lock.touch(exist_ok=False)
    except FileExistsError:
        return
    try:
        time.sleep(delay)
        with server() as rpc:

            def read():
                return rpc("thread/read", threadId=sid)["thread"]

            t = read()
            if t["createdAt"] < int(since.read_text()) or t.get("archived") or t.get("ephemeral"):
                return
            name = t.get("name") or ""
            marker = E.DATA / (sid + ".pending")
            if marker.exists() and json.loads(marker.read_text("utf8")) != name:
                return
            marker.write_text(json.dumps(name), "utf8")
            first = t.get("preview") or ""
            if first and first.strip() != text:
                text = text + "\n首次消息 " + first[:500]
            c = E.config()
            title = E.generate(c, "codex", text, Path(d.get("cwd", "")).name)
            if not title or (read().get("name") or "") != name:
                return
            p = dict(store="codex", id=sid, old=name, new=title)
            record(p, "pending")
            rpc("thread/name/set", threadId=sid, name=title)
            record(p, "done")
            marker.unlink(missing_ok=True)
    finally:
        lock.unlink(missing_ok=True)
