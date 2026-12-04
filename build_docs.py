r"""从公开仓的 docs/*.md 生成官网静态文档页。

用法（在 yan-web 目录）：
    python build_docs.py

输入：..\yan-lang\docs\TUTORIAL.md、SPEC.md、..\yan-lang\VERSION
输出：tutorial.html、spec.html、sitemap.xml、robots.txt
只依赖 Python 标准库；生成物直接提交，站点运行时零依赖。

约定：
  * 输出统一 LF（与仓库 .gitattributes 的 eol=lf 一致）；
  * 页面里出现的版本号来自公开仓 VERSION，不手写；
  * Markdown 里的 `<!-- ... -->` 注释行（公开仓用 `doc-check: skip` 标注
    不可编译的示例）不渲染到页面。
"""

import datetime
import io
import os
import re

ROOT = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.normpath(os.path.join(ROOT, "..", "yan-lang"))
SRC = os.path.join(REPO, "docs")
BLOB = "https://github.com/yan-lang-org/yan-lang/blob/main/docs/"

HEAD_RE = re.compile(r"^(#{1,6})\s+(.*)$")
ANCHOR_RE = re.compile(r'\s*<a id="([^"]+)"></a>\s*$')
FENCE_RE = re.compile(r"^\s*```\s*([A-Za-z0-9_+-]*)\s*$")
LIST_ITEM_RE = re.compile(r"^(\s*)(?:(\d+[A-Za-z]?)\.|([-*]))\s+(.*)$")
LIST_RE = re.compile(r"^\s*(\d+[A-Za-z]?\.)\s+(.*)$|^\s*([-*])\s+(.*)$")
RULE_RE = re.compile(r"^\s*---+\s*$")
SEP_RE = re.compile(r"^\s*\|?[\s:|-]+\|?\s*$")
COMMENT_RE = re.compile(r"^\s*<!--.*-->\s*$")

used_ids = set()
headings = []


def read_version():
    path = os.path.join(REPO, "VERSION")
    try:
        return io.open(path, encoding="utf-8").read().strip() or "0.0.0"
    except OSError:
        return "0.0.0"


VERSION = read_version()


def esc(s):
    s = re.sub(r"&(?!(?:#\d+|#x[0-9a-fA-F]+|[A-Za-z][A-Za-z0-9]*);)", "&amp;", s)
    return s.replace("<", "&lt;").replace(">", "&gt;")


# ---------------------------------------------------------------- 语法高亮
# 着色在生成期完成，页面运行时零依赖；类名与 assets/style.css 的 pre .k/.f/... 对齐。
YAN_KEYWORDS = {
    "fn", "let", "mut", "struct", "enum", "use", "impl", "trait",
    "if", "else", "while", "loop", "for", "in", "match", "return",
    "break", "continue", "as", "true", "false", "char", "comptime",
    "defer", "packed", "extern", "unsafe",
}
YAN_TYPES = {
    "i8", "i16", "i32", "i64", "u8", "u16", "u32", "u64",
    "usize", "isize", "f32", "f64", "bool", "str", "String",
    "Vec", "Box", "HashMap", "Option", "Result", "RawPtr",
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
ATTR_RE = re.compile(r"@(?:dll|lib)\b")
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
            # Yan / C 的块注释可以嵌套：只有深度递归归零的那个 */ 才结束注释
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

        if ch == "@":
            m = ATTR_RE.match(code, i)
            if m:
                out.append(span("a", m.group(0)))
                i = m.end()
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


def code_block(code, lang):
    cls = ' class="language-%s"' % esc(lang) if lang else ""
    return (
        '<div class="pre-wrap">'
        '<button class="copy" type="button">复制</button>'
        "<pre><code%s>%s</code></pre>"
        "</div>" % (cls, highlight(code, lang))
    )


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
    s = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", r'<a href="\2">\1</a>', s)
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
    if COMMENT_RE.match(line):
        return True
    if s.startswith(">") or LIST_RE.match(line):
        return True
    if "|" in s and nxt and SEP_RE.match(nxt) and "-" in nxt:
        return True
    return False


# ---------------------------------------------------------------- 列表（缩进嵌套 / 续行 / 项内代码块）
def emit_list(nodes):
    if not nodes:
        return ""
    ordered = all(n["num"] for n in nodes)
    lettered = any(re.match(r"^\d+[A-Za-z]\.", n["num"] or "") for n in nodes)
    items = []
    for n in nodes:
        body = []
        seen_html = False
        for idx, (kind, val) in enumerate(n["parts"]):
            if kind == "html":
                body.append(val)
                seen_html = True
                continue
            if idx == 0 and ordered and lettered:
                # 形如「1a.」的编号不是合法 <ol> 序号，退回 <ul> 并把编号写进正文
                val = n["num"] + " " + val
            rendered = inline(val)
            body.append("<p>%s</p>" % rendered if seen_html else rendered)
        html = "".join(body)
        if n["children"]:
            html += emit_list(n["children"])
        items.append("<li>%s</li>" % html)
    tag = "ol" if ordered and not lettered else "ul"
    return "<%s>%s</%s>" % (tag, "".join(items), tag)


def indent_of(line):
    return len(line) - len(line.lstrip())


def dedent(buf):
    """列表项里的代码块带着列表缩进，去掉公共前缀再高亮。"""
    widths = [indent_of(l) for l in buf if l.strip()]
    cut = min(widths) if widths else 0
    if not cut:
        return "\n".join(buf)
    return "\n".join(l[cut:] if l.strip() else l for l in buf)


def render_list(lines, i, n):
    """收集一段连续列表，返回 (html, 下一行号)。

    公开仓里有四种需要正确处理的情况：
      * 嵌套：`  1.` 挂在 `- ` 下面；
      * 续行：列表项下一行缩进更深、但不是新列表项（SPEC §12 的 `?` 限制）；
      * 项内代码块：缩进的 ``` 围栏属于当前列表项（教程第 1 章的引用块）；
      * 松散列表：列表项之间夹空行。
    """
    flat = []
    cur = None
    while i < n:
        raw = lines[i].rstrip("\r")

        if not raw.strip():
            j = i + 1
            while j < n and not lines[j].strip():
                j += 1
            if j >= n:
                break
            nxt = lines[j].rstrip("\r")
            deeper = cur is not None and indent_of(nxt) > cur["indent"]
            if not (LIST_ITEM_RE.match(nxt) or deeper):
                break
            i = j
            continue

        m = LIST_ITEM_RE.match(raw)
        if m:
            cur = {
                "indent": len(m.group(1)),
                "num": m.group(2),
                "parts": [("text", m.group(4))],
                "children": [],
            }
            flat.append(cur)
            i += 1
            continue

        if cur is None:
            break

        indent = indent_of(raw)
        f = FENCE_RE.match(raw)
        if f and indent > cur["indent"]:
            lang = f.group(1)
            i += 1
            buf = []
            while i < n and not lines[i].strip().startswith("```"):
                buf.append(lines[i].rstrip("\r"))
                i += 1
            i += 1
            cur["parts"].append(("html", code_block(dedent(buf), lang)))
            continue

        if indent > cur["indent"] and not is_block_start(
            raw, lines[i + 1].rstrip("\r") if i + 1 < n else ""
        ):
            text = raw.strip()
            if cur["parts"] and cur["parts"][-1][0] == "text":
                cur["parts"][-1] = ("text", cur["parts"][-1][1] + " " + text)
            else:
                cur["parts"].append(("text", text))
            i += 1
            continue

        break

    root = []
    stack = []
    for node in flat:
        while stack and stack[-1]["indent"] >= node["indent"]:
            stack.pop()
        if stack:
            stack[-1]["children"].append(node)
        else:
            root.append(node)
        stack.append(node)
    return emit_list(root), i


def render(lines):
    out = []
    i = 0
    n = len(lines)

    while i < n:
        line = lines[i].rstrip("\r")

        if not line.strip():
            i += 1
            continue

        if COMMENT_RE.match(line):
            # 公开仓用 HTML 注释标注「这段示例不参与 doc-check」，页面不需要它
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
            out.append(code_block("\n".join(buf), lang))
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

        if LIST_ITEM_RE.match(line):
            html, i = render_list(lines, i, n)
            out.append(html)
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


def page(title, description, url, body, toc, source):
    today = datetime.date.today().isoformat()
    ld = (
        '{"@context":"https://schema.org","@type":"TechArticle",'
        '"headline":"%s","description":"%s","url":"%s",'
        '"inLanguage":"zh-CN","dateModified":"%s",'
        '"softwareVersion":"%s",'
        '"publisher":{"@type":"Organization","name":"砚 Yan"}}'
    ) % (title, description, url, today, VERSION)
    meta = (
        '<p class="doc-meta">本页由 <code>build_docs.py</code> 从公开仓 '
        '<a href="%s%s">docs/%s</a> 生成 · 对应 <b>v%s</b> · '
        '语法以 <a href="spec.html">规范页</a> 为准</p>'
    ) % (BLOB, source, source, VERSION)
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
<meta property="og:image" content="https://yan-lang.org/assets/yan-logo.png">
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
    <a class="hide-sm" href="brand.html">品牌</a>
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
%(meta)s
%(body)s
</main>
</div>
<footer>
  <img src="assets/yan-logo.svg" alt="" width="26" height="26">
  <span>砚 Yan v%(version)s · <a href="index.html">首页</a> ·
  <a href="tutorial.html">教程</a> ·
  <a href="spec.html">规范</a> ·
  <a href="brand.html">品牌</a> ·
  <a href="https://github.com/yan-lang-org/yan-lang">yan-lang</a></span>
</footer>
<script>
(function () {
  var links = [].slice.call(document.querySelectorAll('.toc__nav a'));
  var heads = [].slice.call(document.querySelectorAll('main.doc h2[id]'));
  var drawer = document.querySelector('.toc-mobile');
  if (links.length && heads.length) {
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
  }

  // 代码块复制：与首页同一个交互，页面仍然零依赖
  document.querySelectorAll('.pre-wrap .copy').forEach(function (btn) {
    btn.addEventListener('click', function () {
      var code = btn.parentNode.querySelector('code');
      var text = code ? code.textContent : '';
      var done = function () {
        btn.textContent = '已复制';
        btn.classList.add('done');
        setTimeout(function () { btn.textContent = '复制'; btn.classList.remove('done'); }, 1600);
      };
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).then(done, function () {});
      } else {
        var ta = document.createElement('textarea');
        ta.value = text; document.body.appendChild(ta); ta.select();
        try { document.execCommand('copy'); done(); } catch (e) {}
        document.body.removeChild(ta);
      }
    });
  });
})();
</script>
</body>
</html>
""" % {
        "title": title,
        "desc": description,
        "url": url,
        "ld": ld,
        "body": body,
        "toc": toc,
        "meta": meta,
        "version": VERSION,
    }


def write(name, text):
    # 仓库统一 LF；不要在这里转 CRLF
    io.open(os.path.join(ROOT, name), "w", encoding="utf-8", newline="").write(text)


def main():
    docs = [
        ("TUTORIAL.md", "tutorial.html", "砚 Yan 语言教程",
         "Yan 语言官方教程：从第一个程序到函数、引用、按位访问、struct、enum、Vec、泛型与 trait、FFI 与工程文件。"),
        ("SPEC.md", "spec.html", "砚 Yan 语言规范",
         "Yan 语言规范：当前可编译语法的权威定义，含类型、借用检查、comptime、按位访问、外部函数与 native 后端。"),
    ]
    today = datetime.date.today().isoformat()
    pages = []
    for src, out, title, desc in docs:
        used_ids.clear()
        headings.clear()
        lines = io.open(os.path.join(SRC, src), encoding="utf-8", newline="").read().splitlines()
        body = render(lines)
        toc = build_toc(headings)
        write(out, page(title, desc, "https://yan-lang.org/" + out, body, toc, src))
        pages.append((out, today))

    entries = [("index.html", today), ("brand.html", today)] + pages
    urls = "\n".join(
        "  <url><loc>https://yan-lang.org/%s</loc><lastmod>%s</lastmod></url>" % (p.replace("index.html", ""), d)
        for p, d in entries
    )
    write("sitemap.xml", '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n%s\n</urlset>\n' % urls)
    write("robots.txt", "User-agent: *\nAllow: /\nSitemap: https://yan-lang.org/sitemap.xml\n")
    print("generated (v%s): %s, sitemap.xml, robots.txt" % (
        VERSION, ", ".join(out for _, out, _, _ in docs)))


if __name__ == "__main__":
    main()
