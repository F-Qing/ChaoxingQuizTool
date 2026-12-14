# -*- coding: utf-8 -*-
"""答案解析回归测试：python tests/test_answer_normalization.py

fixture 里的脏数据是从线上导出的 TXT 反推还原的：
  · 我的答案被整串选项污染（选项容器带 colorDeep）
  · “C；Cascading Style Sheets;” 这种字母 + 选项原文混排
"""
import io
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from chaoxing_extractor_simple import extract_questions  # noqa

FIXTURE = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                       "fixture_answers.html")

# (题干关键词, 期望题型, 期望我的答案, 期望正确答案, 期望选项数)
EXPECTED = [
    ("定义样式表的正确格式", "单选题", "B", "C", 4),
    ("CSS是", "单选题", "C", "C", 4),
    ("块级元素", "多选题", "AC", "ACD", 4),
    ("padding", "判断题", "", "A", 2),        # 页面上的“对”→ 标准写法 A
    ("中文全称", "填空题", "", "层叠样式表", 0),
    ("表示内嵌样式的元素", "单选题", "", "", 3),
    ("HTML 的中文全称", "填空题", "", "超文本标记语言；HTML", 0),   # 两个空 → 中文分号
    ("三个优点", "未知题型", "", "便于样式复用；结构与表现分离；便于批量修改", 0),
    # “正确答案：/ 第一空：xxx 第二空：yyy”三种排版都要能读出来，
    # 并按空号排好、用中文分号连接（此前这种页面读不到答案）
    ("继承父类", "填空题", "", "extends；implements", 0),   # 标签 + 普通节点
    ("HTTP 默认端口", "填空题", "", "80；443", 0),           # 同一色块内 <br> 换行
    ("英文缩写", "填空题", "", "HTTP；HTTPS", 0),            # 每空一个色块
    ("OSI 参考模型", "填空题", "", "七；四", 0),             # 答案和空标签同一行
]


def main():
    with open(FIXTURE, encoding="utf-8") as f:
        questions = extract_questions(f.read())

    print("解析到 %d 题\n" % len(questions))
    for q in questions:
        print("[%s] %s" % (q["type"], q["stem"]))
        for o in q["options"]:
            print("     " + o)
        print("     我的答案=%r 正确答案=%r" % (q["my_answer"], q["correct"]))

    assert len(questions) == len(EXPECTED), \
        "题数不符：%d != %d" % (len(questions), len(EXPECTED))
    fails = []
    for q, (kw, etype, emy, eright, eopts) in zip(questions, EXPECTED):
        tag = "【%s】" % kw
        if kw not in q["stem"]:
            fails.append("%s 题干不匹配：%r" % (tag, q["stem"]))
            continue
        if q["type"] != etype:
            fails.append("%s 题型 %r != %r" % (tag, q["type"], etype))
        if q["my_answer"] != emy:
            fails.append("%s 我的答案 %r != %r" % (tag, q["my_answer"], emy))
        if q["correct"] != eright:
            fails.append("%s 正确答案 %r != %r" % (tag, q["correct"], eright))
        if len(q["options"]) != eopts:
            fails.append("%s 选项数 %d != %d"
                         % (tag, len(q["options"]), eopts))
        # 归一后不该再出现混排
        if etype in ("单选题", "多选题") and q["correct"]:
            assert set(q["correct"]) <= set("ABCDEFGH"), \
                "%s 选择题答案含非字母内容：%r" % (tag, q["correct"])

    print()
    if fails:
        for line in fails:
            print("FAIL " + line)
        sys.exit(1)
    print("OK 全部 %d 题断言通过" % len(questions))


if __name__ == "__main__":
    main()
