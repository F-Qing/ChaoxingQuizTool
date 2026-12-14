# -*- coding: utf-8 -*-
"""真实浏览器接管链路检查（会真的弹出一个 Edge 窗口）：
    python tests/smoke_browser_live.py
"""
import functools
import http.server
import io
import os
import shutil
import socketserver
import sys
import tempfile
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

import chaoxing_extractor_simple as m  # noqa

KEEP = "--keep" in sys.argv
HERE = os.path.dirname(os.path.abspath(__file__))

# 浏览器用户目录（登录状态）指到临时目录，别在真机 %LOCALAPPDATA% 留 26MB
STATE = tempfile.mkdtemp(prefix="chaoxing_live_state_")
m._STATE_DIR_CACHE = STATE


def serve(directory):
    """在随机端口起一个只监听本机的静态服务，用来托管 fixture"""
    handler = functools.partial(http.server.SimpleHTTPRequestHandler,
                                directory=directory)
    server = socketserver.TCPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


server = serve(HERE)
port = server.server_address[1]
url = "http://127.0.0.1:%d/fixture_answers.html" % port
print("fixture served at", url)

s = m.BrowserSession()
t0 = time.time()
s.start(url)
print("start ok in %.1fs, browser=%s" % (time.time() - t0, s.browser_path))
print("profile dir:", m.browser_profile_dir())
assert m.browser_profile_dir().startswith(STATE)
groups = s.collect_tabs()
print("tabs:", len(groups))
for g in groups:
    print("  title=%r pages=%d" % (g["title"], len(g["pages"])))
    for p in g["pages"]:
        print("     -", p["url"][:90], "| cookie len", len(p["cookie"]))

qs, hit_url, label = m.harvest_questions(groups)
print("harvest -> %d 题, url=%r label=%r" % (len(qs), hit_url, label))
for q in qs:
    print("   [%s] %s | 我的答案=%r 正确答案=%r 选项%d"
          % (q["type"], q["stem"][:28], q["my_answer"], q["correct"],
             len(q["options"])))
assert len(qs) == 12, "浏览器渲染后的 DOM 应能解析出 12 题，实际 %d" % len(qs)

if KEEP:
    print("\n窗口保留 15 秒，可以看一下…")
    time.sleep(15)
s.stop()
server.shutdown()
shutil.rmtree(STATE, ignore_errors=True)
print("stopped, alive =", s.alive)
print("\nOK 浏览器链路通过")
