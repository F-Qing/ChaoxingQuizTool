# -*- coding: utf-8 -*-
"""打包后的依赖自检（只在排查“exe 双击没反应/浏览器模式报错”时用）：
    python -m PyInstaller -F -c -n FrozenProbe --distpath probe_out tests/frozen_probe.py
    probe_out\\FrozenProbe.exe
"""
import sys
import traceback


def check(label, fn):
    try:
        print("%-14s OK   %s" % (label, fn()))
    except Exception:
        print("%-14s FAIL" % label)
        traceback.print_exc()


def main():
    print("python:", sys.version.replace("\n", " "))
    print("frozen:", getattr(sys, "frozen", False))
    check("requests", lambda: __import__("requests").__version__)
    check("DrissionPage",
          lambda: __import__("DrissionPage").__version__)
    check("CDP options", lambda: (
        __import__("DrissionPage", fromlist=["ChromiumOptions"])
        .ChromiumOptions().set_local_port(9999) and "ok"))
    check("tldextract", lambda: __import__("tldextract").__version__)
    check("tldextract数据", lambda: __import__("tldextract").TLDExtract(
        suffix_list_urls=())("https://mooc2-ans.chaoxing.com/x").registered_domain)

    def tk_probe():
        import tkinter as tk
        root = tk.Tk()
        root.withdraw()
        root.update()
        root.destroy()
        return "窗口可创建"
    check("tkinter", tk_probe)


if __name__ == "__main__":
    main()
