# -*- coding: utf-8 -*-
"""界面流程检查（会短暂创建真实 Tk 窗口，已 withdraw）：
    python tests/test_ui_flow.py

覆盖：向导式布局的关键控件都在、手动模式折叠、按钮文案随模式切换、
未启动浏览器时点提取会自动展开备用模式、提取结果消息会落盘成 TXT。
"""
import io
import os
import sys
import json
import inspect
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

import tkinter as tk  # noqa

import chaoxing_extractor_simple as m  # noqa

OUT = tempfile.mkdtemp(prefix="chaoxing_ui_test_")
m._OUTPUT_DIR_CACHE = OUT          # 提取结果写到临时目录，别污染工程目录
STATE = tempfile.mkdtemp(prefix="chaoxing_state_")
m._STATE_DIR_CACHE = STATE         # API Key / 登录状态同样隔离到临时目录


class MsgBox:
    """替掉所有弹窗，记录被调用的次数和文案；yes 控制 askyesno 的返回值"""

    def __init__(self):
        self.calls = []
        self.yes = True

    def _rec(self, kind):
        def f(title, msg, **kw):
            self.calls.append((kind, title, msg))
            return self.yes if kind == "askyesno" else None
        return f

    def __getattr__(self, name):
        return self._rec(name)


class DeadBrowserSession:
    """假浏览器会话：窗口已经被用户关掉了"""

    def __init__(self):
        self.alive = True
        self.browser_path = r"C:\Program Files\Edge\msedge.exe"

    def collect_tabs(self):
        self.alive = False
        raise m.BrowserUnavailable("浏览器窗口已经关闭了，请重新点“🌐 启动浏览器”。")

    def stop(self):
        self.alive = False


def pump(app, ms=200):
    """把消息泵跑几轮（_poll_queue 是 after 定时任务）"""
    import time
    end = time.time() + ms / 1000.0
    while time.time() < end:
        app.root.update()
        time.sleep(0.01)


def main():
    box = MsgBox()
    m.messagebox = box
    m.show_tutorial = lambda parent: box.calls.append(("tutorial", "", ""))
    # 别真用记事本把结果文件打开
    m.BeginnerApp._open_file = staticmethod(lambda path: None)

    root = tk.Tk()
    root.withdraw()
    app = m.BeginnerApp(root)

    # 1) 向导式布局：先浏览器、再提取，Cookie 框默认收起
    assert app.browser_btn and app.extract_btn and app.manual_frame
    assert app.manual_frame not in app.manual_frame.master.pack_slaves(), \
        "手动模式默认应该收起"
    assert "启动浏览器" in app.browser_btn.cget("text")
    assert "读浏览器当前页面" in app.extract_btn.cget("text")
    assert "还没启动" in app.browser_status_var.get()
    assert app.browser_close_btn not in app.browser_close_btn.master.pack_slaves(), \
        "浏览器没开时不该显示“关闭浏览器窗口”"
    assert app.wipe_login_var.get() is False, "默认不该清空登录状态"
    print("OK 1 布局：① 启动浏览器 / ② 提取，手动模式默认收起")

    # 2) 按钮文案跟随模式
    app.manual_var.set(True)
    app._toggle_manual()
    assert app.manual_frame in app.manual_frame.master.pack_slaves()
    assert "手动模式" in app.extract_btn.cget("text")
    app.auto_ai_var.set(True)
    app._sync_auto_ai_hint()
    assert "自动 AI" in app.extract_btn.cget("text")
    app.auto_ai_var.set(False)
    app.manual_var.set(False)
    app._toggle_manual()
    assert "读浏览器当前页面" in app.extract_btn.cget("text")
    print("OK 2 按钮文案随 手动模式 / 自动 AI 切换")

    # 3) 没启动浏览器就点提取 → 问要不要现在打开，而不是把用户推去复制 Cookie
    box.calls.clear()
    box.yes = False                       # 用户点“否”，测试里不真的开浏览器
    app.on_extract()
    pump(app, 100)
    assert any(t == "还没启动浏览器" for _k, t, _x in box.calls), box.calls
    assert not app.manual_var.get(), "不该自动展开手动模式，把用户推回 F12 老路"
    assert not app.busy and not app.browser.alive
    print("OK 3 未启动浏览器时点提取：先问要不要启动，且不弹备用 Cookie 框")

    # 3b) 浏览器窗口被关掉 → 提示重新点开，状态回到未启动
    app.browser = DeadBrowserSession()
    box.calls.clear()
    app.on_extract()
    pump(app, 150)
    assert any(t == "没能读到浏览器" for _k, t, _x in box.calls), box.calls
    assert "还没启动" in app.browser_status_var.get()
    assert app.browser_btn.cget("state") == "normal"
    assert not app.busy and not app.manual_var.get()
    print("OK 3b 浏览器窗口关闭后：提示重新点“启动浏览器”，界面回到初始态")

    # 4) 手动模式漏填 Cookie → 精准提示，不发请求
    app.manual_var.set(True)
    app._toggle_manual()
    app.url_entry.delete(0, "end")
    app.url_entry.insert(0, "https://mooc2-ans.chaoxing.com/exam/test?id=1")
    app.cookie_entry.delete(0, "end")
    box.calls.clear()
    app.on_extract()
    pump(app, 100)
    assert any("还差一步" == t for _k, t, _x in box.calls), box.calls
    assert not app.busy
    print("OK 4 手动模式缺 Cookie 时拦下，不进入忙碌态")

    # 5) 提取成功的消息泵路径：自动保存 TXT，题目数据落到 self.questions
    fake = [{"type": "单选题", "stem": "CSS是( )的缩写",
             "options": ["A. x", "B. y", "C. Cascading Style Sheets"],
             "my_answer": "C", "correct": "C", "answered": True},
            {"type": "判断题", "stem": "padding 会撑开边框",
             "options": ["A. 对", "B. 错"], "my_answer": "",
             "correct": "对", "answered": True}]
    app._set_busy(True)
    app.msg_q.put(("done", fake))
    pump(app, 400)
    files = [f for f in os.listdir(OUT) if f.startswith("学习通题库")]
    assert len(files) == 1, files
    with open(os.path.join(OUT, files[0]), encoding="utf-8-sig") as f:
        text = f.read()
    assert "【第 1 题】题型：单选题" in text, text
    assert "正确答案：C" in text and "我的答案" not in text, text
    assert "A. 正确" in text and "B. 错误" in text, "判断题选项要按标准写"
    assert "正确答案：A" in text, "判断题“对”要写成 A"
    assert "（AI 补答）" not in text
    assert not app.busy and len(app.questions) == 2
    assert app.save_btn.cget("state") == "normal"
    print("OK 5 提取完成 → 自动保存 %s" % files[0])

    # 6) 一道题都没有：不报错，引导去看教程
    app.msg_q.put(("done", []))
    pump(app, 300)
    assert any(k == "tutorial" for k, _t, _x in box.calls), box.calls
    assert not app.busy
    print("OK 6 0 题时给出引导并回到空闲态")

    # 7) AI 设置读写：只能落在敏感状态目录，程序旁边不许留副本
    app.ai_key.delete(0, "end")
    app.ai_key.insert(0, "sk-test")
    assert app._save_ai_settings() is None
    assert os.path.isfile(os.path.join(STATE, m.AI_CONFIG_NAME))
    assert not os.path.exists(os.path.join(OUT, m.AI_CONFIG_NAME)), \
        "API Key 不该写在程序旁边（桌面/文档常被网盘同步）"
    with open(os.path.join(STATE, m.AI_CONFIG_NAME), encoding="utf-8") as f:
        assert json.load(f)["wipe_login"] is False
    print("OK 7 AI 设置只落在 %s" % STATE)

    # 7b) 旧版遗留在程序旁边的敏感文件 → 整体搬走，原位置不留明文 Key
    os.remove(os.path.join(STATE, m.AI_CONFIG_NAME))
    with open(os.path.join(OUT, m.AI_CONFIG_NAME), "w", encoding="utf-8") as f:
        json.dump({"base": "https://x/v1", "key": "sk-old"}, f)
    os.makedirs(os.path.join(OUT, m.BROWSER_PROFILE_DIRNAME), exist_ok=True)
    tip = m.migrate_legacy_state()
    assert tip and "ai_config" in tip and "browser_profile" in tip, tip
    assert not os.path.exists(os.path.join(OUT, m.AI_CONFIG_NAME)), "旧明文文件必须没了"
    assert not os.path.isdir(os.path.join(OUT, m.BROWSER_PROFILE_DIRNAME))
    assert json.load(open(os.path.join(STATE, m.AI_CONFIG_NAME),
                          encoding="utf-8"))["key"] == "sk-old"
    assert os.path.isdir(os.path.join(STATE, m.BROWSER_PROFILE_DIRNAME)), "登录状态目录一起搬走"

    # 7c) 新旧都有 → 不覆盖新配置，只提醒用户删掉旧的
    with open(os.path.join(OUT, m.AI_CONFIG_NAME), "w", encoding="utf-8") as f:
        json.dump({"key": "sk-legacy-duplicate"}, f)
    tip = m.migrate_legacy_state()
    assert tip and "手动删除" in tip, tip
    assert json.load(open(os.path.join(STATE, m.AI_CONFIG_NAME),
                          encoding="utf-8"))["key"] == "sk-old"
    os.remove(os.path.join(OUT, m.AI_CONFIG_NAME))
    print("OK 7b/7c 旧文件搬离程序目录；已有新配置时不覆盖，只提示")

    # 8) 关闭浏览器按钮：只在浏览器运行时出现
    app.browser = m.BrowserSession()
    app.browser.page = object()
    app.browser.browser_path = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
    app._refresh_browser_state()
    assert app.browser_close_btn in app.browser_close_btn.master.pack_slaves()
    assert "Edge 正在运行" in app.browser_btn.cget("text")
    app.browser.stop = lambda: setattr(app.browser, "page", None)
    app.on_close_browser()
    assert app.browser.page is None
    assert app.browser_close_btn not in app.browser_close_btn.master.pack_slaves(), \
        "关掉后按钮要收起，否则调试端口的暴露时长没法控制"
    print("OK 8 “✖ 关闭浏览器窗口”按状态显隐，点了真的会关")

    # 9) 勾选“退出时清空登录状态”→ 关窗删掉工具专用浏览器目录
    prof = m.browser_profile_dir()
    os.makedirs(prof, exist_ok=True)
    with open(os.path.join(prof, "Cookies"), "w", encoding="utf-8") as f:
        f.write("fake-login-state")
    app.wipe_login_var.set(True)
    real_destroy = root.destroy
    root.destroy = lambda: None            # 这一步只验证清理动作
    app._on_close()
    root.destroy = real_destroy
    assert not os.path.isdir(prof), "登录状态目录没被清掉"
    assert app.browser.page is None
    print("OK 9 退出清空登录状态：browser_profile 已删除")

    # 10) 崩溃/异常退出也要收掉浏览器窗口：main() 里必须挂了清理钩子
    src = inspect.getsource(m.main)
    assert "atexit.register" in src and "_shutdown_browser" in src, src
    assert "finally" in src, src
    print("OK 10 main() 注册了 atexit + finally 双保险")

    app.browser.stop()
    root.destroy()
    print("\nOK 界面流程全部通过")


if __name__ == "__main__":
    main()
