# -*- coding: utf-8 -*-
"""用真实导出结果回归校验答案归一化：
    python tests/test_real_export_sample.py

数据源是 1.8.0 目录里线上导出的 TXT（50 题，其中 40 题答案是
“字母；选项原文;” 污染写法）。做法：把 TXT 反解析成
题目结构（保留原始脏答案），重新过一遍归一化函数，
校验：
  1) 单选/多选的答案归一后只剩字母；
  2) 凡原答案开头就是孤立字母的（46/50 题），字母必须与之一致；
  3) 判断题/填空题答案文字不受影响。
"""
import io
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from chaoxing_extractor_simple import (_normalize_answer,  # noqa
                                       _tidy_answer)

SAMPLE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                      "1.8.0", "学习通题库_20260918_190300.txt")

_Q_RE = re.compile(r"【第 (\d+) 题】题型：(\S+)")


def load_questions(path):
    """把导出的 TXT 还原成 [{type, options, my_answer, correct}]"""
    with open(path, encoding="utf-8-sig") as f:
        lines = f.read().split("\n")
    out, cur, field = [], None, ""
    for ln in lines:
        m = _Q_RE.match(ln.strip())
        if m:
            cur = {"no": int(m.group(1)), "type": m.group(2),
                   "options": [], "my_answer": "", "correct": ""}
            out.append(cur)
            field = ""
            continue
        if cur is None:
            continue
        s = ln.strip()
        if s.startswith("选项："):
            field = "options"
        elif s.startswith("我的答案："):
            cur["my_answer"] = s.split("：", 1)[1].strip()
            field = ""
        elif s.startswith("正确答案："):
            cur["correct"] = s.split("：", 1)[1].strip()
            field = ""
        elif field == "options" and re.match(r"^[A-HＡ-Ｈ]\s*[.．、]", s):
            cur["options"].append(s)
    return out


def leading_letter(text):
    """原答案开头就是孤立字母（“C；xxx;”）时返回该字母，否则 None"""
    m = re.match(r"^([A-H])\s*(?:[；;，,、.．]|$)", text or "")
    return m.group(1) if m else None


def main():
    if not os.path.isfile(SAMPLE):
        print("跳过：找不到样本 %s" % SAMPLE)
        sys.exit(0)
    questions = load_questions(SAMPLE)
    assert questions, "样本没解析出题目"

    checked = 0
    exact = 0
    judge_checked = 0
    fails = []
    judge_want = {"对": "A", "正确": "A", "错": "B", "错误": "B"}
    for q in questions:
        choice = q["type"] in ("单选题", "多选题")
        for field in ("my_answer", "correct"):
            raw = q[field]
            got = _normalize_answer(raw, q["options"], q["type"])
            if q["type"] == "判断题":
                want = judge_want.get(_tidy_answer(raw))
                if want:
                    judge_checked += 1
                    if got != want:
                        fails.append("第%s题[判断题] %s 应归一成 %s，实际 %r"
                                     % (q["no"], field, want, got))
                continue
            if not choice:
                if got != raw.rstrip(";；").rstrip():
                    fails.append("第%s题[%s] %s 被改动: %r -> %r"
                                 % (q["no"], q["type"], field, raw, got))
                continue
            checked += 1
            if not re.fullmatch(r"[A-H]+", got):
                fails.append("第%s题[%s] %s 仍含非字母: %r -> %r"
                             % (q["no"], q["type"], field, raw, got))
                continue
            want = leading_letter(raw)
            if want:
                exact += 1
                if set(got) != {want}:
                    fails.append("第%s题[%s] %s 字母不符: %r -> %r (期望 %s)"
                                 % (q["no"], q["type"], field, raw, got, want))

    print("样本共 %d 题；选择题答案字段 %d 个已归一，其中 %d 个与原答案首字母逐一对上；"
          "判断题 %d 个已归一成 A/B"
          % (len(questions), checked, exact, judge_checked))
    print("样例（归一前 → 归一后）：")
    for q in questions[:2] + questions[-1:]:
        print("  第%s题[%s] %r -> %r" % (q["no"], q["type"],
                                        q["correct"],
                                        _normalize_answer(
                                            q["correct"], q["options"],
                                            q["type"])))
    if fails:
        print()
        for line in fails:
            print("FAIL " + line)
        sys.exit(1)
    print("OK 真实样本全部通过")


if __name__ == "__main__":
    main()
