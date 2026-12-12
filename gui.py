import json
import os
import queue
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

import app
import engine as E
import service as S
from stores import Conflict, Store

BG = "#f3f5f7"
INK = "#142f34"
TEAL = "#077865"
MUTE = "#526671"
WHITE = "#ffffff"
FONT = "Microsoft YaHei UI"
MODES = {"离线规则": "local", "Codex CLI": "codex", "兼容 API": "api"}
NAMES = {
    "codex": "Codex",
    "antigravity": "Antigravity",
    "minimax": "MiniMax",
    "workbuddy": "WorkBuddy",
    "zcode": "ZCode",
}


def show(smoke=False):
    window = tk.Tk()
    window.tk.call("tk", "scaling", min(1.45, window.tk.call("tk", "scaling")))
    window.title("会话命名助手   /   Agent Session Namer")
    window.geometry("970x740")
    window.minsize(910, 710)
    window.configure(bg=BG)
    window.option_add("*Font", (FONT, 10))
    style = ttk.Style()
    style.theme_use("clam")
    style.configure(".", font=(FONT, 10), foreground=INK, background=WHITE)
    style.configure("TNotebook", background=BG, borderwidth=0)
    style.configure("TNotebook.Tab", padding=(23, 10), background=BG, foreground=MUTE)
    style.map("TNotebook.Tab", background=[("selected", WHITE)], foreground=[("selected", TEAL)])
    style.configure("TButton", padding=(12, 6), background="#e3edea", borderwidth=0)
    style.configure("Go.TButton", background=TEAL, foreground=WHITE)
    style.map("Go.TButton", background=[("active", "#045746")])
    style.configure("Treeview", rowheight=32, background=WHITE, fieldbackground=WHITE)
    style.configure("Treeview.Heading", padding=7, background="#edf2f2")
    style.map("Treeview", background=[("selected", TEAL)], foreground=[("selected", WHITE)])

    def box(parent, **kw):
        return tk.Frame(parent, bg=WHITE, **kw)

    def label(parent, t, size=10, color=INK, bold=False, **kw):
        return tk.Label(
            parent,
            text=t,
            fg=color,
            bg=parent["bg"],
            anchor="w",
            font=(FONT, size, "bold" if bold else "normal"),
            **kw,
        )

    def button(parent, t, fn, go=False):
        return ttk.Button(
            parent, text=t, command=lambda: guard(fn), style="Go.TButton" if go else "TButton"
        )

    def row(page):
        r = box(page)
        r.pack(fill="x", pady=5)
        return r

    def tab(name):
        f = box(book, padx=24, pady=17)
        book.add(f, text=name)
        return f

    def field(page, name, val, width=26, choices=None, lock=False):
        label(page, name, color=MUTE).pack(side="left", padx=(0, 10))
        v = tk.StringVar(value=val)
        if choices:
            w = ttk.Combobox(
                page, textvariable=v, width=width, values=choices, state="readonly" if lock else "normal"
            )
        else:
            w = ttk.Entry(page, textvariable=v, width=width)
        w.pack(side="left", ipady=3, padx=(0, 16))
        return v

    def textfield(page, n, value):
        w = tk.Text(
            page, height=n, wrap="word", bg="#f6f8fa", fg=INK, padx=9, pady=7, relief="flat", undo=True
        )
        w.pack(fill="x", pady=5)
        w.insert("1.0", value)
        return w

    def fail(ex):
        note.set(
            "未完成   /   "
            + (str(ex) if isinstance(ex, (ValueError, Conflict, RuntimeError)) else type(ex).__name__)[
                :110
            ]
        )

    def guard(fn):
        try:
            fn()
        except Exception as e:
            fail(e)

    events = queue.Queue()
    busy = [False]

    def async_call(fn, done):
        if busy[0]:
            raise ValueError("正在处理，请稍候")
        busy[0] = True
        note.set("处理中…")

        def run():
            try:
                events.put((done, fn()))
            except Exception as e:
                events.put((fail, e))

        threading.Thread(target=run, daemon=True).start()

    def tick():
        try:
            while True:
                fn, value = events.get_nowait()
                busy[0] = False
                guard(lambda: fn(value))
        except queue.Empty:
            pass
        window.after(120, tick)

    def close():
        if busy[0]:
            note.set("正在处理，请等本次操作完成再关闭。")
        else:
            window.destroy()

    window.protocol("WM_DELETE_WINDOW", close)
    c = E.config()
    head = tk.Frame(window, bg=INK, padx=28, pady=16)
    head.pack(fill="x")
    label(head, "会话命名助手", 17, WHITE, True).pack(side="left")
    label(head, "   /   AGENT SESSION NAMER", 10, "#a1c2bb").pack(side="left")
    label(head, "WINDOWS     1.0", 9, "#a1c2bb", True).pack(side="right")
    note = tk.StringVar(value="设置仅存于本机。未保存的修改只用于试写。")
    label(window, "", color=MUTE, textvariable=note, wraplength=900).pack(
        side="bottom", fill="x", padx=26, pady=12
    )
    book = ttk.Notebook(window)
    book.pack(padx=20, pady=(12, 0), fill="both", expand=True)
    edit = tab("命名与试写")
    models = tab("模型与隐私")
    clients = tab("接入管理")
    revise = tab("历史预览")
    log = tab("撤销记录")
    label(edit, "设置标题格式", 14, bold=True).pack(fill="x")
    r = row(edit)
    template = field(
        r,
        "模板",
        c["template"],
        28,
        ["{project}-{task}", "【{project}】{task}", "{app} · {project} / {task}", "{task}"],
    )
    limit = field(r, "摘要字数", c["limit"], 5)
    tone = field(r, "风格", c["style"], 14, ["简洁", "极简", "动词开头", "保留版本号", "技术日志"])
    label(
        edit, '项目别名   ·   JSON 对象，例如  {"my-app":"我的项目"}。规则模式也可用。', color=MUTE
    ).pack(fill="x")
    aliases = textfield(edit, 2, json.dumps(c["aliases"], ensure_ascii=False))
    label(
        edit, "附加提示词   ·   仅供模型使用。离线模式按关键词与首句截取，支持极简长度。", color=MUTE
    ).pack(fill="x")
    extra = textfield(edit, 2, c["extra"])
    label(edit, "试写标题", 14, bold=True).pack(fill="x", pady=(9, 2))
    example = textfield(edit, 2, "《旅行手记》优化地图缩放交互")
    r = row(edit)
    sample = field(r, "客户端", "codex", 14, E.PLATFORMS, True)
    output = label(edit, "生成结果将显示在这里", 12, TEAL, True, wraplength=800)
    output.pack(fill="x", pady=6)

    def trial():
        x = values()
        prompt = example.get("1.0", "end").strip()
        key = sample.get()

        def done(text):
            output.config(text=text or "WAIT · 暂不命名")
            note.set("试写完成，没有修改任何会话。")

        async_call(lambda: E.generate(x, key, prompt), done)

    button(r, "试写", trial).pack(side="left")
    button(r, "保存全部设置", lambda: save(), True).pack(side="right")
    label(models, "每个客户端单独选择生成方式", 14, bold=True).pack(fill="x")
    label(
        models,
        "离线规则不联网。选择 Codex 或 API 会把首段文本、项目线索与提示词发送到相应模型服务，可能产生费用。",
        color=MUTE,
        wraplength=800,
        justify="left",
    ).pack(fill="x", pady=4)
    modes = {}
    for i, key in enumerate(E.PLATFORMS):
        if i % 2 == 0:
            r = row(models)
        mode = c["platforms"].get(key, c["engine"])
        label(r, NAMES[key], color=MUTE, width=14).pack(side="left")
        modes[key] = field(r, "", next(k for k, v in MODES.items() if v == mode), 17, list(MODES), True)
    r = row(models)
    model = field(r, "模型标识", c["model"], 28, ["gpt-6.2-sol", "gpt-6-luna", "gpt-5.6-luna"])
    effort = field(r, "Codex 推理", c["effort"], 9, ["low", "medium", "high"], True)
    chars = field(r, "输入上限", c["max_chars"], 6)
    r = row(models)
    endpoint = field(r, "API 根地址", c["endpoint"], 55)
    r = row(models)
    env = field(r, "密钥环境变量名", c["key_env"], 25)
    label(
        models,
        "密钥只从环境变量读取，请勿在任何设置里填写密钥。API 需支持 /chat/completions。",
        color=MUTE,
    ).pack(fill="x", pady=4)
    button(models, "保存全部设置", lambda: save(), True).pack(anchor="e", pady=8)
    label(clients, "客户端连接", 14, bold=True).pack(fill="x")
    summary = label(clients, "", color=MUTE, justify="left")
    summary.pack(fill="x", pady=4)

    def refresh():
        info = app.doctor()
        status = "未启动"
        if (E.DATA / "watch.enabled").exists():
            status = "等待心跳"
            file = E.DATA / "watch.status"
            if file.exists():
                stamp, errors = json.loads(file.read_text("utf8"))
                if time.time() - stamp < c["interval"] + 90:
                    status = "运行中 " + " ".join(errors)
        summary.config(
            text="\n".join(key.ljust(18) + "   " + msg for key, msg in info)
            + "\n本地监听   ·   "
            + status
        )

    r = row(clients)
    button(r, "刷新检测", refresh).pack(side="left")
    button(r, "安装 Codex Hook", lambda: codex(True)).pack(side="left", padx=7)
    button(r, "移除 Codex Hook", lambda: codex(False)).pack(side="left")

    def codex(enable):
        if enable and not messagebox.askokcancel(
            "启用 Codex 命名",
            "安装用户级 Hook。如检测到旧版 luna-title，会先备份并替换入口，移除时恢复。请不要同时启用市场插件。",
        ):
            return
        app.codex_hooks(enable)
        note.set("已更新。请在 Codex 设置 → Hooks 确认信任状态。")

    label(clients, "本地监听   /   实验性存储适配", 12, bold=True).pack(fill="x", pady=(8, 0))
    label(
        clients,
        "仅处理开启后新增、标题稳定的会话，客户端完全退出后才写库。暂停不终止已开始的操作。请勿在改名时重启客户端。",
        color=MUTE,
        wraplength=800,
        justify="left",
    ).pack(fill="x")
    r = row(clients)
    watch = {}
    for key in E.PLATFORMS[1:]:
        watch[key] = tk.BooleanVar(value=key in c["watch"])
        ttk.Checkbutton(r, text=NAMES[key], variable=watch[key]).pack(side="left", padx=8)
    r = row(clients)
    interval = field(r, "扫描间隔（秒）", c["interval"], 7)
    delay = field(r, "稳定等待（秒）", c["delay"], 7)
    auto = tk.BooleanVar(
        value=(
            Path(os.environ.get("APPDATA", "."))
            / "Microsoft/Windows/Start Menu/Programs/Startup/AgentSessionNamer.vbs"
        ).exists()
    )
    ttk.Checkbutton(r, text="登录 Windows 后启动监听", variable=auto).pack(side="right")

    def values():
        return E.validate(
            dict(
                c,
                template=template.get(),
                limit=int(limit.get()),
                aliases=json.loads(aliases.get("1.0", "end")),
                extra=extra.get("1.0", "end").strip(),
                style=tone.get(),
                model=model.get(),
                effort=effort.get(),
                endpoint=endpoint.get(),
                key_env=env.get(),
                max_chars=int(chars.get()),
                interval=int(interval.get()),
                delay=int(delay.get()),
                platforms={k: MODES[v.get()] for k, v in modes.items()},
                watch=[k for k, v in watch.items() if v.get()],
            )
        )

    def save():
        x = values()
        for key in set(x["watch"]) - set(c["watch"]):
            for name in S.PATHS:
                if name.split("-")[0] == key and Store(name).path.exists():
                    S.baseline(Store(name))
        E.save(x)
        c.update(x)
        note.set("配置已保存。监听开关和登录启动请在接入管理中应用。")

    def start(on):
        if on:
            save()
        app.background(on)
        app.startup(auto.get() and on)
        note.set("监听已启动，关闭此窗口后继续运行。" if on else "监听已暂停，已关闭登录启动。")
        refresh()

    r = row(clients)
    button(r, "保存并启动监听", lambda: start(True), True).pack(side="left")
    button(r, "暂停监听", lambda: start(False)).pack(side="left", padx=8)

    def grid(page):
        tree = ttk.Treeview(
            page,
            columns=("source", "old", "new", "status"),
            show="headings",
            height=11,
            selectmode="browse",
        )
        for name, t, w in zip(
            tree["columns"], ["来源", "原标题", "新标题", "状态"], [110, 290, 290, 95]
        ):
            tree.heading(name, text=t)
            tree.column(name, width=w, minwidth=65)
        tree.pack(fill="both", expand=True, pady=8)
        return tree

    def fill(tree, items):
        tree.delete(*tree.get_children())
        tree.mapping = {}
        for p, state in items:
            item = tree.insert("", "end", values=(p["store"], p["old"], p["new"], state))
            tree.mapping[item] = (p, state)

    def chosen(tree):
        if not tree.selection():
            raise ValueError("请先选择记录")
        return tree.mapping[tree.selection()[0]]

    label(revise, "历史会话只读预览", 14, bold=True).pack(fill="x")
    label(
        revise,
        "每次最多预览 5 个候选，使用已保存的模型设置。仅选中的一条会写入，请先退出对应客户端。",
        color=MUTE,
    ).pack(fill="x")
    r = row(revise)
    src = field(r, "来源", "workbuddy", 17, [k for k in S.PATHS if k != "zcli"], True)
    table = grid(revise)

    def preview():
        from itertools import islice

        source = Store(src.get())

        def done(items):
            fill(table, [(p, "预览") for p in items])
            note.set(f"已生成 {len(items)} 条候选。无候选时请检查客户端版本、手动标题或会话状态。")

        async_call(lambda: list(islice(S.proposals(source, E.config()), 5)), done)

    def commit():
        p, state = chosen(table)
        if messagebox.askokcancel("写入标题", p["old"] + "\n→ " + p["new"]):
            S.apply(p)
            table.delete(table.selection()[0])
            recent()
            note.set("已写入，可以在撤销记录中恢复。")

    button(r, "生成候选", preview).pack(side="left")
    button(r, "应用选中标题", commit, True).pack(side="right")
    label(log, "最近 100 条标题变更", 14, bold=True).pack(fill="x")
    label(log, "标题发生再次变化时不覆盖。pending 表示写入中或上次异常退出。", color=MUTE).pack(fill="x")
    hist = grid(log)

    def recent():
        fill(hist, [(json.loads(v["plan"]), v["status"]) for v in S.history()])

    def restore():
        p, state = chosen(hist)
        if state not in ("done", "pending"):
            raise ValueError("该条目不可撤销")
        if messagebox.askokcancel("恢复原标题", p["new"] + "\n→ " + p["old"]):
            S.undo(p)
            recent()
            note.set("已恢复原标题")

    r = row(log)
    button(r, "刷新记录", recent).pack(side="left")
    button(r, "恢复选中标题", restore, True).pack(side="right")
    tick()
    refresh()
    recent()
    if smoke:
        for index in range(5):
            book.select(index)
            window.update()
            page = book.nametowidget(book.select())
            print(index, page.winfo_height(), page.winfo_reqheight())
        window.destroy()
    else:
        window.mainloop()
