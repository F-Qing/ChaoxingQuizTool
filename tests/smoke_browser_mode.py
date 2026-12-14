# -*- coding: utf-8 -*-
"""浏览器模式与 Cookie 处理的冒烟检查：python tests/smoke_browser_mode.py"""
import io
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

import chaoxing_extractor_simple as m  # noqa

print("VERSION =", m.VERSION)
print("find_browser_path ->", m.find_browser_path())

cookies = [
    {"name": "fid", "value": "123", "domain": ".chaoxing.com"},
    {"name": "SESSION", "value": "abc", "domain": "mooc2-ans.chaoxing.com"},
    {"name": "token", "value": "s3cr3t", "domain": "github.com"},
    {"name": "bad", "value": "", "domain": ""},
]
hdr = m.cookie_header_for(cookies, "mooc2-ans.chaoxing.com")
print("cookie_header_for ->", hdr)
assert "token" not in hdr, "跨站 Cookie 泄漏！"
assert "fid=123" in hdr and "SESSION=abc" in hdr
assert m.cookie_header_for(cookies, "evil-example.com") == ""
assert m.cookie_header_for(cookies, "chaoxing.com") == "fid=123"

curl_header = ("curl 'https://mooc2-ans.chaoxing.com/mooc2-ans/exam/test?courseid=1' "
               "-H 'User-Agent: Mozilla/5.0' "
               "--header 'Cookie: fid=123; _uid=456' "
               "--data-raw 'x=1'")
got = m.normalize_cookie(curl_header)
print("cURL(--header Cookie) ->", got)
assert got == "fid=123; _uid=456", got

curl_b = ("curl 'https://mooc2-ans.chaoxing.com/x' "
          "-b 'lxkkuv=aaa; gvc=bbb'")
got = m.normalize_cookie(curl_b)
print("cURL(-b)              ->", got)
assert got == "lxkkuv=aaa; gvc=bbb", got

print("多行请求头            ->", m.normalize_cookie(
    "Cookie: a=1; b=2\r\nReferer: https://x\r\nUser-Agent: y"))
assert m.normalize_cookie("Cookie: a=1; b=2\r\nReferer: x") == "a=1; b=2"

# ---------- 敏感状态目录：必须避开“文档/桌面”这类网盘会同步的地方 ----------
m._STATE_DIR_CACHE = None
_real_makedirs = os.makedirs
os.makedirs = lambda *a, **k: None            # 探测路径，不在真机目录里建东西
try:
    state = m.local_state_dir()
finally:
    os.makedirs = _real_makedirs
print("local_state_dir ->", state)
assert os.path.basename(state) == m.APP_STATE_DIRNAME
assert "appdata" in state.lower(), "敏感目录应在 AppData 下"
synced = [os.path.realpath(os.path.expanduser(os.path.join("~", d)))
          for d in ("Documents", "Desktop", "OneDrive")]
assert not any(state.lower().startswith(p.lower()) for p in synced), \
    "敏感目录落在了网盘同步区：%s" % state
print("OK 敏感目录不在 文档/桌面/OneDrive：%s" % state)
import tempfile
m._STATE_DIR_CACHE = tempfile.mkdtemp(prefix="chaoxing_smoke_state_")

# ---------- 源码级红线：不关证书校验、不起外部进程 ----------
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = open(os.path.join(HERE, "chaoxing_extractor_simple.py"),
           encoding="utf-8").read()
for forbidden in ("verify=False", "verify = False", "shell=True",
                  "os.system", "pickle", "eval("):
    assert forbidden not in SRC, "源码里出现了 %s" % forbidden
# 唯一的 subprocess：非 Windows 下用 xdg-open 打开结果文件，不执行任何网页内容
assert SRC.count("subprocess") == 2 and "xdg-open" in SRC, SRC.count("subprocess")
print("OK 无 verify=False / shell=True / pickle / eval 等危险调用")

# ---------- harvest_questions：Cookie 只发请求，不进日志和返回值 ----------
class FakeResp:
    def __init__(self, body, url):
        self.text, self.url = body, url


fixture = os.path.join(HERE, "tests", "fixture_answers.html")
with open(fixture, encoding="utf-8") as f:
    page_html = f.read()
SECRET = "SESSIONID=super-secret-cookie-value"
_real_fetch = m.fetch_html
m.fetch_html = lambda url, cookie, timeout=None: FakeResp(page_html, url)
emitted = []
try:
    qs, hit_url, hit_label = m.harvest_questions(
        [{"title": "章节测验", "pages": [
            {"url": "https://mooc2-ans.chaoxing.com/exam/test?id=1",
             "cookie": SECRET, "html": ""}]}],
        emit=lambda kind, text: emitted.append((kind, text)))
finally:
    m.fetch_html = _real_fetch
assert len(qs) == 12, len(qs)
blob = "\n".join(t for _k, t in emitted) + hit_url + hit_label
assert "super-secret-cookie-value" not in blob, "Cookie 泄漏到日志/返回值里了"
assert "SESSIONID=" not in blob
print("OK 提取 %d 题，日志里不含 Cookie；日志=%d 条" % (len(qs), len(emitted)))

print("\nOK 全部断言通过")
