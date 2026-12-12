import contextlib
import json
import subprocess
import threading

import engine as E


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
            clientInfo={"name": "agent_session_namer", "version": "2.0.0"},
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
