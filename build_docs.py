r"""从公开仓的 docs/*.md 生成官网静态文档页。

用法（在 yan-web 目录）：
    python build_docs.py

输入：..\yan-lang\docs\TUTORIAL.md、SPEC.md
输出：tutorial.html、spec.html、sitemap.xml、robots.txt
只依赖 Python 标准库；生成物直接提交，站点运行时零依赖。
"""

import datetime
import io
import os
import re

ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.normpath(os.path.join(ROOT, "..", "yan-lang", "docs"))

HEAD_RE = re.compile(r"^(#{1,6})\s+(.*)$")
ANCHOR_RE = re.compile(r'\s*<a id="([^"]+)"></a>\s*$')
FENCE_RE = re.compile(r"^\s*```\s*([A-Za-z0-9_+-]*)\s*$")
LIST_RE = re.compile(r"^\s*(\d+[A-Za-z]?\.)\s+(.*)$|^\s*([-*])\s+(.*)$")
RULE_RE = re.compile(r"^\s*---+\s*$")
SEP_RE = re.compile(r"^\s*\|?[\s:|-]+\|?\s*$")

used_ids = set()
headings = []


def esc(s):
    s = re.sub(r"&(?!(?:#\d+|#x[0-9a-fA-F]+|[A-Za-z][A-Za-z0-9]*);)", "&amp;", s)
    return s.replace("<", "&lt;").replace(">", "&gt;")


# ---------------------------------------------------------------- 语法高亮
# 着色在生成期完成，页面运行时零依赖；类名与 assets/style.css 的 pre .k/.f/... 对齐。
YAN_KEYWORDS = {
    "fn", "let", "mut", "struct", "enum", "use", "impl", "trait",
    "if", "else", "while", "loop", "for", "in", "match", "return",
    "break", "continue", "as", "true", "false", "char", "comptime",
    "defer", "packed", "extern",
}
YAN_TYPES = {
    "i8", "i16", "i32", "i64", "u8", "u16", "u32", "u64",
    "usize", "isize", "f32", "f64", "bool", "str", "String",
    "Vec", "Box", "HashMap", "Option", "Result",
}
C_KEYWORDS = {
    "auto", "break", "case", "char", "const", "continue", "default", "do",
    "double", "else", "enum", "extern", "float", "for", "goto", "if",
    "inline", "int", "long", "register", "restrict", "return", "short",
    "signed", "sizeof", "static", "struct", "switch", "typedef", "union",
    "unsigned", "void", "volatile", "while",
}
C_TYPES = {
    "int8_t", "int16_t", "int32_t", "int64_t", "uint8_t", "uint16_t",
    "uint32_t", "uint64_t", "size_t", "uintptr_t", "bool",
}
WORD_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
NUM_RE = re.compile(
    r"0[xX][0-9a-fA-F_]+[A-Za-z0-9_]*"
    r"|0[bB][01_]+[A-Za-z0-9_]*"
    r"|0[oO][0-7_]+[A-Za-z0-9_]*"
    r"|\d[\d_]*(?:\.[\d_]+)?(?:[eE][+-]?\d+)?[A-Za-z0-9_]*"
)
CHAR_RE = re.compile(r"'(?:\\.|[^'\\])'")
WIDTH_TYPE_RE = re.compile(r"[iu]\d+")


def span(cls, text):
    return '<span class="%s">%s</span>' % (cls, esc(text))


def hl(code, keywords, types, line_comment="//", block_comment=True):
    out = []
    i, n = 0, len(code)
    pending = None
    while i < n:
        ch = code[i]

        if block_comment and code.startswith("/*", i):
            # Yan / C 鐨勫潡娉ㄩ噴鍙互宓屽锛氬彧鏈夋繁搴﹀綊闆剁殑閭ｄ釜 */ 鎵嶇粨鏉熸敞閲?
            j = i + 2
            depth = 1
            while j < n and depth:
                if code.startswith("/*", j):
                    depth += 1
                    j += 2
                elif code.startswith("*/", j):
                    depth -= 1
                    j += 2
                else:
                    j += 1
            out.append(span("c", code[i:j]))
            i = j
            continue

        if line_comment and code.startswith(line_comment, i):
            j = code.find("\n", i)
            j = n if j < 0 else j
            out.append(span("c", code[i:j]))
            i = j
            continue

        if ch == '"':
            j = i + 1
            while j < n:
                if code[j] == "\\":
                    j += 2
                    continue
                if code[j] == '"':
                    j += 1
                    break
                j += 1
            out.append(span("s", code[i:j]))
            i = j
            continue

        if ch == "'":
            m = CHAR_RE.match(code, i)
            if m:
                out.append(span("s", m.group(0)))
                i = m.end()
                continue
            out.append("'")
            i += 1
            continue

        if ch.isdigit():
            m = NUM_RE.match(code, i)
            if m:
                out.append(span("n", m.group(0)))
                i = m.end()
                continue

        if ch.isalpha() or ch == "_":
            m = WORD_RE.match(code, i)
            if m:
                word = m.group(0)
                i = m.end()
                if pending:
                    cls, pending = ("f" if pending == "fn" else "t"), None
                elif word in keywords:
                    cls = "k"
                    if word in ("fn", "struct", "enum", "trait"):
                        pending = word
                elif word in types or WIDTH_TYPE_RE.fullmatch(word):
                    cls = "t"
                else:
                    cls = None
                out.append(span(cls, word) if cls else esc(word))
                continue

        out.append(esc(ch))
        i += 1
    return "".join(out)


def highlight(code, lang):
    if lang == "yan":
        return hl(code, YAN_KEYWORDS, YAN_TYPES)
    if lang in ("c", "h", "cpp"):
        return hl(code, C_KEYWORDS, C_TYPES)
    if lang in ("bash", "sh", "shell", "powershell", "ps1"):
        return hl(code, set(), set(), line_comment="#", block_comment=False)
    if lang in ("bat", "cmd"):
        return hl(code, set(), set(), line_comment="::", block_comment=False)
    return esc(code)

def inline(s):
    codes = []
    escaped = []

    def keep_code(m):
        codes.append("<code>" + esc(m.group(1)) + "</code>")
        return "\x00%d\x00" % (len(codes) - 1)

    def keep_escape(m):
        ch = m.group(1)
        escaped.append("&lt;" if ch == "<" else "&gt;" if ch == ">" else ch)
        return "\x01%d\x01" % (len(escaped) - 1)

    s = re.sub(r"`([^`]+)`", keep_code, s)
    s = re.sub(r"\\([\\`*_{}\[\]()#+\-.!<>|])", keep_escape, s)
    s = esc(s)
    s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"\*(.+?)\*", r"<em>\1</em>", s)
    s = re.sub(r"\[([^\]]+)\]\(#([^)]+)\)", r'<a href="#\2">\1</a>', s)
    for i, val in enumerate(escaped):
        s = s.replace("\x01%d\x01" % i, val)
    for i, code in enumerate(codes):
        s = s.replace("\x00%d\x00" % i, code)
    return s


def make_id(text, explicit=None):
    if explicit:
        base = explicit
    else:
        plain = re.sub(r"<[^>]+>", "", text)
        plain = re.sub(r"&[A-Za-z]+;", "", plain)
        base = re.sub(r"[^a-z0-9]+", "-", plain.lower()).strip("-") or "h-%d" % len(used_ids)
    hid = base
    n = 2
    while hid in used_ids:
        hid = "%s-%d" % (base, n)
        n += 1
    used_ids.add(hid)
    return hid


def split_row(line):
    line = line.strip()
    if line.startswith("|"):
        line = line[1:]
    if line.endswith("|") and not line.endswith("\\|"):
        line = line[:-1]
    return [p.strip().replace("\\|", "|") for p in re.split(r"(?<!\\)\|", line)]


def is_block_start(line, nxt):
    s = line.strip()
    if not s:
        return True
    if HEAD_RE.match(line) or RULE_RE.match(line) or FENCE_RE.match(line):
        return True
    if s.startswith(">") or LIST_RE.match(line):
        return True
    if "|" in s and nxt and SEP_RE.match(nxt) and "-" in nxt:
        return True
    return False


def render(lines):
    out = []
    i = 0
    n = len(lines)

    while i < n:
        line = lines[i].rstrip("\r")

        if not line.strip():
            i += 1
            continue

        m = HEAD_RE.match(line)
        if m:
            level = len(m.group(1))
            text = m.group(2).strip()
            explicit = None
            a = ANCHOR_RE.search(text)
            if a:
                explicit = a.group(1)
                text = text[: a.start()].strip()
            if re.sub(r"[`*]", "", text).strip() == "目录":
                # 目录改由侧栏承载，正文里那份不再输出
                i += 1
                while i < n and not lines[i].strip():
                    i += 1
                while i < n and LIST_RE.match(lines[i]):
                    i += 1
                while i < n and not lines[i].strip():
                    i += 1
                if i < n and RULE_RE.match(lines[i]):
                    i += 1
                continue
            hid = make_id(text, explicit)
            headings.append((level, hid, re.sub(r"<[^>]+>", "", inline(text))))
            out.append('<h%d id="%s">%s</h%d>' % (level, hid, inline(text), level))
            i += 1
            continue

        m = FENCE_RE.match(line)
        if m:
            lang = m.group(1)
            i += 1
            buf = []
            while i < n and not lines[i].strip().startswith("```"):
                buf.append(lines[i].rstrip("\r"))
                i += 1
            i += 1
            cls = ' class="language-%s"' % esc(lang) if lang else ""
            out.append("<pre><code%s>%s</code></pre>" % (cls, highlight("\n".join(buf), lang)))
            continue

        if RULE_RE.match(line):
            out.append("<hr>")
            i += 1
            continue

        if line.lstrip().startswith(">"):
            buf = []
            while i < n and lines[i].lstrip().startswith(">"):
                t = lines[i].lstrip()[1:]
                if t.startswith(" "):
                    t = t[1:]
                buf.append(t)
                i += 1
            out.append("<blockquote>" + render(buf) + "</blockquote>")
            continue

        nxt = lines[i + 1].rstrip("\r") if i + 1 < n else ""
        if "|" in line and SEP_RE.match(nxt) and "-" in nxt:
            head = split_row(line)
            i += 2
            rows = []
            while i < n and lines[i].strip() and "|" in lines[i]:
                rows.append(split_row(lines[i]))
                i += 1
            th = "".join("<th>%s</th>" % inline(c) for c in head)
            body = "".join(
                "<tr>" + "".join("<td>%s</td>" % inline(c) for c in row) + "</tr>"
                for row in rows
            )
            out.append("<table><thead><tr>%s</tr></thead><tbody>%s</tbody></table>" % (th, body))
            continue

        m = LIST_RE.match(line)
        if m:
            typ = "ol" if m.group(1) else "ul"
            raw = []
            while i < n:
                mm = LIST_RE.match(lines[i])
                if not mm or ("ol" if mm.group(1) else "ul") != typ:
                    break
                raw.append((mm.group(1), mm.group(2) if mm.group(1) else mm.group(4)))
                i += 1
            if typ == "ol" and any(re.match(r"^\d+[A-Za-z]\.", mk) for mk, _ in raw):
                items = [inline(mk + " " + txt) for mk, txt in raw]
                out.append("<ul>%s</ul>" % "".join("<li>%s</li>" % x for x in items))
            else:
                items = [inline(txt) for _, txt in raw]
                out.append("<%s>%s</%s>" % (
                    typ, "".join("<li>%s</li>" % x for x in items), typ
                ))
            continue

        buf = []
        while i < n and lines[i].strip() and not is_block_start(lines[i], lines[i + 1] if i + 1 < n else ""):
            buf.append(lines[i].strip())
            i += 1
        if buf:
            out.append("<p>" + inline(" ".join(buf)) + "</p>")

    return "\n".join(out)


def build_toc(headings):
    items = [(hid, label) for level, hid, label in headings if level == 2]
    if not items:
        return ""
    links = "\n".join('<a href="#%s">%s</a>' % (hid, label) for hid, label in items)
    return '<nav class="toc__nav">\n%s\n</nav>' % links


def page(title, description, url, body, toc):
    today = datetime.date.today().isoformat()
    ld = (
        '{"@context":"https://schema.org","@type":"TechArticle",'
        '"headline":"%s","description":"%s","url":"%s",'
        '"inLanguage":"zh-CN","dateModified":"%s",'
        '"publisher":{"@type":"Organization","name":"砚 Yan"}}'
    ) % (title, description, url, today)
    return """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>%(title)s</title>
<meta name="description" content="%(desc)s">
<link rel="canonical" href="%(url)s">
<meta name="theme-color" content="#f5f1e6">
<meta property="og:type" content="article">
<meta property="og:site_name" content="砚 Yan">
<meta property="og:locale" content="zh_CN">
<meta property="og:title" content="%(title)s">
<meta property="og:description" content="%(desc)s">
<meta property="og:url" content="%(url)s">
<meta name="twitter:card" content="summary">
<link rel="icon" href="assets/yan-logo.svg" type="image/svg+xml">
<link rel="stylesheet" href="assets/style.css">
<link rel="stylesheet" href="assets/docs.css">
<script type="application/ld+json">%(ld)s</script>
</head>
<body>
<header class="nav">
  <a class="brand" href="index.html">
    <img src="assets/yan-logo.svg" alt="" width="34" height="34">
    <span>砚 <em>Yan</em></span>
  </a>
  <nav>
    <a href="index.html">首页</a>
    <a href="tutorial.html">教程</a>
    <a href="spec.html">规范</a>
    <a class="gh" href="https://github.com/yan-lang-org/yan-lang">GitHub</a>
  </nav>
</header>
<div class="doc-shell">
<details class="toc-mobile">
<summary>目录</summary>
%(toc)s
</details>
<aside class="toc" aria-label="目录">
<p class="toc__title">目录</p>
%(toc)s
</aside>
<main class="doc">
%(body)s
</main>
</div>
<footer>
  <img src="assets/yan-logo.svg" alt="" width="26" height="26">
  <span>砚 Yan · <a href="index.html">首页</a> ·
  <a href="tutorial.html">教程</a> ·
  <a href="spec.html">规范</a> ·
  <a href="https://github.com/yan-lang-org/yan-lang">yan-lang</a></span>
</footer>
<script>
(function () {
  var links = [].slice.call(document.querySelectorAll('.toc__nav a'));
  var heads = [].slice.call(document.querySelectorAll('main.doc h2[id]'));
  var drawer = document.querySelector('.toc-mobile');
  if (!links.length || !heads.length) return;
  function mark() {
    var cur = heads[0], i;
    for (i = 0; i < heads.length; i++) {
      if (heads[i].getBoundingClientRect().top <= 140) cur = heads[i];
    }
    var href = '#' + cur.id;
    links.forEach(function (a) {
      var on = a.getAttribute('href') === href;
      a.classList.toggle('is-current', on);
      if (on) a.setAttribute('aria-current', 'true');
      else a.removeAttribute('aria-current');
    });
  }
  var queued = false;
  window.addEventListener('scroll', function () {
    if (queued) return;
    queued = true;
    requestAnimationFrame(function () { mark(); queued = false; });
  }, { passive: true });
  mark();
  if (drawer) {
    drawer.addEventListener('click', function (e) {
      if (e.target.tagName === 'A') drawer.open = false;
    });
  }
})();
</script>
</body>
</html>
""" % {"title": title, "desc": description, "url": url, "ld": ld, "body": body, "toc": toc}


def write(name, text):
    io.open(os.path.join(ROOT, name), "w", encoding="utf-8", newline="").write(
        text.replace("\n", "\r\n")
    )


def main():
    docs = [
        ("TUTORIAL.md", "tutorial.html", "砚 Yan 语言教程", "Yan 语言官方教程：从第一个程序到函数、引用、按位访问、struct、enum、Vec 与工程文件。"),
        ("SPEC.md", "spec.html", "砚 Yan 语言规范", "Yan 语言规范：当前可编译语法的权威定义，含类型、借用检查、comptime、按位访问与 native 后端。"),
    ]
    today = datetime.date.today().isoformat()
    pages = []
    for src, out, title, desc in docs:
        used_ids.clear()
        headings.clear()
        lines = io.open(os.path.join(SRC, src), encoding="utf-8", newline="").read().splitlines()
        body = render(lines)
        toc = build_toc(headings)
        write(out, page(title, desc, "https://yan-lang.org/" + out, body, toc))
        pages.append((out, today))

    entries = [("index.html", today)] + pages
    urls = "\n".join(
        "  <url><loc>https://yan-lang.org/%s</loc><lastmod>%s</lastmod></url>" % (p.replace("index.html", ""), d)
        for p, d in entries
    )
    write("sitemap.xml", '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n%s\n</urlset>\n' % urls)
    write("robots.txt", "User-agent: *\nAllow: /\nSitemap: https://yan-lang.org/sitemap.xml\n")
    print("generated: " + ", ".join(out for _, out, _, _ in docs) + ", sitemap.xml, robots.txt")


if __name__ == "__main__":
    main()
