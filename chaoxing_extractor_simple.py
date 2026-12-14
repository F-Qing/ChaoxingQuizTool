# -*- coding: utf-8 -*-
"""
=====================================================================
 学习通题库提取器 · 小白版（一键向导式 GUI）
=====================================================================
面向完全不懂编程的用户设计：
  · 点“🌐 启动专用浏览器” → 在弹出的窗口里登录学习通、打开题目页面
  · 回到工具点“一键提取”：网址、Cookie、页面内容全部由程序自动读取
    （用户不需要按 F12，也不需要复制 Cookie —— 浏览器装了什么插件都不影响）
  · 只有一个大按钮 + 内置图文教程 + 出错大白话提示
  · 备用通道：浏览器启动不了时（没有 Edge / 被杀软拦），
    展开“手动模式”照旧粘贴网址和 Cookie

★ 已答过题、还没答过题的页面都能直接使用，导出为标准题库格式：
    【第 N 题】题型：单选题 / 题目：… / 选项：A. …（判断题固定 A. 正确 B. 错误）
                    / 正确答案：C（选择=字母，判断=A/B，填空=多空用「；」分隔）
  · 已作答 / 查看解析页 → 有正确答案；AI 补答的标注“（AI 补答）”
  · 未作答答题页       → 答案行留空（只写“正确答案：”），绝不编造
★ 浏览器里开着好几个页面也没关系：程序会把每个页面（含页面里内嵌的
  子页面）都试一遍，哪个页面有题就提取哪个，并告诉你提取自哪个网址。
★ 内置 AI 补答案（③ 区填 DeepSeek/OpenAI 兼容的 API Key）：
  · 想一步到位：提取前勾选“🤖 提取完成后自动用 AI 补答案”，
    点“一键提取题库”→ 提取完成自动补答案并保存（需先填好 API Key）
  · 也可以照旧：提取完再点 ③ 的“🤖 用 AI 一键补答案”，效果一样
  · 默认只补没有答案的题；也可取消勾选，让 AI 把全部题目重新作答一遍
  · AI 给出的答案在导出的 TXT 里标注“（AI 补答）”

运行：python chaoxing_extractor_simple.py
依赖：pip install "requests==2.34.2" "DrissionPage==4.1.1.4"
      （requests 必需；DrissionPage 只有“浏览器模式”需要，
        没装也能用手动模式）

打包为单文件 exe（无控制台窗口）：
  python -m PyInstaller -F -w -n ChaoxingQuizTool --noconfirm
      --exclude-module cryptography --collect-all DrissionPage
      --collect-data tldextract chaoxing_extractor_simple.py
  （也可以直接双击同目录下的「一键打包exe.bat」）
=====================================================================
"""

import os
import re
import sys
import json
import time
import queue
import atexit
import socket
import shutil
import threading
import tempfile
import tkinter as tk
from tkinter import ttk, scrolledtext, filedialog, messagebox
from html.parser import HTMLParser
from collections import Counter
from datetime import datetime
from urllib.parse import urlparse

try:
    import requests
except ImportError:
    requests = None

LOGIN_URL = "https://i.chaoxing.com"
VERSION = "1.9.4"  # 版本号：每次发布新功能或修复后 +1，用户可在窗口标题看到

# ---------------------------------------------------------------------
# 1. 轻量 HTML 树（纯标准库）
# ---------------------------------------------------------------------
_VOID_TAGS = {
    "br", "img", "input", "hr", "meta", "link", "area", "base",
    "col", "embed", "source", "track", "wbr",
}

TYPE_RULES = [
    ("单项选择题", "单选题"), ("单选题", "单选题"), ("单选", "单选题"),
    ("多项选择题", "多选题"), ("多选题", "多选题"), ("多选", "多选题"),
    ("判断题", "判断题"), ("判断", "判断题"),
    ("填空题", "填空题"), ("填空", "填空题"),
    ("简答题", "简答题"), ("简答", "简答题"),
    ("名词解释", "名词解释"),
    ("论述题", "论述题"), ("论述", "论述题"),
    ("计算题", "计算题"), ("计算", "计算题"),
    ("案例分析题", "案例分析题"), ("案例分析", "案例分析题"),
    ("分析题", "简答题"),
]
_TYPE_STEM_RE = re.compile(
    r"[【\[]?\s*(单项选择题|单选题|多项选择题|多选题|判断题|填空题|简答题|"
    r"名词解释|论述题|计算题|案例分析题|单选|多选|判断|填空|简答|论述|"
    r"计算|案例分析)[】\]]?\s*"
)
_SCORE_RE = re.compile(r"[（(]\s*\d+(?:\.\d+)?\s*分\s*[)）]")
_SCORE_PARA_RE = re.compile(r"[（(][^（）()]{0,60}?\s*分\s*[)）]")
_TYPE_PARA_RE = re.compile(
    r"[（(][^（）()]{0,60}?(?:单选|多选|判断|填空|简答|名词解释|论述|计算|"
    r"案例分析|单项选择|多项选择)[^（）()]{0,60}?[)）]")
_NUM_RE = re.compile(r"^\s*\d+[\.、．]?\s*")
_ANSWER_PREFIX_RE = re.compile(r"^[^：:]{0,12}[：:]\s*(.*)$", re.S)
_SPACE_RE = re.compile(r"[ \t\r\f\v]+")
_BLANK_LINE_RE = re.compile(r"\n\s*\n+")
_ANSWER_CLASS_TOKENS = {"colordeep", "colorgreen", "mark_letter", "answer", "right"}
_BLOCK_TAGS = {"div", "p", "li", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6",
               "dl", "dt", "dd", "tr", "br", "section", "blockquote", "table", "pre"}


class _Node:
    __slots__ = ("tag", "attrs", "children", "text")

    def __init__(self, tag, attrs):
        self.tag = tag
        self.attrs = attrs or {}
        self.children = []
        self.text = ""

    def has_class(self, token):
        cls = (self.attrs.get("class") or "").lower()
        return token.lower() in cls.split()

    def is_answer_node(self):
        cls = (self.attrs.get("class") or "").lower()
        return bool(_ANSWER_CLASS_TOKENS & set(cls.split()))

    def find_all(self, class_token=None, tag=None):
        out = []
        for node in self._walk():
            if class_token and not node.has_class(class_token):
                continue
            if tag and node.tag != tag:
                continue
            out.append(node)
        return out

    def _walk(self):
        yield self
        for child in self.children:
            yield from child._walk()

    def get_text(self):
        buf = self.text
        for child in self.children:
            buf += child.get_text()
        return _SPACE_RE.sub(" ", buf).strip()

    def get_text_excluding(self):
        buf = self.text
        for child in self.children:
            if child.is_answer_node():
                continue
            buf += child.get_text_excluding()
        return _SPACE_RE.sub(" ", buf).strip()

    def get_text_br(self, exclude_answers=False):
        """保留换行的文本：块级元素(p/div/li/br…)之间自动换行，
        用于按行识别 “A. xxx / A、xxx” 形式的选项。
        只排除“子孙答案节点”——节点自身带 colorDeep 等修饰类不算答案"""
        buf = _SPACE_RE.sub(" ", self.text)
        for child in self.children:
            if exclude_answers and child.is_answer_node():
                continue
            sub = child.get_text_br(exclude_answers)
            if sub:
                if child.tag in _BLOCK_TAGS:
                    buf += "\n" + sub
                else:
                    buf += sub
        return buf


class _TreeBuilder(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = _Node("root", {})
        self.stack = [self.root]
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self._skip += 1
            return
        if tag in _VOID_TAGS:
            # <br> 不生成节点，直接在当前位置插入换行（get_text_br 靠它分行）
            if tag == "br":
                self.stack[-1].text += "\n"
            return
        attrs = {k.lower(): (v or "") for k, v in attrs}
        node = _Node(tag, attrs)
        self.stack[-1].children.append(node)
        self.stack.append(node)

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self._skip = max(0, self._skip - 1)
            return
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                break

    def handle_data(self, data):
        if self._skip:
            return
        self.stack[-1].text += data


def parse_html(html):
    builder = _TreeBuilder()
    try:
        builder.feed(html or "")
        builder.close()
    except Exception:
        pass
    return builder.root


# ---------------------------------------------------------------------
# 2. 解析题目
#    兼容两种页面：
#      · 已作答 / 查看解析页：题目 + 我的答案(.colorDeep) + 正确答案(.colorGreen)
#      · 未作答答题页：只有 题干 + 选项，一样能直接导出
#    题目容器依次尝试：.questionLi → .mark_item → .TiMu
#    题干依次尝试：.mark_name / .Zy_TItle / …
#    选项依次尝试：.mark_letter li / .Zy_ulTop li → 任意 ul li → 文本行兜底
# ---------------------------------------------------------------------
_CONTAINER_PREFIXES = ("questionli", "mark_item", "timu")
_HEADING_TOKENS = {"mark_name", "zy_title", "mark_title", "timu_title"}
_OPTION_PREFIXES = ("mark_letter", "zy_ul", "opt_", "options")


def _cls_tokens(node):
    return (node.attrs.get("class") or "").lower().split()


def _has_prefix(node, prefixes):
    return any(t.startswith(p) for t in _cls_tokens(node) for p in prefixes)


def _detect_type(text):
    for kw, name in TYPE_RULES:
        if kw in text:
            return name
    return "未知题型"


def _clean_stem(text, qtype):
    text = (text or "").replace("\xa0", " ").replace("\r", " ")
    # 先整段去掉“（题型…, x分）/（5分）/（单选题）”这类标注（含全角括号）
    text = _TYPE_PARA_RE.sub("", text)
    text = _SCORE_PARA_RE.sub("", text)
    text = _SPACE_RE.sub(" ", text)
    if qtype != "未知题型":
        text = _TYPE_STEM_RE.sub("", text, count=1)
    text = _SCORE_RE.sub("", text)
    text = _NUM_RE.sub("", text)
    return text.strip(" \t\r\n：:、.．。；;，,（）()【】[]")


_MY_ANSWER_LABEL_RE = re.compile(
    r"(?:我的答案|我的作答|我的回答|你的选择|你已选择)\s*[:：]\s*([^\n]{0,300})",
    re.S)
_RIGHT_ANSWER_LABEL_RE = re.compile(
    r"(?:正确答案|参考答案|正确选项|正确答案解析)\s*[:：]\s*([^\n]{0,300})",
    re.S)

# 填空题的答案常被排成“正确答案：/ 第一空：xxx  第二空：yyy”，
# 标签和答案可能分散在不同节点里，而且不一定带 colorGreen 类。
_RIGHT_ANSWER_SECTION_RE = re.compile(
    r"(?:【\s*(?:正确答案|参考答案)\s*】|"
    r"(?:正确答案|参考答案|正确选项)\s*[：:])")
_ANSWER_SECTION_END_RE = re.compile(
    r"^\s*(?:【\s*(?:答案|试题)?解析\s*】|"
    r"(?:答案|试题)?解析\s*[：:]|"
    r"我的答案\s*[：:]|我的作答\s*[：:])", re.M)
_BLANK_LABEL_RE = re.compile(
    r"第\s*([0-9]+|[一二三四五六七八九十两〇零]+)\s*空\s*[：:]")
_BLANK_NUMERALS = {"〇": 0, "零": 0, "一": 1, "二": 2, "两": 2, "三": 3,
                   "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}

_FW_LETTERS = str.maketrans("ＡＢＣＤＥＦＧＨａｂｃｄｅｆｇｈ",
                            "ABCDEFGHabcdefgh")


def _answer_from_node(node):
    """取答案色块节点文本，剥掉前置的“我的答案：/正确答案：”标签"""
    text = re.sub(r"\s+", " ", node.get_text()).strip()
    if not text:
        return ""
    m = _ANSWER_PREFIX_RE.match(text)
    return (m.group(1) if m else text).strip()


def _merge_answer(parts):
    """多个答案片段合并：多选若每个片段都是单个选项字母则拼成 ABC，
    否则用中文分号连接（保留原文）"""
    parts = [p for p in parts if p]
    if not parts:
        return ""
    if len(parts) == 1:
        return parts[0]
    pure = []
    ok = True
    for p in parts:
        t = p.translate(_FW_LETTERS).strip()
        m = re.fullmatch(r"[A-H]\s*[.．、]?", t)
        if m:
            pure.append(t[:1])
        else:
            ok = False
            break
    if ok:
        return "".join(pure)
    return "；".join(parts)


def _strip_options_blob(text, options):
    """有些页面把整组选项的文本也包进答案色块节点里，
    导致“我的答案/正确答案”以整串选项开头（A. xxB. yyC. zz…）。
    把这一截剥掉（忽略空白、兼容全角字母），只留真正的答案部分。"""
    if not text or not options:
        return text
    blob = "".join(options)
    if not blob:
        return text
    t_len, b_len = len(text), len(blob)
    i = j = 0
    while True:
        while j < b_len and blob[j].isspace():
            j += 1
        if j >= b_len:
            break
        while i < t_len and text[i].isspace():
            i += 1
        if i >= t_len:
            return text
        if text[i].translate(_FW_LETTERS) != blob[j].translate(_FW_LETTERS):
            return text
        i += 1
        j += 1
    return text[i:].lstrip(" \t\r\n；;，,、")


_CHOICE_TYPES = ("单选题", "多选题")


def _tidy_answer(text):
    """去掉答案结尾多余的分隔符（页面色块里常带一个半角分号）"""
    return re.sub(r"[；;，,、.\s]+$", "", (text or "").strip()).strip()


def _norm_opt_text(text):
    return re.sub(r"\s+", "", text or "").lower()


def _opt_letter_map(options):
    """{选项内容 : 选项字母}，用来把答案文字反查回字母"""
    out = {}
    for opt in options or []:
        m = re.match(r"^\s*([A-H])\s*[.．、]\s*(.+)$",
                     (opt or "").translate(_FW_LETTERS))
        if m:
            out.setdefault(_norm_opt_text(m.group(2)), m.group(1))
    return out


_JUDGE_TRUE = {"对", "正确", "是", "√", "✓", "T", "TRUE", "YES", "Y", "A"}
_JUDGE_FALSE = {"错", "不对", "错误", "否", "×", "✗", "F", "FALSE", "NO", "N", "B"}


def _normalize_judge_answer(text):
    """判断题答案统一成 A（正确）/ B（错误）；认不出来就原样返回"""
    t = _tidy_answer(text).translate(_FW_LETTERS).upper()
    if t in _JUDGE_TRUE:
        return "A"
    if t in _JUDGE_FALSE:
        return "B"
    return _tidy_answer(text)


def _normalize_answer(text, options, qtype):
    if qtype == "判断题":
        return _normalize_judge_answer(text)
    return _normalize_choice_answer(text, options, qtype)


def _normalize_choice_answer(text, options, qtype):
    """单选/多选的答案归一成纯字母（如 C / ACD）。
    页面色块里的“我的答案”常常是 字母 + 选项原文 +（有时）整组选项混在一起，
    这里只采信能对上选项的片段；一个都对不上就原样返回，绝不硬猜。"""
    text = _tidy_answer(text)
    if not text or qtype not in _CHOICE_TYPES or not options:
        return text
    letter_of = _opt_letter_map(options)
    t = text.translate(_FW_LETTERS)
    letters = []
    for part in re.split(r"[；;，,、\n]+", t):
        part = part.strip()
        if not part:
            continue
        if re.fullmatch(r"[A-H]", part):
            letter = part
        else:
            m = re.match(r"^([A-H])\s*[.．、]\s*(.+)$", part)
            if m:
                # 字母和内容不一致时以内容为准（页面偶有错位）
                letter = letter_of.get(_norm_opt_text(m.group(2)), m.group(1))
            else:
                letter = letter_of.get(_norm_opt_text(part), "")
        if letter and letter not in letters:
            letters.append(letter)
    if not letters:
        hits = list(dict.fromkeys(
            re.findall(r"(?<![A-Za-z0-9])([A-H])(?![A-Za-z0-9])", t)))
        letters = hits if len(hits) == 1 else []
    return "".join(sorted(letters)) if letters else text


def _blank_ordinal(raw):
    """“一”/“十二”/“2” → 空序号；认不出返回 None"""
    raw = (raw or "").strip()
    if raw.isdigit():
        return int(raw)
    if not raw:
        return None
    total = section = 0
    for ch in raw:
        if ch == "十":
            total += (section or 1) * 10
            section = 0
        elif ch in _BLANK_NUMERALS:
            section = _BLANK_NUMERALS[ch]
        else:
            return None
    return total + section if (total or section) else None


def _fill_answers_in_text(text):
    """按“第N空：…”抽出答案，返回按空号排好序的 [(序号, 答案)]；
    文本里没有这种标签就返回 []，让调用方保持原文不动"""
    text = text or ""
    marks = list(_BLANK_LABEL_RE.finditer(text))
    if not marks:
        return []
    pairs = []
    for i, m in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(text)
        value = re.sub(r"\s+", " ", text[m.end():end]).strip()
        value = value.strip(" \t\r\n；;，,、")
        if value:
            pairs.append((_blank_ordinal(m.group(1)), value))
    pairs.sort(key=lambda kv: (kv[0] is None, kv[0] or 0))
    return pairs


def _normalize_fill_text(text):
    """多空填空答案统一成「答案1；答案2」，去掉“第一空：”这类标签"""
    text = _tidy_answer(text)
    pairs = _fill_answers_in_text(text)
    if pairs:
        return "；".join(value for _, value in pairs)
    return text


def _extract_answers(container):
    """提取“我的答案 / 正确答案”，兼容多种页面写法：
      1) 经典色块：.colorDeep（我的）/ .colorGreen（正确）
      2) 文字标签：我的答案：xxx / 正确答案：xxx（色块没抓到时兜底）
      两者都没有 → 未作答页面，返回空
    """
    my_parts, right_parts = [], []
    for node in container.find_all():
        toks = _cls_tokens(node)
        is_deep = any(t.startswith("colordeep") for t in toks)
        is_green = any(t.startswith("colorgreen") for t in toks)
        if not (is_deep or is_green):
            continue
        # 题干 h3 常用 “mark_name colorDeep” 修饰，不是答案，跳过
        if set(toks) & _HEADING_TOKENS:
            continue
        if is_deep:
            text = _answer_from_node(node)
            if text:
                my_parts.append(text)
        elif is_green:
            text = _answer_from_node(node)
            if text:
                right_parts.append(text)

    my_answer = _merge_answer(my_parts)
    correct = _merge_answer(right_parts)

    # 文字标签兜底（解析页常见：色块名不固定时按标签文字抓）。
    # 逐行匹配，避免把同一行后面的“正确答案：…”吞进“我的答案”。
    if not my_answer or not correct:
        for ln in container.get_text_br().split("\n"):
            ln = ln.strip()
            if not my_answer:
                m = _MY_ANSWER_LABEL_RE.search(ln)
                if m and m.group(1).strip():
                    my_answer = m.group(1).strip()
            if not correct:
                m = _RIGHT_ANSWER_LABEL_RE.search(ln)
                if m and m.group(1).strip():
                    correct = m.group(1).strip()
    return my_answer, correct


def _extract_fill_answer(container):
    """填空题专用：抓“正确答案：”后面的“第N空：…”答案。
    学习通解析页常把答案写成
        正确答案：
        第一空：xxx  第二空：yyy
    标签和答案可能分散在不同节点、也可能没有 colorGreen 类，所以先按整块
    文本定位“正确答案：”，再到它后面找“第N空：”；标签都找不到时只信
    colorGreen 色块，绝不把“我的答案”当成正确答案。"""
    text = container.get_text_br()
    label = None
    for m in _RIGHT_ANSWER_SECTION_RE.finditer(text):
        label = m
    pairs = []
    if label is not None:
        seg = text[label.end():]
        cut = _ANSWER_SECTION_END_RE.search(seg)
        if cut:
            seg = seg[:cut.start()]
        pairs = _fill_answers_in_text(seg)
    if not pairs:
        # 没有“正确答案：”标签：只取 colorGreen 色块（取最外层，避免嵌套重复）
        colored = []
        for node in container.find_all():
            toks = _cls_tokens(node)
            if not any(t.startswith("colorgreen") for t in toks):
                continue
            if set(toks) & _HEADING_TOKENS:
                continue
            node_text = node.get_text_br()
            if not node_text or any(node_text in old for old in colored):
                continue
            colored = [old for old in colored if old not in node_text]
            colored.append(node_text)
        pairs = _fill_answers_in_text("\n".join(colored))
    return "；".join(value for _, value in pairs) if pairs else ""


def _find_heading_node(container):
    """题干节点：.mark_name / .Zy_TItle 这类标题元素；找不到返回 None"""
    for node in container.find_all():
        if any(t in _HEADING_TOKENS for t in _cls_tokens(node)):
            if node.get_text():
                return node
    return None


_OPTION_LINE_RE = re.compile(r"^\s*([A-HＡ-Ｈ])\s*[.．、]\s*(.+?)\s*$")


def _split_stem_and_options(lines):
    """把带换行的文本按行拆成 (题干行, 选项行)。
    从第一行“A. xxx / A、xxx”开始的内容都算选项，题干到它为止"""
    stem_lines, opts, seen = [], [], set()
    in_opts = False
    for raw in lines:
        ln = _SPACE_RE.sub(" ", raw).strip()
        if not ln:
            continue
        if (_RIGHT_ANSWER_SECTION_RE.match(ln)
                or _ANSWER_SECTION_END_RE.match(ln)
                or _BLANK_LABEL_RE.match(ln)):
            # 答案区（正确答案 / 第N空 / 解析）之后的内容不算题干
            break
        m = _OPTION_LINE_RE.match(ln)
        if m:
            text = "%s. %s" % (m.group(1).translate(_FW_LETTERS),
                               m.group(2).strip())
            in_opts = True
            if text not in seen:
                seen.add(text)
                opts.append(text)
            continue
        if in_opts:
            # 选项之后的内容（我的答案/解析等）不再当作题干
            continue
        stem_lines.append(ln)
    return stem_lines, opts


_OPTION_ROW_TOKENS = ("answerbg", "answeroption", "answer_option", "answerrow")


def _reconstruct_option_row(row):
    """把选项行拼成 “A. 内容”：行内通常是一个字母节点 + 内容节点"""
    lines = [ln.strip() for ln in row.get_text_br().split("\n") if ln.strip()]
    if not lines:
        return ""
    first = lines[0].translate(_FW_LETTERS).strip()
    if re.fullmatch(r"[A-H]\.?", first):
        rest = " ".join(lines[1:]).strip()
        return ("%s. %s" % (first[:1], rest)).strip() if rest else first[:1]
    return " ".join(lines)


def _options_structured(container):
    opts, seen = [], set()

    def push(text):
        text = re.sub(r"\s+", " ", text).strip()
        if text and text not in seen:
            seen.add(text)
            opts.append(text)

    # 1) 学习通答题页选项行：class 含 answerBg / answerOption 的行
    for node in container.find_all():
        toks = _cls_tokens(node)
        if not any(t.startswith(p) for t in toks for p in _OPTION_ROW_TOKENS):
            continue
        # 跳过“外层容器”，只取真正含选项字母的行
        if not any(t == "num_option" or t.startswith("choice") or
                   re.fullmatch(r"[A-H]", t.translate(_FW_LETTERS).strip())
                   for t in toks):
            letter = node.get_text().translate(_FW_LETTERS).strip()[:1]
            if letter not in "ABCDEFGH":
                continue
        push(_reconstruct_option_row(node))
    if opts:
        return opts

    # 2) 专用选项列表：.mark_letter / .Zy_ulTop 等里面的 li
    for node in container.find_all():
        if not _has_prefix(node, _OPTION_PREFIXES):
            continue
        for li in node.find_all(tag="li"):
            push(li.get_text())
    if opts:
        return opts

    # 3) 任意 ul/ol 里的 li（跳过答案类节点）
    for node in container.find_all(tag="ul") + container.find_all(tag="ol"):
        for li in node.find_all(tag="li"):
            if li.is_answer_node():
                continue
            push(li.get_text())
    return opts


def _stem_and_options(container, heading_node):
    """题干与选项文本：有标题节点就从标题里拆（兼容题干+选项同块）；
    没有标题节点就从整块容器文本里拆（排除答案内容）。
    标题块里拆不出选项时（选项写在题干块的兄弟节点里），退回整块容器再拆一次"""
    if heading_node is not None:
        stem_lines, text_opts = _split_stem_and_options(
            heading_node.get_text_br(exclude_answers=True).split("\n"))
        if not text_opts:
            _, text_opts = _split_stem_and_options(
                container.get_text_br(exclude_answers=True).split("\n"))
    else:
        stem_lines, text_opts = _split_stem_and_options(
            container.get_text_br(exclude_answers=True).split("\n"))
    stem = " ".join(s.strip() for s in stem_lines if s.strip())
    return stem, text_opts


def _collect_containers(root):
    """题目容器：.questionLi → .mark_item → .TiMu 依次尝试"""
    for prefix in _CONTAINER_PREFIXES:
        found = [n for n in root.find_all() if _has_prefix(n, (prefix,))]
        if found:
            return found
    return []


def extract_questions(html):
    root = parse_html(html)
    containers = _collect_containers(root)

    questions = []
    for container in containers:
        heading_node = _find_heading_node(container)
        head_for_type = (heading_node.get_text() if heading_node is not None
                         else container.get_text_excluding())
        qtype = _detect_type(head_for_type[:120])
        # 页面容器上自带 typeName（如 typeName="单选题"）时优先采用
        type_attr = (container.attrs.get("typename") or "").strip()
        if type_attr:
            cand = _detect_type(type_attr[:20])
            if cand != "未知题型":
                qtype = cand

        stem, text_opts = _stem_and_options(container, heading_node)
        stem = _clean_stem(stem, qtype)
        if not stem:
            continue

        # 选项：优先结构化（li）；抓不到就退回“按行识别出来的选项”
        options = _options_structured(container)
        if not options:
            options = text_opts

        # 答案区：已打开/解析页 → 有答案；未作答页 → 空
        my_answer, correct = _extract_answers(container)
        # 填空题：答案可能是“正确答案：/ 第一空：xxx 第二空：yyy”这种排版，
        # 标签和答案常分散在多个节点里，单独再抓一次；没有就保持原答案
        if qtype == "填空题":
            my_answer = _normalize_fill_text(my_answer)
            fill_correct = _extract_fill_answer(container)
            correct = fill_correct or _normalize_fill_text(correct)
        # 去掉被某些页面包进来的“整串选项”前缀（A. xxB. yyC. zz…）
        my_answer = _strip_options_blob(my_answer, options)
        correct = _strip_options_blob(correct, options)
        # 选择题答案统一成纯字母（“C；Cascading Style Sheets;” → “C”），
        # 判断题统一成 A/B（“对” → “A”）
        my_answer = _normalize_answer(my_answer, options, qtype)
        correct = _normalize_answer(correct, options, qtype)

        questions.append({
            "type": qtype,
            "stem": stem,
            "options": options,
            "my_answer": my_answer,
            "correct": correct,
            "answered": bool(my_answer or correct),
        })
    return questions


# ---------------------------------------------------------------------
# 3. 联网抓取
# ---------------------------------------------------------------------
def fetch_html(url, cookie, timeout):
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
        ),
        "Referer": url,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9",
        "Cookie": cookie,
    }
    resp = requests.get(url, headers=headers, timeout=timeout)
    resp.raise_for_status()
    if resp.encoding is None or resp.encoding.lower() in ("iso-8859-1", "ascii"):
        resp.encoding = resp.apparent_encoding or "utf-8"
    return resp


_CURL_COOKIE_RE = re.compile(
    r"(?:--cookie|--header|-b)\s+(['\"])((?:(?!\1).)*)\1", re.S)


def _cookie_from_curl(text):
    """从 “Copy as cURL” 复制下来的一整段里挑出 Cookie"""
    if "curl" not in text.lower():
        return ""
    for m in _CURL_COOKIE_RE.finditer(text):
        val = (m.group(2) or "").strip()
        low = val.lower()
        if low.startswith("cookie:"):
            return val.split(":", 1)[1].strip()
        if "=" in val and "://" not in val and ":" not in val.split("=")[0]:
            return val
    return ""


def normalize_cookie(raw):
    """容错：用户可能把整段 Request Headers（甚至 Copy as cURL）复制进来，
    这里只取 Cookie 那一段"""
    raw = (raw or "").replace("\r\n", "\n")
    curl_cookie = _cookie_from_curl(raw)
    if curl_cookie:
        return curl_cookie.strip(";").strip()
    lines = [ln.strip() for ln in raw.split("\n") if ln.strip()]
    for ln in lines:
        if ln.lower().startswith("cookie:"):
            return ln.split(":", 1)[1].strip().strip(";").strip()
    if len(lines) == 1:
        return lines[0].strip().strip(";").strip()
    # 多行且没有 Cookie: 头：尝试只保留含“=”的行
    vals = [ln for ln in lines if "=" in ln]
    return ";".join(vals).strip(";").strip() if vals else ""


# ---------------------------------------------------------------------
# 3.2 浏览器接管（免 F12 拿 Cookie）
#     程序自己开一个浏览器窗口：用户在里面登录、点开题目页面，
#     网址 / Cookie / 页面内容都由程序从浏览器里直接读出来。
#     只依赖本机已装的 Edge 或 Chrome，不需要用户装任何插件。
# ---------------------------------------------------------------------
BROWSER_HOME_URL = LOGIN_URL
BROWSER_PROFILE_DIRNAME = "browser_profile"   # 登录状态存在这个目录，第二次免扫码
MAX_SOURCES = 14      # 候选页面（标签页 + 内嵌子页面）上限，防止开太多标签时卡住


class BrowserUnavailable(Exception):
    """浏览器不可用：没装 DrissionPage / 找不到 Edge / 窗口被用户关掉了"""


def browser_profile_dir():
    """工具专用浏览器的用户目录（学习通的登录状态就在这里面）"""
    return os.path.join(local_state_dir(), BROWSER_PROFILE_DIRNAME)


def clear_login_state():
    """删掉工具专用浏览器用户目录 = 退出学习通登录。返回一句给用户看的话"""
    path = browser_profile_dir()
    if not os.path.isdir(path):
        return "本来就没有保存登录状态。"
    try:
        shutil.rmtree(path)
        return "已清除学习通登录状态，下次要重新扫码。"
    except Exception as e:
        return "清除登录状态失败：%s（先把那个浏览器窗口关掉再试一次）" % e


def find_browser_path():
    """在常见安装位置找 Edge 或 Chrome，返回第一个可用的路径；找不到返回 None"""
    if sys.platform.startswith("win"):
        for key in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA"):
            root = os.environ.get(key, "")
            if not root:
                continue
            for sub in (("Microsoft", "Edge", "Application", "msedge.exe"),
                        ("Google", "Chrome", "Application", "chrome.exe")):
                path = os.path.join(root, *sub)
                if os.path.isfile(path):
                    return path
    for name in ("msedge", "chrome", "google-chrome", "chromium"):
        path = shutil.which(name)
        if path:
            return path
    return None


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def cookie_header_for(cookies, host):
    """按域名筛 Cookie：只有目标网址所属域（或其父域）的 Cookie 才会被带出去。
    浏览器里存着所有站点的登录凭证，不做这层筛选等于把它全发出去。"""
    host = (host or "").lower()
    picked = {}
    for c in cookies or []:
        name = c.get("name")
        dom = (c.get("domain") or "").lower().lstrip(".")
        if not name or not dom:
            continue
        if host != dom and not host.endswith("." + dom):
            continue
        picked.setdefault(name, c.get("value") or "")
    return "; ".join("%s=%s" % kv for kv in picked.items())


def _tab_pages(tab):
    """逐个给出 (网址, 浏览器里已渲染好的内容)：标签页自身 + 页面内嵌的子页面"""
    try:
        yield tab.url, tab.html
    except Exception:
        pass
    try:
        frames = tab.get_frames()
    except Exception:
        frames = []
    for fr in frames or []:
        try:
            yield fr.url, fr.html
        except Exception:
            pass


class BrowserSession:
    """工具专用浏览器窗口（独立用户目录，登录状态会被记住）"""

    def __init__(self):
        self.page = None
        self.browser_path = None

    @property
    def alive(self):
        return self.page is not None

    def start(self, url=BROWSER_HOME_URL):
        """启动（或复用）浏览器窗口并打开指定网址"""
        if self.alive:
            try:
                self.page.get(url)
                return
            except Exception:
                self.page = None      # 窗口被用户关掉了，重新开一个
        try:
            from DrissionPage import ChromiumOptions, ChromiumPage
        except ImportError:
            raise BrowserUnavailable(
                "这台电脑上没有浏览器驱动库 DrissionPage。\n\n"
                "· 用脚本运行：双击「一键运行.bat」，它会自动装好；\n"
                "· 也可以展开下面的“手动模式（备用）”，照旧粘贴网址和 Cookie。")
        path = find_browser_path()
        if not path:
            raise BrowserUnavailable(
                "没有找到 Edge 或 Chrome 浏览器。\n\n"
                "Windows 一般自带 Edge（开始菜单搜一下就能装回来）；"
                "也可以展开下面的“手动模式（备用）”，"
                "照旧粘贴网址和 Cookie 提取。")
        co = ChromiumOptions()
        co.set_browser_path(path)
        co.set_user_data_path(browser_profile_dir())
        co.set_local_port(_free_port())
        co.set_argument("--no-first-run")
        co.set_argument("--no-default-browser-check")
        co.set_argument("--disable-sync")
        co.set_pref("credentials_enable_service", False)
        co.set_pref("profile.password_manager_enabled", False)
        try:
            self.page = ChromiumPage(co)
        except Exception as e:
            raise BrowserUnavailable(
                "浏览器启动失败：%s\n\n"
                "如果这台电脑的杀软拦住了它，请放行后重试；"
                "或展开“手动模式（备用）”粘贴网址和 Cookie。" % e)
        self.browser_path = path
        try:
            self.page.get(url)
        except Exception:
            pass

    def stop(self):
        if self.page is not None:
            try:
                self.page.quit()
            except Exception:
                pass
            self.page = None

    def collect_tabs(self):
        """把浏览器里开着的页面按标签页分组：
        [{title, pages: [{url, cookie, html}]}]，用户正在看的标签页排在最前面。
        分组是为了：先看当前标签页（含它的内嵌子页面），没题再看别的标签页。"""
        if self.page is None:
            raise BrowserUnavailable("浏览器还没启动，请先点“🌐 启动浏览器”。")
        tabs = []
        try:
            tabs.append(self.page.get_tab())        # 用户正在看的这个
        except Exception:
            pass
        try:
            for t in self.page.get_tabs():
                if t.tab_id not in [x.tab_id for x in tabs]:
                    tabs.append(t)
        except Exception:
            self.page = None
            raise BrowserUnavailable(
                "浏览器窗口已经关闭了，请重新点“🌐 启动浏览器”。")

        groups = []
        for tab in tabs:
            try:
                cookies = tab.cookies(all_domains=True)
                title = tab.title or ""
                pages = []
                for url, html in _tab_pages(tab):
                    url = (url or "").strip()
                    if not url.lower().startswith("http"):
                        continue
                    pages.append({"url": url, "html": html or "",
                                  "cookie": cookie_header_for(
                                      cookies, urlparse(url).hostname)})
            except Exception:
                continue
            if pages:
                groups.append({"title": title, "pages": pages[:MAX_SOURCES]})
        return groups


# ---------------------------------------------------------------------
# 3.3 从多个页面来源里找题
# ---------------------------------------------------------------------
_LOGIN_HINT_KEYS = ("请登录", "登录后", "身份已过期", "登录超时", "重新登录")


def friendly_fetch_error(e):
    """把下载网页时的异常翻译成人能看懂的一句话"""
    if requests is None:
        return "这台电脑没装 requests 库，请双击「一键运行.bat」。"
    if isinstance(e, requests.exceptions.Timeout):
        return "网络超时（等太久没反应）。请检查网络，或稍后再试。"
    if isinstance(e, requests.exceptions.SSLError):
        return "证书错误：请检查电脑时间是否正确，再试一次。"
    if isinstance(e, requests.exceptions.ConnectionError):
        return "连不上服务器：请检查网络 / 网址是否输对。"
    if isinstance(e, requests.exceptions.HTTPError):
        code = getattr(e.response, "status_code", "?")
        if code in (401, 403):
            return ("HTTP %s：登录状态已失效，或没有权限访问这个页面。\n"
                    "请在浏览器里重新登录学习通，再点一次提取。" % code)
        return ("网页返回错误 HTTP %s：登录状态可能已失效，"
                "或这个页面需要登录。" % code)
    if isinstance(e, requests.exceptions.RequestException):
        return "请求出错：%s" % e
    return "处理出错：%s" % e


def harvest_questions(groups, emit=None):
    """按标签页顺序找题：每个标签页先试主页面，再试它内嵌的子页面。
    读到题就停（当前标签页排在最前，符合“我看的这个页面”的直觉）。
    返回 (题目列表, 命中网址, 命中标签页标题)。"""
    emit = emit or (lambda kind, text: None)
    warned_login = False
    for gi, group in enumerate(groups or [], 1):
        pages = group.get("pages") or []
        label = (group.get("title") or "").strip() or "第 %d 个标签页" % gi
        for page in pages:
            url = page.get("url") or ""
            cookie = page.get("cookie") or ""
            html = page.get("html") or ""
            questions = []
            if cookie:
                emit("log", "正在看：%s → %s" % (label, url))
                try:
                    resp = fetch_html(url, cookie, timeout=(10, 25))
                    body = resp.text
                    back_to_login = ("/login" in (resp.url or "").lower()
                                     or "passport" in (resp.url or "").lower())
                    if not warned_login and (
                            back_to_login
                            or any(k in body[:3000] for k in _LOGIN_HINT_KEYS)):
                        warned_login = True
                        emit("warn", "页面提示需要登录：浏览器窗口里的学习通登录状态"
                                     "可能已失效，请在那个窗口里重新登录一次。")
                    questions = extract_questions(body)
                except Exception as e:
                    emit("log", "这个页面读不到（%s），换下一个页面。"
                         % friendly_fetch_error(e).replace("\n", " "))
            if not questions and html:
                questions = extract_questions(html)
                if questions:
                    emit("log", "改用浏览器里已经打开的页面内容读到了题目。")
            if questions:
                return questions, url, label
    return [], "", ""


# ---------------------------------------------------------------------
# 3.5 AI 补答案（OpenAI / DeepSeek 兼容 Chat API）
# ---------------------------------------------------------------------
AI_DEFAULT_BASE = "https://api.deepseek.com/v1"
AI_MODEL_OPTIONS = ["deepseek-v4-flash", "deepseek-v4-pro"]
AI_DEFAULT_MODEL = AI_MODEL_OPTIONS[0]
AI_CONFIG_NAME = "ai_config.json"   # AI 设置保存在程序旁边的这个文件里
AI_CHUNK = 15          # 每题让 AI 作答的批量大小（避免一次太多超限）
AI_TIMEOUT = 90
AI_RETRIES = 3         # 限流(429)/5xx/网络抖动的自动重试次数

_AI_STRIP_FENCE = re.compile(r"```[a-zA-Z]*")


def _norm_ai_base(url):
    """容忍用户粘贴各种形式的接口地址，统一成 .../v1 形式"""
    url = (url or "").strip().rstrip("/")
    if url.lower().endswith("/chat/completions"):
        url = url[: -len("/chat/completions")].rstrip("/")
    if url.lower().endswith("/v1"):
        return url
    return url


def _ai_error_detail(resp):
    try:
        return str(resp.json().get("error") or resp.text[:200])
    except Exception:
        return resp.text[:200]


def ai_chat(base, api_key, model, prompt):
    """调用 OpenAI 兼容的 /chat/completions 接口，返回回答文本。
    429 限流 / 5xx / 网络抖动会自动退避重试（否则一次限流就让整批题目作废）；
    401 之类的硬错误直接抛出，重试没有意义"""
    url = _norm_ai_base(base) + "/chat/completions"
    headers = {
        "Authorization": "Bearer %s" % api_key,
        "Content-Type": "application/json",
    }
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0,
        "stream": False,
    }
    last_err = None
    for attempt in range(AI_RETRIES):
        if attempt:
            time.sleep(2 * attempt)  # 第 1 次重试等 2 秒，第 2 次等 4 秒
        try:
            resp = requests.post(url, headers=headers, json=payload,
                                 timeout=AI_TIMEOUT)
        except (requests.exceptions.Timeout,
                requests.exceptions.ConnectionError) as e:
            last_err = e
            continue
        if resp.status_code == 200:
            data = resp.json()
            return ((data.get("choices") or [{}])[0].get("message", {})
                    .get("content", "").strip())
        if resp.status_code in (429, 500, 502, 503, 504):
            last_err = RuntimeError("HTTP %s：%s"
                                    % (resp.status_code, _ai_error_detail(resp)))
            continue
        raise RuntimeError("HTTP %s：%s" % (resp.status_code,
                                            _ai_error_detail(resp)))
    raise last_err


def _build_ai_prompt(chunk):
    """chunk: [{no, type, stem, options}]，no 为本题在本次批量里的编号(从1起)"""
    lines = [
        "你是一个答题助手。下面是若干道题目，请给出每道题的正确答案。",
        "硬性规则：",
        "1. 只输出答案，不要解释、不要客套话；",
        "2. 每题一行，格式必须是：序号.答案   （例如：1. B）；",
        "3. 单选题答案=一个大写字母；多选题=多个大写字母按顺序合并（如 ACD）；",
        "4. 判断题输出“正确”或“错误”；",
        "5. 填空题/简答题直接输出答案或要点，简答 3~5 句以内；",
        "6. 实在不会就输出：不确定",
        "",
        "题目如下：",
    ]
    for q in chunk:
        lines.append("")
        lines.append("%d. [%s] %s" % (q["no"], q["type"], q["stem"]))
        for opt in q.get("options") or []:
            lines.append("   " + opt)
    return "\n".join(lines)


def _parse_ai_answers(text, count):
    """解析 AI 返回，得到 {题目编号(1..count): 答案}；对没编号的裸答案行做兜底"""
    text = _AI_STRIP_FENCE.sub("", text or "").strip()
    answers = {}
    seq = 1
    for raw in text.splitlines():
        ln = raw.strip()
        if not ln:
            continue
        m = re.match(r"^(\d{1,4})\s*[.．、:：]\s*(.*)$", ln)
        if m:
            n = int(m.group(1))
            ans = m.group(2).strip()
            if 1 <= n <= count and ans:
                answers[n] = ans
            continue
        # 兜底：形如 A / ABC / 正确 / 错误 / 不确定 的裸答案行，按顺序补位
        t = ln.translate(_FW_LETTERS).strip()
        if re.fullmatch(r"[A-H]{1,8}|正确|错误|对|错|不确定|√|×", t):
            while seq <= count and seq in answers:
                seq += 1
            if seq <= count:
                answers[seq] = ln
                seq += 1
    return answers


# ---------------------------------------------------------------------
# 4. 导出 TXT（标准题库格式）
# ---------------------------------------------------------------------
# 页面上读不到答案时，答案位置直接留空（不再写“（页面无答案）”之类的占位文字）
_NO_ANSWER_TEXT = ""
_JUDGE_EXPORT_OPTIONS = ["A. 正确", "B. 错误"]
_OPT_PREFIX_RE = re.compile(r"^([A-H])\s*[.．、)）]\s*(.*)$", re.S)


def _export_letter(index):
    return chr(ord("A") + index) if 0 <= index < 26 else str(index + 1)


def format_options(options, qtype):
    """统一成「字母. 内容」；判断题一律 A. 正确 / B. 错误"""
    if qtype == "判断题":
        return list(_JUDGE_EXPORT_OPTIONS)
    out = []
    for opt in options or []:
        text = _SPACE_RE.sub("", opt or "").strip() if "\n" in (opt or "") \
            else _SPACE_RE.sub(" ", opt or "").strip()
        if not text:
            continue
        m = _OPT_PREFIX_RE.match(text.translate(_FW_LETTERS))
        if m and m.group(2).strip():
            out.append("%s. %s" % (m.group(1), m.group(2).strip()))
        else:
            out.append("%s. %s" % (_export_letter(len(out)), text))
    return out


def format_answer(text, qtype):
    """按题型给出答案写法：选择=字母，判断=A/B，填空=多空用「；」分隔"""
    text = _tidy_answer(text)
    if not text:
        return ""
    if qtype == "判断题":
        return _normalize_judge_answer(text)
    if qtype == "填空题":
        # 兼容“第一空：xxx 第二空：yyy”：去掉空标签、按空号排好、用「；」连接
        text = _normalize_fill_text(text)
        parts = [p.strip() for p in re.split(r"[；;，,、\n]+", text) if p.strip()]
        return "；".join(parts) if len(parts) > 1 else text
    return text


def build_export_text(questions):
    blocks = []
    for idx, q in enumerate(questions, 1):
        lines = ["【第 %d 题】题型：%s" % (idx, q["type"]),
                 "题目：%s" % (q["stem"] or "—")]
        opts = format_options(q.get("options"), q["type"])
        if opts:
            lines.append("选项：")
            lines.extend("  " + opt for opt in opts)
        ans = format_answer(q.get("correct"), q["type"])
        if ans:
            tag = "（AI 补答）" if q.get("ai_answer") else ""
            lines.append("正确答案：%s%s" % (ans, tag))
        else:
            # 页面本身没有答案（未作答页且没勾 AI 补答）：不编造，答案位置留空
            lines.append("正确答案：%s" % _NO_ANSWER_TEXT)
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks) + "\n"


_OUTPUT_DIR_CACHE = None


def _dir_writable(path):
    """真正试写一次来判断目录可写（os.access 在 Windows 上查不出 ACL 限制）"""
    try:
        with tempfile.TemporaryFile(dir=path):
            return True
    except Exception:
        return False


def default_output_dir():
    """打包成 exe 时保存在 exe 旁边；直接运行脚本时保存在脚本旁边。
    目录不可写（如 Program Files）时回退到“文档”，避免保存结果/配置失败"""
    global _OUTPUT_DIR_CACHE
    if _OUTPUT_DIR_CACHE is not None:
        return _OUTPUT_DIR_CACHE
    if getattr(sys, "frozen", False):
        base = os.path.dirname(sys.executable)
    else:
        base = os.path.dirname(os.path.abspath(__file__))
    if not _dir_writable(base):
        base = os.path.join(os.path.expanduser("~"), "Documents")
        if not _dir_writable(base):
            base = os.path.expanduser("~")
    _OUTPUT_DIR_CACHE = base
    return base


_STATE_DIR_CACHE = None
APP_STATE_DIRNAME = "ChaoxingQuizTool"


def local_state_dir():
    r"""程序自己的敏感状态目录：%LOCALAPPDATA%\ChaoxingQuizTool
    API Key 配置和浏览器登录状态都放这里。

    刻意不放程序旁边——很多人把 exe 丢在桌面或“文档”，那两处会被网盘同步走，
    连带把 API Key 和学习通登录凭证一起传上云端。"""
    global _STATE_DIR_CACHE
    if _STATE_DIR_CACHE is None:
        base = (os.environ.get("LOCALAPPDATA")
                or os.path.join(os.path.expanduser("~"), "AppData", "Local"))
        _STATE_DIR_CACHE = os.path.join(base, APP_STATE_DIRNAME)
    try:
        os.makedirs(_STATE_DIR_CACHE, exist_ok=True)
    except Exception:
        pass
    return _STATE_DIR_CACHE


def migrate_legacy_state():
    """把旧版放在程序旁边的 ai_config.json / browser_profile 搬进敏感状态目录。
    返回要提示给用户的话（没有可搬的东西时返回 None）"""
    moved, leftover = [], []
    for name in (AI_CONFIG_NAME, BROWSER_PROFILE_DIRNAME):
        old = os.path.join(default_output_dir(), name)
        new = os.path.join(local_state_dir(), name)
        if not os.path.exists(old) or os.path.abspath(old) == os.path.abspath(new):
            continue
        if os.path.exists(new):
            leftover.append(old)          # 新位置已经有了，旧的交给用户处理
            continue
        try:
            shutil.move(old, new)
            moved.append(name)
        except Exception:
            leftover.append(old)
    if moved:
        tip = "已把旧文件搬进本机的敏感数据目录：%s → %s" % (
            "、".join(moved), local_state_dir())
        if leftover:
            tip += "\n另外这些位置还有旧副本，确认不需要后可以手动删除：%s" % (
                "、".join(leftover))
        return tip
    if leftover:
        return "这些旧文件还在原地，里面有 API Key / 登录状态，确认不需要后可以手动删除：%s" % (
            "、".join(leftover))
    return None


# ---------------------------------------------------------------------
# 5. 新手图文教程弹窗
# ---------------------------------------------------------------------
TUTORIAL = """打开这个工具的窗口后，照着下面 3 步做就行，全程不用按 F12：

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
第 1 步　点“🌐 启动浏览器”
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
程序会自己打开一个专用的浏览器窗口（不是平时上网那个）。
在这个窗口里登录学习通：
  · 网址已经自动打开好 https://i.chaoxing.com
  · 用手机学习通 App 扫码，或用手机号登录
  · 第一次要登录；以后再用这个工具就不用了（登录状态会记住）

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
第 2 步　在这个浏览器里点开有题目的页面
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
像平时一样进入课程，打开“作业 / 考试 / 章节测验”的题目页：
  · 正在答题的页面、已交卷的页面、查看解析的页面都可以
⚠ 说明：
  · 每道题导出成固定的四段：题型、题目、选项、正确答案
  · 还没答过题、页面上没有答案的 → “正确答案：”后面直接留空，
    程序不会瞎编；要答案就勾上 ② 的自动 AI 补答案
导出样例（打开 TXT 就是这个样子）：
  【第 1 题】题型：单选题
  题目：CSS是( )的缩写
  选项：
    A. Colorful Style Sheets
    B. Computer Style Sheets
    C. Cascading Style Sheets
    D. Creative Style Sheets
  正确答案：C
判断题固定写成 A. 正确 / B. 错误，答案也用 A / B；
填空题有几个空就用中文分号“；”分开几个答案。

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
第 3 步　回到工具窗口，点绿色大按钮
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
点“▶ 一键提取题库” → 等 2~10 秒 →
提取完成后会自动保存成 TXT 文件，并弹窗问你要不要打开。
程序会自己去读浏览器里开着的页面：
  · 当前正在看的页面优先
  · 这个页面没题（比如停在课程首页）就自动换下一个标签页找

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
想让 AI 帮忙补答案（可选）
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
在 ③ 里填 API Key，并勾选“🤖 提取完成后自动用 AI 补答案”，
第 3 步点下去就会：提取 → AI 作答 → 自动保存，一步到位。
没有 Key 的话到 platform.deepseek.com 注册 → 创建 API Key。

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
你的数据存在哪里 · 安全说明
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
· 学习通的登录凭证（Cookie）只在程序内部用来打开你自己的题目页，
  而且只发给学习通这个网站自己；不会写进日志、不会出现在导出的 TXT 里。
· API Key 和浏览器登录状态都存在本机这个目录：
      %LOCALAPPDATA%\\ChaoxingQuizTool
  特意不放桌面或“文档”，因为那两个地方常被网盘同步走。
· ⚠ API Key 在这个文件里是**明文**（ai_config.json）：
  不要把它发给任何人，也不要把整个文件夹拷给别人或上传。
  换电脑请重新填一次，别拷配置文件。
· 关掉本工具窗口时，程序开的那个浏览器窗口会一起关掉。
  如果是别人能用的电脑，勾选 ① 里的“🧹 关掉本工具时清空学习通登录状态”，
  下次用就要重新扫码，登录状态不会留在机器上。
· 勾选 AI 补答案时，题目文字和选项会发到你填的 AI 接口（默认 DeepSeek），
  这是 AI 答题必须的一步；不想让内容出去就别勾 AI。

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
常见问题
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
· 点“启动浏览器”报错 / 窗口没出来：
  可能是杀软拦住了，放行后重试；也可以展开窗口里的
  “⚙ 手动模式（备用）”，照下面的老办法粘贴网址和 Cookie。
· 提示“浏览器窗口已经关闭了”：
  你刚才把那个浏览器窗口关掉了，重新点一次“🌐 启动浏览器”。
· 提示“提取到 0 题”：
  浏览器里打开的页面没有题干和选项（比如停在课程首页
  或题目列表页），请进入作业/考试/章节测验的
  “答题页 / 解析页”再点一次提取。
· 提示“需要登录 / 登录状态失效”：
  在程序打开的那个浏览器窗口里重新登录一次学习通，
  然后再点提取（不用去复制 Cookie）。
· 想导出别的科目 / 别的作业：
  在浏览器窗口里打开那门课的题目页，再点一次提取即可。

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
附：手动模式（备用）怎么拿 Cookie
   —— 只有浏览器模式用不了时才需要
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
1. 用平时的浏览器登录学习通，打开题目页
2. 按 F12（笔记本可能是 Fn+F12）弹出“开发者工具”
3. 点顶部 “Network（网络）”，按 F5 刷新页面
4. 点左侧最上面一条记录，右侧找到 “Request Headers（请求标头）”
5. 复制 “Cookie:” 开头那一整行，粘贴到“② Cookie”框
   （程序会自动去掉开头的 Cookie: 字样）
· 如果在开发者工具里看不到 Cookie 这一行，多半是浏览器
  插件搞的鬼：换个浏览器（比如 Edge）、或者开一个无痕窗口
  再按 F12 试一次。
· 也可以右键那条记录选 “Copy → Copy as cURL”，
  把复制到的整段内容粘贴进“② Cookie”框，程序会自己挑出 Cookie。

⚠ 安全提醒：Cookie 相当于你的登录凭证，
  请不要把 Cookie 发给任何陌生人。"""


def show_tutorial(parent):
    win = tk.Toplevel(parent)
    win.title("新手教程（照着做就行）")
    win.geometry("720x640")
    text = tk.Text(win, wrap="word", font=("Microsoft YaHei UI", 11))
    vsb = tk.Scrollbar(win, command=text.yview)
    text.configure(yscrollcommand=vsb.set)
    vsb.pack(side="right", fill="y")
    text.pack(fill="both", expand=True)
    text.insert("1.0", TUTORIAL)
    text.config(state="disabled")
    text.focus_set()


# ---------------------------------------------------------------------
# 6. 主界面（一键向导式）
# ---------------------------------------------------------------------
class BeginnerApp:
    def __init__(self, root):
        self.root = root
        self.msg_q = queue.Queue()
        self.questions = []
        self.busy = False
        self.auto_ai_mode = False
        self.browser = BrowserSession()
        self.browser_launching = False

        root.title("学习通题库提取器（小白版） v%s" % VERSION)
        root.geometry("880x760")
        root.minsize(760, 600)

        self._build_ui()
        self._load_ai_settings()
        self._sync_auto_ai_hint()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.after(120, self._poll_queue)

    # ---------- 界面搭建 ----------
    def _build_ui(self):
        big_font = ("Microsoft YaHei UI", 14)
        small_font = ("Microsoft YaHei UI", 10)
        grey = "#8a8a8a"
        # 按钮初始文案要读这两个开关，先建好
        self.auto_ai_var = tk.BooleanVar(value=False)
        self.manual_var = tk.BooleanVar(value=False)

        wrap = tk.Frame(self.root)
        wrap.pack(fill="both", expand=True, padx=24, pady=16)

        # 标题
        tk.Label(wrap, text="🎓 学习通题库提取器",
                 font=("Microsoft YaHei UI", 22, "bold"),
                 fg="#3b82f6").pack(anchor="center")
        tk.Label(wrap, text="已答 / 未答页面都能用：没答过题的页面照常导出题目和选项",
                 font=small_font, fg=grey).pack(pady=(2, 6))

        # 新手教程
        tut = tk.Button(wrap, text="❓ 第一次用？点这里看 3 步图文教程（不用按 F12）",
                        font=("Microsoft YaHei UI", 11, "bold"),
                        bg="#fff3cd", activebackground="#ffe69c",
                        command=lambda: show_tutorial(self.root))
        tut.pack(fill="x", pady=6)

        # ① 启动浏览器（免 F12：网址和 Cookie 由程序自己读）
        sec1 = tk.Frame(wrap)
        sec1.pack(fill="x", pady=(10, 2))
        tk.Label(sec1, text="① 启动浏览器，在里面登录学习通",
                 font=big_font).pack(anchor="w")
        tk.Label(sec1,
                 text="程序会自己打开一个专用浏览器窗口。你在里面扫码登录、"
                      "点开作业/考试/章节测验的题目页面（没答过题也可以），"
                      "然后回到这里点 ②。网址和 Cookie 由程序自动读取，"
                      "不用按 F12，也不用管浏览器装了什么插件。",
                 font=small_font, fg=grey, wraplength=800,
                 justify="left").pack(anchor="w")
        self.browser_btn = tk.Button(
            sec1, text="🌐 启动浏览器（第一次需要扫码登录）",
            font=("Microsoft YaHei UI", 12, "bold"),
            bg="#3b82f6", fg="white", activebackground="#2563eb",
            activeforeground="white", cursor="hand2",
            command=self.on_launch_browser)
        self.browser_btn.pack(fill="x", pady=(6, 2))
        self.browser_status_var = tk.StringVar(value="浏览器：还没启动")
        tk.Label(sec1, textvariable=self.browser_status_var,
                 font=small_font, fg=grey).pack(anchor="w")
        # 只在浏览器开着的时候出现：调试端口开着的那段时间是本机的暴露面
        self.browser_close_btn = tk.Button(
            sec1, text="✖ 关闭这个浏览器窗口",
            font=("Microsoft YaHei UI", 10), fg="#b91c1c",
            cursor="hand2", command=self.on_close_browser)
        self.wipe_login_var = tk.BooleanVar(value=False)
        tk.Checkbutton(
            sec1, text="🧹 关掉本工具时清空学习通登录状态（下次要重新扫码）",
            variable=self.wipe_login_var, cursor="hand2",
            command=self._on_wipe_toggle).pack(anchor="w")
        tk.Label(sec1, text=self._state_hint(),
                 font=("Microsoft YaHei UI", 9), fg=grey, wraplength=800,
                 justify="left").pack(anchor="w")

        # ② 一键提取
        sec2 = tk.Frame(wrap)
        sec2.pack(fill="x", pady=(12, 0))
        tk.Label(sec2, text="② 提取题库", font=big_font).pack(anchor="w")
        tk.Checkbutton(
            sec2, text="🤖 提取完成后自动用 AI 补答案",
            font=("Microsoft YaHei UI", 11, "bold"), fg="#3b82f6",
            variable=self.auto_ai_var, cursor="hand2",
            command=self._sync_auto_ai_hint).pack(anchor="w")
        tk.Label(
            sec2, text="勾选后：点绿色按钮 → 提取 → AI 自动补答案 → 自动保存"
                       "（需要先在下面 ③ 填好 API Key）",
            font=("Microsoft YaHei UI", 9), fg=grey).pack(anchor="w")
        self.extract_btn = tk.Button(
            sec2, text=self._extract_btn_text(),
            font=("Microsoft YaHei UI", 16, "bold"),
            bg="#22c55e", fg="white", activebackground="#16a34a",
            activeforeground="white", height=2, cursor="hand2",
            command=self.on_extract)
        self.extract_btn.pack(fill="x", pady=(6, 2))
        tk.Label(sec2,
                 text="浏览器里开着好几个页面也没关系：程序先从你正在看的页面找题，"
                      "没有题就自动换下一个标签页。",
                 font=("Microsoft YaHei UI", 9), fg=grey, wraplength=800,
                 justify="left").pack(anchor="w")

        # ③ 可选：AI 补答案（给没有答案的题目自动作答）
        sec3 = tk.LabelFrame(wrap, text="③ 可选：AI 补答案（DeepSeek / OpenAI 兼容接口）",
                             font=("Microsoft YaHei UI", 10, "bold"),
                             fg="#3b82f6")
        sec3.pack(fill="x", pady=(10, 2))
        ai_grid = tk.Frame(sec3)
        ai_grid.pack(fill="x", padx=8, pady=(6, 2))
        ai_grid.columnconfigure(1, weight=1)
        ai_grid.columnconfigure(3, weight=1)

        tk.Label(ai_grid, text="接口地址", font=small_font).grid(
            row=0, column=0, sticky="w", pady=2)
        self.ai_base = tk.Entry(ai_grid, font=("Consolas", 10))
        self.ai_base.insert(0, AI_DEFAULT_BASE)
        self.ai_base.grid(row=0, column=1, sticky="ew", padx=(4, 12), pady=2)

        tk.Label(ai_grid, text="API Key", font=small_font).grid(
            row=0, column=2, sticky="w", pady=2)
        self.ai_key = tk.Entry(ai_grid, font=("Consolas", 10), show="*")
        self.ai_key.grid(row=0, column=3, sticky="ew", padx=(4, 0), pady=2)

        tk.Label(ai_grid, text="模型", font=small_font).grid(
            row=1, column=0, sticky="w", pady=2)
        self.ai_model_var = tk.StringVar(value=AI_DEFAULT_MODEL)
        self.ai_model = ttk.Combobox(ai_grid, textvariable=self.ai_model_var,
                                     values=AI_MODEL_OPTIONS, width=24)
        self.ai_model.grid(row=1, column=1, sticky="ew", padx=(4, 12), pady=2)

        self.ai_only_missing = tk.BooleanVar(value=True)
        tk.Checkbutton(ai_grid, text="只补没有答案的题",
                       variable=self.ai_only_missing,
                       font=small_font).grid(
            row=1, column=2, columnspan=2, sticky="w", pady=2)

        tk.Label(sec3,
                 text="模型直接在下拉框选：v4-flash（快、省）或 v4-pro（更强、更准）。"
                      "用别的服务（OpenAI/智谱等）就改接口地址，并可手动输入它的模型名。\n"
                      "AI 设置会自动保存到程序旁边的 ai_config.json 文件（关闭程序时自动存），"
                      "下次打开不用再填。点下方“保存 AI 设置”可立即保存并看到文件位置。\n"
                      "API Key 只保存在这个本地文件里、只发给上面填的接口，不会发给学习通。",
                 font=("Microsoft YaHei UI", 9), fg=grey,
                 wraplength=780, justify="left").pack(anchor="w", padx=8)
        self.ai_btn = tk.Button(sec3, text="🤖 用 AI 一键补答案",
                                font=("Microsoft YaHei UI", 12, "bold"),
                                state="disabled", command=self.on_ai_answer)
        self.ai_btn.pack(fill="x", padx=8, pady=(4, 4))
        tk.Button(sec3, text="💾 保存 AI 设置（并告诉我存在哪个文件）",
                  font=small_font, cursor="hand2",
                  command=self.on_save_ai_settings).pack(
            anchor="w", padx=8, pady=(0, 8))

        # 备用通道：手动粘贴网址 + Cookie（默认收起）
        tk.Checkbutton(
            wrap, text="⚙ 手动模式（备用）：浏览器启动不了时，自己粘贴网址和 Cookie",
            font=small_font, fg="#666", variable=self.manual_var,
            cursor="hand2", command=self._toggle_manual).pack(anchor="w",
                                                              pady=(8, 0))
        self.manual_frame = tk.Frame(wrap)
        tk.Label(self.manual_frame,
                 text="① 网页地址（整行复制浏览器地址栏）",
                 font=small_font, fg=grey).pack(anchor="w")
        self.url_entry = tk.Entry(self.manual_frame, font=("Consolas", 11))
        self.url_entry.pack(fill="x", ipady=4, pady=(0, 6))
        self.url_entry.bind("<Return>", lambda _e: self.on_extract())
        tk.Label(self.manual_frame,
                 text="② Cookie（一长串 xx=yy; aa=bb; …，"
                      "整段粘贴即可，多余的 Cookie: 字样或 cURL 内容会帮你去掉）",
                 font=small_font, fg=grey).pack(anchor="w")
        self.cookie_entry = tk.Entry(self.manual_frame, font=("Consolas", 11))
        self.cookie_entry.pack(fill="x", ipady=4, pady=(0, 6))
        self.cookie_entry.bind("<Return>", lambda _e: self.on_extract())
        man_btns = tk.Frame(self.manual_frame)
        man_btns.pack(fill="x")
        tk.Button(man_btns, text="▶ 用手动模式提取", font=small_font,
                  cursor="hand2", command=self.on_extract).pack(side="left")
        tk.Button(man_btns, text="🗑 清空网址和 Cookie", font=small_font,
                  fg="#c0392b", cursor="hand2",
                  command=self.on_clear_inputs).pack(side="left", padx=(10, 0))

        # 手动导出（次要操作）
        act = tk.Frame(wrap)
        act.pack(fill="x", pady=(6, 0))
        self.save_btn = tk.Button(
            act, text="💾 把结果另外保存一份（选位置）", font=small_font,
            state="disabled", command=self.on_manual_save)
        self.save_btn.pack(side="left")

        # 状态大字
        self.status_var = tk.StringVar(value="👈 先点上面 ① 的“启动浏览器”，在里面登录并打开题目页")
        tk.Label(wrap, textvariable=self.status_var,
                 font=("Microsoft YaHei UI", 12), fg="#666",
                 wraplength=800, justify="left").pack(pady=(12, 2))

        # 详细日志（可不看）
        log_hdr = tk.Frame(wrap)
        log_hdr.pack(fill="x", pady=(4, 0))
        tk.Label(log_hdr, text="详细进度（一般不用看，出错时可以瞄一眼）",
                 font=small_font, fg=grey).pack(anchor="w")
        self.log_view = scrolledtext.ScrolledText(
            wrap, height=6, wrap="word", state="disabled",
            font=("Consolas", 9))
        self.log_view.pack(fill="both", expand=True, pady=(2, 0))
        self.log_view.bind("<Key>", lambda _e: "break")
        self.log("就绪。版本 v%s" % VERSION)

    # ---------- 日志 / 状态 ----------
    def log(self, text):
        self.log_view.config(state="normal")
        self.log_view.insert("end", "[%s] %s\n"
                             % (datetime.now().strftime("%H:%M:%S"), text))
        self.log_view.see("end")
        self.log_view.config(state="disabled")

    # ---------- 消息泵 ----------
    def _poll_queue(self):
        try:
            self._drain_queue()
        except Exception as e:
            # 单条消息处理出错也不能让轮询断链，否则界面会永久假死
            try:
                self.log("✗ 内部错误：%s" % e)
                self.status_var.set("😥 内部出错，可重试：%s" % e)
            except Exception:
                pass
        finally:
            self.root.after(120, self._poll_queue)

    def _drain_queue(self):
        try:
            while True:
                kind, payload = self.msg_q.get_nowait()
                if kind == "log":
                    self.log(payload)
                elif kind == "error":
                    self.log("✗ " + payload)
                    self.status_var.set("😥 " + payload)
                    self._set_busy(False)
                    # 提取已成功但自动 AI 补答失败：先把提取结果保存下来，别丢数据
                    if self.auto_ai_mode and self.questions:
                        self.auto_ai_mode = False
                        self.log("⚠ 自动 AI 补答失败：先把提取到的题目保存好，"
                                 "可稍后点 ③ 的“用 AI 一键补答案”再试。")
                        self._auto_save(self.questions)
                elif kind == "done":
                    self.questions = payload
                    if payload:
                        answered = sum(1 for q in payload
                                       if q.get("my_answer") or q.get("correct"))
                        if answered == len(payload):
                            self.log("提取完成：%d 题（全部含答案）" % len(payload))
                        else:
                            self.log("提取完成：%d 题（其中 %d 题含答案，%d 题为未作答页面）"
                                     % (len(payload), answered,
                                        len(payload) - answered))
                        if self.auto_ai_mode:
                            self._auto_ai_chain(payload)
                        else:
                            self._set_busy(False)
                            self._auto_save(payload)
                    else:
                        self.auto_ai_mode = False
                        self._set_busy(False)
                        self.status_var.set(
                            "😥 一个题都没提取到。\n"
                            "浏览器里打开的页面可能没有题目（如停在课程首页"
                            "或题目列表页），请进入作业/考试/章节测验的页面再试。")
                        messagebox.showwarning(
                            "没提取到题目",
                            "一个题都没提取到。\n\n常见原因：\n"
                            "① 浏览器里打开的页面没有题干和选项\n"
                            "   → 请进入“作业/考试/章节测验”的答题页"
                            "或“查看解析”页，再点一次提取；\n"
                            "② 学习通登录状态过期了\n"
                            "   → 在那个浏览器窗口里重新登录一次。\n\n"
                            "点“新手教程”照着第 2、3 步再操作一遍即可。",
                            parent=self.root)
                        show_tutorial(self.root)
                elif kind == "warn":
                    self.log("⚠ " + payload)
                elif kind == "browser_ok":
                    self._refresh_browser_state()
                    self.log("✔ 浏览器已启动：在里面登录学习通、点开题目页面，"
                             "再回来点 ② 的绿色按钮。")
                    if not self.busy:
                        self.status_var.set(
                            "👈 浏览器已打开：在里面登录并点开题目页，再点绿色按钮")
                elif kind == "browser_fail":
                    self._refresh_browser_state()
                    self.log("✗ " + payload)
                    self.status_var.set("😥 浏览器没启动成功，可以改用手动模式")
                    messagebox.showwarning(
                        "浏览器启动失败",
                        "%s\n\n点“好”后我帮你把“手动模式（备用）”展开。" % payload,
                        parent=self.root)
                    self._open_manual_mode()
                elif kind == "ai_done":
                    self._set_busy(False)
                    was_auto = self.auto_ai_mode
                    self.auto_ai_mode = False
                    ok = payload
                    self.status_var.set("🤖 AI 补答完成：%d 题已填上正确答案。" % ok)
                    if ok:
                        self._save_ai_result()
                    elif was_auto:
                        self.log("⚠ AI 一条答案都没给出：先把提取到的题目保存好，"
                                 "可稍后点 ③ 的“用 AI 一键补答案”再试。")
                        self._auto_save(self.questions)
        except queue.Empty:
            pass

    # ---------- 忙碌态 ----------
    def _set_busy(self, busy):
        self.busy = busy
        if busy:
            self.extract_btn.config(state="disabled",
                                    text="⏳ 正在提取，请稍等…")
            self.ai_btn.config(state="disabled")
        else:
            self.extract_btn.config(state="normal",
                                    text=self._extract_btn_text())
            self.save_btn.config(state="normal" if self.questions else "disabled")
            self.ai_btn.config(state="normal" if self.questions else "disabled")

    # ---------- “自动 AI 补答案”开关 ----------
    def _extract_btn_text(self):
        """绿色大按钮文字：区分浏览器/手动模式，勾选自动 AI 时提示一步完成"""
        if self.auto_ai_var.get():
            return "🤖 提取 + 自动 AI 补答案"
        if self.manual_var.get():
            return "▶  提取（手动模式：粘贴的网址 + Cookie）"
        return "▶  一键提取题库（读浏览器当前页面）"

    def _sync_auto_ai_hint(self):
        if self.busy:
            return
        self.extract_btn.config(text=self._extract_btn_text())
        if self.auto_ai_var.get():
            self.status_var.set("👈 已勾选：点绿色按钮，提取完成会自动 AI 补答案并保存")
        elif self.manual_var.get():
            self.status_var.set("👈 手动模式：填好网址和 Cookie 后点绿色按钮")
        else:
            self.status_var.set("👈 在浏览器里打开题目页后，点绿色按钮提取")

    # ---------- 手动模式（备用）展开/收起 ----------
    def _toggle_manual(self):
        if self.manual_var.get():
            self.manual_frame.pack(fill="x", pady=(2, 0))
        else:
            self.manual_frame.pack_forget()
        self._sync_auto_ai_hint()

    def _open_manual_mode(self):
        """浏览器这条走不通时，直接把备用区展开，省得用户自己找"""
        if not self.manual_var.get():
            self.manual_var.set(True)
            self._toggle_manual()

    # ---------- 启动专用浏览器 ----------
    def on_launch_browser(self):
        if self.browser_launching:
            return
        self.browser_launching = True
        self.browser_btn.config(state="disabled",
                                text="🌐 正在启动浏览器，请稍等…")
        self.status_var.set("🌐 正在打开专用浏览器窗口（第一次启动会慢一点）…")
        threading.Thread(target=self._browser_worker, daemon=True).start()

    def _browser_worker(self):
        try:
            self.browser.start()
            self.msg_q.put(("browser_ok", ""))
        except BrowserUnavailable as e:
            self.msg_q.put(("browser_fail", str(e)))
        except Exception as e:
            self.msg_q.put(("browser_fail", "浏览器启动出错：%s" % e))

    def _refresh_browser_state(self):
        self.browser_launching = False
        if self.browser.alive:
            name = "Edge" if "msedge" in os.path.basename(
                self.browser.browser_path or "").lower() else "Chrome"
            self.browser_btn.config(
                state="normal",
                text="🌐 再开一个学习通登录页（%s 正在运行）" % name)
            self.browser_status_var.set(
                "浏览器：已启动 —— 在里面登录并点开题目页就行；"
                "登录状态会记住，下次不用再扫码")
            self.browser_close_btn.pack(anchor="w", pady=(2, 0))
        else:
            self.browser_btn.config(
                state="normal", text="🌐 启动浏览器（第一次需要扫码登录）")
            self.browser_status_var.set("浏览器：还没启动")
            self.browser_close_btn.pack_forget()

    def _state_hint(self):
        return ("你的 API Key 和学习通登录状态只存在本机这个目录：%s"
                "（不在桌面/文档里，不会被网盘同步走）。"
                "用完直接关掉本工具窗口即可，程序自己开的浏览器会一起关掉。"
                % local_state_dir())

    def on_close_browser(self):
        if not self.browser.alive:
            self.log("浏览器窗口已经是关掉的了。")
            return
        self.browser.stop()
        self._refresh_browser_state()
        self.log("已关闭工具自己打开的浏览器窗口。题目提取完成后这样做更安全。")

    def _on_wipe_toggle(self):
        if self.wipe_login_var.get():
            self.log("已勾选“退出时清空登录状态”：下次打开工具要重新扫码登录学习通。")
        else:
            self.log("退出时不再清空登录状态：那个浏览器窗口会记住学习通登录。")

    # ---------- 一键提取 ----------
    def on_extract(self):
        if self.busy:
            return
        if requests is None:
            messagebox.showerror("缺少依赖", "这台电脑没装 requests 库。\n"
                                 "请双击“一键运行.bat”让它自动安装，或执行：\n"
                                 "pip install requests", parent=self.root)
            return
        groups = (self._manual_groups() if self.manual_var.get()
                  else self._browser_groups())
        if groups:
            self._start_extract(groups)

    def _manual_groups(self):
        """手动模式：校验输入并组装候选来源；不通过时提示用户并返回 None"""
        url = self.url_entry.get().strip()
        cookie = normalize_cookie(self.cookie_entry.get())
        if not url:
            messagebox.showinfo("还差一步", "请先填写“① 网页地址”\n"
                                "（看“新手教程”最后的备用说明）",
                                parent=self.root)
            self.url_entry.focus_set()
            return None
        if not cookie:
            messagebox.showinfo("还差一步", "请先填写“② Cookie”\n"
                                "（看“新手教程”最后的备用说明）",
                                parent=self.root)
            self.cookie_entry.focus_set()
            return None
        if not url.lower().startswith(("http://", "https://")):
            messagebox.showwarning("网址好像不对",
                                   "网址要整行复制浏览器地址栏里的内容，"
                                   "通常以 http:// 或 https:// 开头。",
                                   parent=self.root)
            return None

        # Cookie 是学习通的登录凭证，发给别的域名等于把账号交出去：先确认一次
        host = (urlparse(url).hostname or "").lower()
        if host != "chaoxing.com" and not host.endswith(".chaoxing.com"):
            if not messagebox.askyesno(
                    "网址好像不是学习通的",
                    "这个网址不属于学习通（chaoxing.com）域名：\n\n%s\n\n"
                    "Cookie 相当于你的登录凭证，发错网站可能被盗号。\n"
                    "如果你确认这个网址没问题（比如学校自己的域名），"
                    "点“是”继续；否则请点“否”回去检查网址。" % url,
                    default="no", parent=self.root):
                return None
        return [{"title": "手动填写的网址",
                 "pages": [{"url": url, "cookie": cookie, "html": ""}]}]

    def _browser_groups(self):
        """浏览器模式：从浏览器里读当前打开的页面；拿不到时提示用户并返回 None"""
        if not self.browser.alive:
            if messagebox.askyesno(
                    "还没启动浏览器",
                    "浏览器模式要先打开程序自带的浏览器窗口：\n\n"
                    "在里面登录学习通、点开题目页面，回来直接点提取，"
                    "不用按 F12 也不用复制 Cookie。\n\n"
                    "现在就打开这个窗口吗？",
                    parent=self.root):
                self.on_launch_browser()
            return None
        try:
            groups = self.browser.collect_tabs()
        except BrowserUnavailable as e:
            self._refresh_browser_state()
            messagebox.showwarning(
                "没能读到浏览器",
                "%s\n\n重新点一次“🌐 启动浏览器”就好。" % e, parent=self.root)
            return None
        if not groups:
            messagebox.showinfo("浏览器里还没有页面",
                                "程序打开的那个浏览器窗口里还没有已打开的网页。\n\n"
                                "请在里面登录学习通，点开一次作业/考试/章节测验的题目页面，"
                                "再回来点提取。", parent=self.root)
            return None
        return groups

    def _start_extract(self, groups):
        # 勾选了“自动 AI 补答案”时，先确认 API Key 已填，别白跑一趟
        self.auto_ai_mode = bool(self.auto_ai_var.get())
        if self.auto_ai_mode and not self.ai_key.get().strip():
            messagebox.showinfo(
                "勾选了自动 AI，还差一步",
                "你勾选了“🤖 提取完成后自动用 AI 补答案”，\n"
                "但 ③ 里的 API Key 还是空的，AI 没法工作。\n\n"
                "两个办法任选：\n"
                "① 先在 ③ 填好 API Key（没有的话：到 platform.deepseek.com "
                "注册 → 创建 API Key → 粘贴回来）；\n"
                "② 取消勾选“自动 AI 补答案”，先只提取题库，"
                "以后想补答随时点 ③ 里的按钮。",
                parent=self.root)
            self.ai_key.focus_set()
            return
        if self.auto_ai_mode:
            self._save_ai_settings()  # 先静默记录 AI 设置，供下次启动恢复

        self.questions = []
        self.save_btn.config(state="disabled")
        self._set_busy(True)
        if self.auto_ai_mode:
            self.status_var.set("🚀 开始提取，提取完成后会自动用 AI 补答案…")
            self.log("已勾选“提取完成后自动用 AI 补答案”。")
        else:
            self.status_var.set("🚀 开始提取，请稍等几秒…")
        threading.Thread(target=self._worker,
                         args=(groups,), daemon=True).start()

    def _worker(self, groups):
        """后台线程：逐个页面找题，结果统一用消息队列回主线程"""
        try:
            questions, url, label = harvest_questions(groups, self.msg_q.put)
            if questions:
                self.msg_q.put(("log", "题目来自标签页《%s》：%s" % (label, url)))
                stat = Counter(q["type"] for q in questions)
                self.msg_q.put(("log", "题型分布：" + "，".join(
                    "%s %d题" % (k, v) for k, v in stat.items())))
            self.msg_q.put(("done", questions))
        except Exception as e:
            self.msg_q.put(("error", friendly_fetch_error(e)))

    def _pick_ai_targets(self, questions):
        """按“只补没有答案的题”开关选出待 AI 作答的题下标列表"""
        if self.ai_only_missing.get():
            return [i for i, q in enumerate(questions)
                    if not q.get("correct")]
        return list(range(len(questions)))

    # ---------- 提取完 → 自动衔接 AI 补答 ----------
    def _auto_ai_chain(self, questions):
        """“提取完成后自动 AI 补答案”勾选时的衔接（在消息泵主线程里调用）：
        提取成功 → 直接启动 AI 补答线程，期间保持忙碌态；
        没填 Key / 没有需要补的题 → 退回普通自动保存"""
        key = self.ai_key.get().strip()
        if not key:
            self.auto_ai_mode = False
            self.log("自动 AI 未启动：③ 的 API Key 是空的，先只保存提取结果。")
            self._set_busy(False)
            self._auto_save(questions)
            return
        targets = self._pick_ai_targets(questions)
        if not targets:
            self.auto_ai_mode = False
            self.log("勾选了自动 AI 补答，但每道题都已有答案，无需补答。")
            self._set_busy(False)
            self._auto_save(questions)
            return
        base = _norm_ai_base(self.ai_base.get())
        model = self.ai_model_var.get().strip() or AI_DEFAULT_MODEL
        self._save_ai_settings()  # 静默记录，供下次启动恢复
        self.status_var.set(
            "✅ 提取完成：%d 题；正在自动让 AI 补答案（%d 题），请稍等 1~3 分钟…"
            % (len(questions), len(targets)))
        self.log("自动 AI 补答启动：接口 %s / 模型 %s / 待补 %d 题"
                 % (base, model, len(targets)))
        self.extract_btn.config(text="⏳ 提取完成，正在 AI 补答案…")
        threading.Thread(target=self._ai_worker,
                         args=(base, key, model, targets), daemon=True).start()

    # ---------- AI 设置的本地保存/读取 ----------
    def _config_file(self):
        return os.path.join(local_state_dir(), AI_CONFIG_NAME)

    def _load_ai_settings(self):
        """启动时从 ai_config.json 恢复上次的接口地址/API Key/模型"""
        self._pending_tip = migrate_legacy_state()
        path = self._config_file()
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f) or {}
        except Exception:
            data = {}
        base = (data.get("base") or "").strip()
        key = (data.get("key") or "").strip()
        model = (data.get("model") or "").strip()
        if base:
            self.ai_base.delete(0, "end")
            self.ai_base.insert(0, base)
        if key:
            self.ai_key.delete(0, "end")
            self.ai_key.insert(0, key)
        if model:
            self.ai_model_var.set(model)
        if data:
            self.ai_only_missing.set(bool(data.get("only_missing", True)))
            if "auto_ai" in data:
                self.auto_ai_var.set(bool(data.get("auto_ai")))
            if "wipe_login" in data:
                self.wipe_login_var.set(bool(data.get("wipe_login")))
            if key:
                self.log("已恢复上次保存的 AI 设置（接口 %s / 模型 %s）"
                         % (base or AI_DEFAULT_BASE, model or AI_DEFAULT_MODEL))
                self.log("AI 设置存在这里：%s" % path)
        if self._pending_tip:
            self.log("ℹ %s" % self._pending_tip)
            self._pending_tip = None

    def _save_ai_settings(self):
        """把当前 AI 设置写入本机敏感数据目录里的 ai_config.json；失败时返回错误信息"""
        base = _norm_ai_base(self.ai_base.get())
        data = {
            "base": base,
            "key": self.ai_key.get().strip(),
            "model": self.ai_model_var.get().strip() or AI_DEFAULT_MODEL,
            "only_missing": bool(self.ai_only_missing.get()),
            "auto_ai": bool(self.auto_ai_var.get()),
            "wipe_login": bool(self.wipe_login_var.get()),
        }
        path = self._config_file()
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
        except Exception as e:
            return "保存失败：%s" % e
        return None

    def on_save_ai_settings(self):
        err = self._save_ai_settings()
        if err:
            messagebox.showerror("保存失败", err, parent=self.root)
            return
        path = self._config_file()
        self.log("✔ 已保存 AI 设置 → %s" % path)
        messagebox.showinfo(
            "已保存 💾",
            "你的 AI 设置（接口地址 / API Key / 模型）已保存到本机文件：\n\n%s\n\n"
            "下次打开程序会自动读取，不用重新填写。\n"
            "这个目录不属于桌面/文档，不会被网盘同步走。\n\n"
            "⚠ 文件里有你的 API Key（明文），不要发给别人，"
            "不要把它拷给其他用户。" % path, parent=self.root)

    def _shutdown_browser(self):
        try:
            self.browser.stop()      # 程序自己开的浏览器窗口，一起关掉（可重复调）
        except Exception:
            pass

    def _on_close(self):
        try:
            self._save_ai_settings()  # 关闭时静默保存
        except Exception:
            pass
        self._shutdown_browser()
        if self.wipe_login_var.get():
            self._clear_login_state()
        self.root.destroy()

    def _clear_login_state(self):
        """删掉工具专用浏览器目录（学习通登录态）；浏览器必须先关掉"""
        self._shutdown_browser()
        try:
            self.log("ℹ %s" % clear_login_state())
        except Exception:
            pass

    # ---------- AI 一键补答案 ----------
    def on_ai_answer(self):
        if self.busy:
            return
        if requests is None:
            messagebox.showerror("缺少依赖", "这台电脑没装 requests 库。\n"
                                 "请双击“一键运行.bat”让它自动安装。",
                                 parent=self.root)
            return
        if not self.questions:
            messagebox.showinfo("提示", "请先点击上面的“一键提取题库”，"
                                "再让 AI 补答案。", parent=self.root)
            return
        base = _norm_ai_base(self.ai_base.get())
        key = self.ai_key.get().strip()
        model = self.ai_model_var.get().strip() or AI_DEFAULT_MODEL
        if not key:
            messagebox.showinfo("还差一步",
                                "请先在 ③ 里填 API Key。\n\n"
                                "没有的话：到 platform.deepseek.com 注册→"
                                "创建 API Key→复制回来即可。",
                                parent=self.root)
            self.ai_key.focus_set()
            return

        targets = self._pick_ai_targets(self.questions)
        if not targets:
            messagebox.showinfo("无需补答",
                                "所有题目都已经有答案了。\n\n"
                                "如果想全部让 AI 重新作答，"
                                "请取消勾选“只补没有答案的题”再点一次。",
                                parent=self.root)
            return

        self._save_ai_settings()  # 先记录设置（静默），供下次启动恢复
        self._set_busy(True)
        self.status_var.set("🤖 正在让 AI 作答 %d 题，可能需要 1~3 分钟…"
                            % len(targets))
        self.log("AI 接口：%s   模型：%s   待作答 %d 题"
                 % (base, model, len(targets)))
        threading.Thread(target=self._ai_worker,
                         args=(base, key, model, targets), daemon=True).start()

    def _ai_worker(self, base, api_key, model, targets):
        ok_cnt = 0
        fail_nums = []
        try:
            for start in range(0, len(targets), AI_CHUNK):
                ids = targets[start:start + AI_CHUNK]
                chunk = [{
                    "no": k + 1,
                    "type": self.questions[i]["type"],
                    "stem": self.questions[i]["stem"],
                    "options": self.questions[i]["options"],
                } for k, i in enumerate(ids)]
                self.msg_q.put(("log", "让 AI 作答第 %d~%d 题…"
                                % (ids[0] + 1, ids[-1] + 1)))
                text = ai_chat(base, api_key, model, _build_ai_prompt(chunk))
                answers = _parse_ai_answers(text, len(ids))
                if text:
                    self.msg_q.put(("log", "AI 返回：%s"
                                    % _SPACE_RE.sub(" ", text)[:200]))
                for k, i in enumerate(ids):
                    ans = answers.get(k + 1)
                    if ans:
                        q = self.questions[i]
                        # 和网页抓到的答案用同一套归一（判断题“正确”→A 等）
                        q["correct"] = _normalize_answer(
                            ans, q.get("options"), q.get("type"))
                        q["ai_answer"] = True
                        ok_cnt += 1
                    else:
                        fail_nums.append(i + 1)
            if fail_nums:
                self.msg_q.put(("warn", "下面几题 AI 没给出答案（可再点一次重试）：%s"
                                % "、".join(str(n) for n in fail_nums)))
            self.msg_q.put(("ai_done", ok_cnt))
        except requests.exceptions.Timeout:
            self.msg_q.put(("error", "AI 请求超时（%d 秒无响应）。\n"
                            "请检查接口地址、API Key 或网络后重试。"
                            % AI_TIMEOUT))
        except requests.exceptions.RequestException as e:
            self.msg_q.put(("error", "AI 接口连不上：%s\n请检查 ③ 里的接口地址与网络。"
                            % e))
        except Exception as e:
            self.msg_q.put(("error", "AI 作答失败：%s" % e))

    def _save_ai_result(self):
        """AI 补答完成后，自动另存一份带答案的文件"""
        try:
            path = os.path.join(
                default_output_dir(),
                "学习通题库_AI补答案_%s.txt"
                % datetime.now().strftime("%Y%m%d_%H%M%S"))
            with open(path, "w", encoding="utf-8-sig") as f:
                f.write(build_export_text(self.questions))
        except Exception as e:
            messagebox.showerror("保存失败", str(e), parent=self.root)
            return
        self.log("✔ 已保存带 AI 答案的文件 → %s" % path)
        if messagebox.askyesno(
                "AI 补答完成 🎉",
                "答案已写进题目，并自动保存成新文件：\n\n%s\n\n"
                "要现在打开看看吗？" % path, parent=self.root):
            self._open_file(path)

    # ---------- 自动保存 ----------
    def _auto_save(self, questions):
        try:
            path = os.path.join(
                default_output_dir(),
                "学习通题库_%s.txt"
                % datetime.now().strftime("%Y%m%d_%H%M%S"))
            with open(path, "w", encoding="utf-8-sig") as f:
                f.write(build_export_text(questions))
        except Exception as e:
            self.status_var.set("😥 自动保存失败：%s" % e)
            self.log("✗ 自动保存失败：%s" % e)
            return

        answered = sum(1 for q in questions
                       if q.get("my_answer") or q.get("correct"))
        note = ""
        if answered < len(questions):
            note = "\n（其中有 %d 题为未作答页面，无答案）" % (len(questions) - answered)
        self.status_var.set(
            "✅ 提取完成，共 %d 题！\n文件已自动保存到：\n%s"
            % (len(questions), path))
        self.log("✔ 已自动保存 → %s" % path)
        if messagebox.askyesno(
                "提取完成 🎉",
                "共提取到 %d 题，已自动保存成文件：\n\n%s\n%s\n\n要现在打开看看吗？"
                % (len(questions), path, note),
                parent=self.root):
            self._open_file(path)

    # ---------- 一键清空输入 ----------
    def on_clear_inputs(self):
        if self.busy:
            messagebox.showinfo("提示", "正在处理中，请稍等完成后再清空。",
                                parent=self.root)
            return
        url = self.url_entry.get().strip()
        cookie = self.cookie_entry.get().strip()
        if not url and not cookie:
            messagebox.showinfo("没有可清空的",
                                "① 网址 和 ② Cookie 现在都是空的。",
                                parent=self.root)
            return
        if not messagebox.askyesno("清空确认",
                                   "确定要清空已经输入的\n\n"
                                   "① 网页地址\n② Cookie\n\n吗？",
                                   parent=self.root):
            return
        self.url_entry.delete(0, "end")
        self.cookie_entry.delete(0, "end")
        self.log("已一键清空网址和 Cookie。")
        self.status_var.set("✅ 已清空输入，可粘贴新的网址和 Cookie。")

    # ---------- 手动另存 ----------
    def on_manual_save(self):
        if not self.questions:
            return
        path = filedialog.asksaveasfilename(
            title="另存为", defaultextension=".txt",
            initialfile="学习通题库_%s.txt"
                        % datetime.now().strftime("%Y%m%d_%H%M%S"),
            filetypes=[("文本文件", "*.txt")], parent=self.root)
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8-sig") as f:
                f.write(build_export_text(self.questions))
        except Exception as e:
            messagebox.showerror("保存失败", str(e), parent=self.root)
            return
        self.log("✔ 已另存 → %s" % path)
        messagebox.showinfo("完成", "已保存：\n%s" % path, parent=self.root)

    @staticmethod
    def _open_file(path):
        try:
            if sys.platform.startswith("win"):
                os.startfile(path)  # noqa
            else:
                import subprocess
                subprocess.Popen(["xdg-open", path])
        except Exception:
            pass


def main():
    root = tk.Tk()
    app = BeginnerApp(root)
    # 浏览器窗口是本程序开出来的：不管怎么退出都要收掉，
    # 否则它会一直开着远程调试端口（本机其它进程能借这个端口读到登录状态）
    atexit.register(app._shutdown_browser)
    try:
        root.mainloop()
    finally:
        app._shutdown_browser()


if __name__ == "__main__":
    main()
