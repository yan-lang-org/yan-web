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


def esc(s):
    s = re.sub(r"&(?!(?:#\d+|#x[0-9a-fA-F]+|[A-Za-z][A-Za-z0-9]*);)", "&amp;", s)
    return s.replace("<", "&lt;").replace(">", "&gt;")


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
            hid = make_id(text, explicit)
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
            out.append("<pre><code%s>%s</code></pre>" % (cls, esc("\n".join(buf))))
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


def page(title, description, url, body):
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
<main class="doc">
%(body)s
</main>
<footer>
  <img src="assets/yan-logo.svg" alt="" width="26" height="26">
  <span>砚 Yan · <a href="index.html">首页</a> ·
  <a href="tutorial.html">教程</a> ·
  <a href="spec.html">规范</a> ·
  <a href="https://github.com/yan-lang-org/yan-lang">yan-lang</a></span>
</footer>
</body>
</html>
""" % {"title": title, "desc": description, "url": url, "ld": ld, "body": body}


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
        lines = io.open(os.path.join(SRC, src), encoding="utf-8", newline="").read().splitlines()
        body = render(lines)
        write(out, page(title, desc, "https://yan-lang.org/" + out, body))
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
