"""Version-specific Windows storage adapters. No writes to open clients."""

import json
import os
import sqlite3
from contextlib import contextmanager

from engine import HOME

PATHS = {
    "antigravity": ".gemini/antigravity/conversation_summaries.db",
    "minimax": ".minimax/v2/sqlite/runtime-state.sqlite",
    "workbuddy": ".workbuddy/workbuddy.db",
    "workbuddy-ai": ".workbuddy-ai/workbuddy.db",
    "zcode": ".zcode/v2/tasks-index.sqlite",
    "zcli": ".zcode/cli/db/db.sqlite",
}
QUERY = {
    "antigravity": """select conversation_id as id,title,workspace_uris as folder from conversation_summaries
  where nesting_depth=0 and coalesce(parent_conversation_id,'')='' and not killed
  and status='CASCADE_RUN_STATUS_IDLE' and title!=''""",
    "minimax": """select session_id as id,title,workspace_dir as folder from local_runtime_sessions
  where columnar_version=3 and visibility='visible' and session_kind='conversation' and archived=0
  and parent_session_id is null and origin_cron_id is null and status='idle' and title!=''""",
    "workbuddy": """select id,title,cwd as folder from sessions where deleted_at is null
  and coalesce(is_background_automation,0)=0 and status='completed' and title!=''""",
    "zcode": """select task_id as id,title,workspace_path as folder from tasks
  where deleted=0 and archived=0 and cron_automation_id is null and forked_from_task_id is null
  and cli_title_source in ('generated','first_input','custom') and title!=''""",
}
IDS = {
    "antigravity": ("conversation_summaries", "conversation_id"),
    "minimax": ("local_runtime_sessions", "session_id"),
    "zcode": ("tasks", "task_id"),
    "workbuddy": ("sessions", "id"),
}


class Conflict(Exception):
    pass


def available(path):
    if os.name != "nt":
        return False
    import ctypes as ct
    from ctypes import wintypes as wt

    kernel = ct.WinDLL("kernel32", use_last_error=True)
    create = kernel.CreateFileW
    create.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD, ct.c_void_p, wt.DWORD, wt.DWORD, wt.HANDLE]
    create.restype = wt.HANDLE
    handle = create(str(path), 0x80000000, 0, None, 3, 0, None)
    if handle in (None, ct.c_void_p(-1).value):
        return False
    kernel.CloseHandle(wt.HANDLE(handle))
    return True


def wire(text):
    b = text.encode()
    n = len(b)
    out = bytearray([10])
    while n >= 128:
        out.append((n & 127) | 128)
        n >>= 7
    out.append(n)
    return bytes(out) + b


def one(d, q, args):
    rows = d.execute(q, args).fetchmany(2)
    if len(rows) != 1:
        raise Conflict("找不到唯一会话")
    return rows[0]


def mutate(d, q, args):
    if d.execute(q, args).rowcount != 1:
        raise Conflict("记录已改变")


class Store:
    def __init__(self, name, root=None):
        root = root or HOME
        self.name = name
        self.kind = name.split("-")[0]
        self.path = root / PATHS[name]
        self.peer = root / PATHS["zcli"] if name == "zcode" else None

    @contextmanager
    def open(self, write=False):
        mode = "rw" if write else "ro"
        if write and not all(available(f) for f in (self.path, self.peer) if f):
            raise Conflict("请先完全退出客户端")
        db = sqlite3.connect(self.path.as_uri() + "?mode=" + mode, uri=True, timeout=1)
        try:
            db.row_factory = sqlite3.Row
            db.execute("pragma trusted_schema=off")
            if self.peer:
                db.execute("attach database ? as cli", (self.peer.as_uri() + "?mode=" + mode,))
            if write:
                db.execute("begin immediate")
            else:
                db.execute("pragma query_only=on")
            yield db
            if write:
                db.commit()
        finally:
            db.close()

    def ids(self):
        t, k = IDS[self.kind]
        with self.open() as d:
            return {r[0] for r in d.execute(f"select {k} from {t}")}

    def entries(self):
        with self.open() as d:
            return [dict(r) for r in d.execute(QUERY[self.kind])]

    def metadata(self, d, sid):
        k = self.kind
        if k == "workbuddy":
            r = one(d, "select custom_title from sessions where id=?", (sid,))
            return dict(r)
        if k == "zcode":
            task = one(
                d,
                "select title_overridden,cli_title,cli_title_source from tasks where task_id=?",
                (sid,),
            )
            session = one(
                d,
                "select title_source,title as peer_title from cli.session where id=? and parent_id is null and time_deleted is null and time_archived is null",
                (sid,),
            )
            return {**dict(task), **dict(session)}
        if k == "minimax":
            r = one(d, "select record_json from local_runtime_sessions where session_id=?", (sid,))
            if "title" in json.loads(r[0]):
                raise Conflict("不支持双重标题字段")
        return {}

    def prompt(self, sid):
        k = self.kind
        with self.open() as d:
            if k == "antigravity":
                r = one(
                    d,
                    "select user_body,user_step_byte_offsets from conversations_fts where conversation_id=? and chunk_index=0 and archived=0",
                    (sid,),
                )
                offsets = json.loads(r[1])
                if not offsets:
                    return ""
                b = r[0].encode()
                return b[offsets[0][1] : offsets[1][1] if len(offsets) > 1 else len(b)].decode()
            if k == "minimax":
                return (
                    one(
                        d,
                        "select json_extract(data_json,'$.msg_content') from local_runtime_message_rows where session_id=? and role='user' order by created_at_ms limit 1",
                        (sid,),
                    )[0]
                    or ""
                )
            if k == "zcode":
                return (
                    one(
                        d,
                        """select json_extract(p.data,'$.text') from cli.part p
                 join cli.message m on p.message_id=m.id and p.session_id=m.session_id where m.session_id=?
                 and json_extract(m.data,'$.role')='user' and json_extract(p.data,'$.type')='text'
                 and coalesce(json_extract(p.data,'$.synthetic'),0)=0 order by m.time_created,p.time_created limit 1""",
                        (sid,),
                    )[0]
                    or ""
                )
        root = self.path.parent / "projects"
        if not sid.replace("-", "").replace("_", "").isalnum():
            raise Conflict("ID 无效")
        for file in root.glob("*/" + sid + ".jsonl"):
            if not file.resolve().is_relative_to(root.resolve()):
                continue
            with file.open(encoding="utf-8-sig") as f:
                for i, line in enumerate(f):
                    if i >= 80:
                        break
                    msg = json.loads(line)
                    if msg.get("role") != "user" or msg.get("sessionId") != sid:
                        continue
                    value = msg.get("content", "")
                    if isinstance(value, str):
                        return value
                    return " ".join(
                        v.get("text", "") for v in value if v.get("type") in ("text", "input_text")
                    )
        return ""

    def plan(self, sid, old, new):
        with self.open() as d:
            before = self.metadata(d, sid)
        if (
            before.get("custom_title")
            or before.get("title_overridden")
            or before.get("title_source") == "custom"
        ):
            raise Conflict("已有自定义标题")
        if self.kind == "zcode" and (before["cli_title"] != old or before["peer_title"] != old):
            raise Conflict("双库标题不一致")
        after = {}
        if self.kind == "workbuddy":
            after = dict(custom_title=new)
        if self.kind == "zcode":
            after = dict(
                title_overridden=1,
                cli_title=new,
                cli_title_source="custom",
                title_source="custom",
                peer_title=new,
            )
        return dict(store=self.name, id=sid, old=old, new=new, before=before, after=after)

    def change(self, plan, undo=False):
        sid = plan["id"]
        old, new = plan["old"], plan["new"]
        before, after = plan["before"], plan["after"]
        if undo:
            old, new, before, after = new, old, after, before
        k = self.kind
        with self.open(True) as d:
            r = one(d, "select title from (" + QUERY[k] + ") where id=?", (sid,))
            if r[0] != old or self.metadata(d, sid) != before:
                raise Conflict("标题已更改，已跳过")
            if k == "workbuddy":
                mutate(
                    d,
                    "update sessions set title=?,custom_title=? where id=? and title=?",
                    (new, after["custom_title"], sid, old),
                )
            elif k == "minimax":
                mutate(
                    d,
                    "update local_runtime_sessions set title=? where session_id=? and title=?",
                    (new, sid, old),
                )
            elif k == "zcode":
                mutate(
                    d,
                    "update tasks set title=?,cli_title=?,title_overridden=?,cli_title_source=? where task_id=? and title=?",
                    (new, new, after["title_overridden"], after["cli_title_source"], sid, old),
                )
                mutate(
                    d,
                    "update cli.session set title=?,title_source=? where id=? and title=?",
                    (new, after["title_source"], sid, old),
                )
            elif k == "antigravity":
                raw, preview = one(
                    d,
                    "select raw_summary,preview from conversation_summaries where conversation_id=?",
                    (sid,),
                )
                if not raw.startswith(wire(old)) or preview != old:
                    raise Conflict("摘要版本不兼容")
                raw = wire(new) + raw[len(wire(old)) :]
                mutate(
                    d,
                    "update conversation_summaries set title=?,preview=?,raw_summary=? where conversation_id=? and title=?",
                    (new, new, raw, sid, old),
                )
                d.execute(
                    "update conversations_fts set title=? where conversation_id=? and title=?",
                    (new, sid, old),
                )
            if (
                self.metadata(d, sid) != after
                or one(d, "select title from (" + QUERY[k] + ") where id=?", (sid,))[0] != new
            ):
                raise Conflict("核对失败，已回滚")
