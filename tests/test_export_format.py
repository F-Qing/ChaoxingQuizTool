# -*- coding: utf-8 -*-
"""标准题库格式校验：python tests/test_export_format.py

规则来源（用户给的规范）：
  【第 N 题】题型：单选题|多选题|判断题|填空题|简答题
  题目：…
  选项：
    A. …
  正确答案：…
并且：只调整结构、不改原文、不编造答案、不增删题目；
      页面上读不到答案时“正确答案：”后面直接留空（不写任何占位文字）。
"""
import io
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

import chaoxing_extractor_simple as m  # noqa

HERE = os.path.dirname(os.path.abspath(__file__))
FIXTURE = os.path.join(HERE, "fixture_answers.html")
FIVE_TYPES = ("单选题", "多选题", "判断题", "填空题", "简答题")
_BLOCK_RE = re.compile(r"^【第 (\d+) 题】题型：(.+)$")
_OPT_RE = re.compile(r"^([A-Z])\. (.+)$")

with io.open(FIXTURE, encoding="utf-8") as f:
    RAW = f.read()
PAGE_TEXT = re.sub(r"\s+", "", re.sub(r"<[^>]+>", "", RAW))
questions = m.extract_questions(RAW)
exported = m.build_export_text(questions)


def check(cond, msg):
    if not cond:
        print("FAIL " + msg)
        sys.exit(1)


# ---------- 1) 题数不增删（fixture 里 12 个 questionLi） ----------
count_in_html = len(re.findall(r'class="questionLi"', RAW))
check(count_in_html == 12, "fixture 容器数变了：%d" % count_in_html)
check(len(questions) == count_in_html,
      "解析题数 %d != 页面题目数 %d" % (len(questions), count_in_html))
blocks = [b for b in exported.strip().split("\n\n") if b.strip()]
check(len(blocks) == len(questions),
      "导出块数 %d != 题数 %d" % (len(blocks), len(questions)))
print("OK 1 题数一致：页面 %d / 解析 %d / 导出 %d"
      % (count_in_html, len(questions), len(blocks)))

# ---------- 2) 逐块结构与编号 ----------
parsed_back = []
for i, block in enumerate(blocks, 1):
    lines = block.split("\n")
    mt = _BLOCK_RE.match(lines[0])
    check(mt, "第 %d 块不是以【第 N 题】题型：开头：%r" % (i, lines[0]))
    check(int(mt.group(1)) == i, "编号不连续：期望 %d 实际 %s" % (i, mt.group(1)))
    qtype = mt.group(2)
    check(qtype in FIVE_TYPES or qtype == "未知题型", "题型不合规：%r" % qtype)
    check(lines[1].startswith("题目："), "第 %d 题第二行不是题目：%r" % (i, lines[1]))
    body = lines[2:]
    opts = []
    if body and body[0] == "选项：":
        body = body[1:]
        while body and body[0].startswith("  "):
            opts.append(body.pop(0))
    tail = body
    check(len(tail) == 1 and tail[0].startswith("正确答案："),
          "第 %d 题结尾行不对：%r" % (i, tail))
    # 选项行：字母从 A 连续
    contents = []
    for j, ln in enumerate(opts):
        mo = _OPT_RE.match(ln.strip())
        check(mo, "选项行格式不对：%r" % ln)
        check(mo.group(1) == chr(ord("A") + j),
              "选项字母不连续：%r" % ln)
        check(ln.startswith("  "), "选项行要有两个空格缩进：%r" % ln)
        contents.append(mo.group(2))
    if qtype == "判断题":
        check(contents == ["正确", "错误"],
              "判断题选项必须写成 A. 正确 / B. 错误，实际 %r" % contents)
    check(tail[0].startswith("正确答案："),
          "第 %d 题正确答案行不以“正确答案：”开头" % i)
    answer = tail[0][len("正确答案："):]
    if qtype == "单选题":
        check(re.fullmatch(r"[A-H]", answer) or answer == m._NO_ANSWER_TEXT,
              "单选题答案要是单个字母：%r" % answer)
    elif qtype == "多选题":
        check(re.fullmatch(r"[A-H]{2,}", answer) or answer == m._NO_ANSWER_TEXT,
              "多选题答案要字母连写：%r" % answer)
        check(not answer or (list(answer) == sorted(answer)
                             and len(set(answer)) == len(answer)),
              "多选题字母要升序不重复：%r" % answer)
    elif qtype == "判断题":
        check(answer in ("A", "B") or answer == m._NO_ANSWER_TEXT,
              "判断题答案要写成 A/B：%r" % answer)
    elif qtype == "填空题":
        # 留空（无答案）或正常的多空答案（用「；」分隔）都可以，不能是半拉子写法
        check(answer == m._NO_ANSWER_TEXT or bool(answer.strip()),
              "填空题答案既不是留空也不是有效答案：%r" % answer)
    parsed_back.append({"type": qtype, "stem": lines[1][len("题目："):],
                        "options": contents, "correct": answer})
print("OK 2 %d 道题结构、编号、选项字母、答案写法全部合规" % len(blocks))

# ---------- 3) 没答案的题不编造：正确答案行直接留空 ----------
no_answer = [b["correct"] for b in parsed_back if not b["correct"]]
blank_in_source = [q for q in questions if not q["correct"]]
check(len(no_answer) == len(blank_in_source),
      "无答案的题数对不上：%d vs %d" % (len(no_answer), len(blank_in_source)))
check(all(b["correct"] == m._NO_ANSWER_TEXT for b in parsed_back
          if not b["correct"]),
      "无答案的题没有留空（出现了占位文字）")
check("（页面无答案）" not in exported, "导出里还有“（页面无答案）”占位文字")
print("OK 3 %d 道页面无答案的题“正确答案：”后面直接留空，没有编造、没有占位文字"
      % len(no_answer))

# ---------- 4) 原文文字没被改动 ----------
for src, out in zip(questions, parsed_back):
    check(re.sub(r"\s+", "", src["stem"]) == re.sub(r"\s+", "", out["stem"]),
          "题干被改动：%r -> %r" % (src["stem"], out["stem"]))
    check(re.sub(r"\s+", "", src["stem"]) in PAGE_TEXT,
          "题干在页面原文里找不到：%r" % src["stem"])
    if src["type"] not in ("判断题", "未知题型"):
        check(len(src["options"]) == len(out["options"]),
              "选项数被改动：%d -> %d" % (len(src["options"]), len(out["options"])))
        for raw_opt, exp_opt in zip(src["options"], out["options"]):
            body = re.sub(r"^\s*[A-HＡ-Ｈ]\s*[.．、)）]\s*", "", raw_opt)
            check(re.sub(r"\s+", "", body) == re.sub(r"\s+", "", exp_opt),
                  "选项文字被改动：%r -> %r" % (raw_opt, exp_opt))
    if src["type"] in ("填空题", "简答题", "未知题型") and src["correct"]:
        for part in src["correct"].split("；"):
            check(re.sub(r"\s+", "", part) in PAGE_TEXT,
                  "答案文字在原文里找不到（疑似编造）：%r" % part)
print("OK 4 题干/选项/答案文字都等于页面原文，只动了结构")

# ---------- 5) 导出文本能被机器重新解析（往返一致） ----------
for src, out in zip(questions, parsed_back):
    check(src["type"] == out["type"], "题型往返不一致")
    if src["type"] == "判断题":
        check(out["options"] == ["正确", "错误"], "判断题选项往返不一致")
    elif src["type"] != "未知题型":
        check(len(src["options"]) == len(out["options"]), "选项数往返不一致")
print("OK 5 导出文本往返解析一致（第 6 题这种无答案的题也保持空）")

# ---------- 6) 多空填空题用中文分号 ----------
two_blank = [b for b in parsed_back
             if "HTML 的中文全称" in b["stem"]]
check(len(two_blank) == 1, "两个空的填空题没解析出来")
check(two_blank[0]["correct"] == "超文本标记语言；HTML",
      "填空题多空中必须用中文分号分隔：%r" % two_blank[0]["correct"])
print("OK 6 两个空的填空题 → %s" % two_blank[0]["correct"])

print("\n" + exported)
print("OK 标准题库格式全部通过")
