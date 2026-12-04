# 砚 Yan 官网（yan-web）

Yan 语言的门面站点。**站点运行时纯静态**：没有服务端、没有外部依赖、没有外部字体；
文档页由 `build_docs.py` 离线生成后直接提交，`index.html` 双击就能看。

## 文件

```
index.html           首页（语义化 HTML，内联无脚本依赖）
tutorial.html        教程页（由公开仓 TUTORIAL.md 生成）
spec.html            规范页（由公开仓 SPEC.md 生成）
identity.html           形象页：标识 / 三色 / 字体 / 吉祥物「墨灵」（零脚本）
assets/style.css     墨 / 宣纸 / 朱砂 三色，系统字体
assets/docs.css      文档页排版（表格 / 引用 / 代码块 / 复制按钮）
assets/yan-logo.svg  主图标（与 yan-web、yan-lang 用同一份）
assets/yan-logo.png  主图标位图（og:image）
assets/yan-mark-mono.svg  单色标
assets/logo/         横版字标 / 朱砂印 / 墨灵简笔标 / 社交卡片源文件 + 设计说明 README
assets/mascot/       吉祥物素材 12 张 webp + 角色设定 README
build_docs.py        从公开仓 Markdown 生成两页文档 + sitemap/robots
sitemap.xml          站点地图
robots.txt           指向 sitemap
_headers             站点响应头（安全头 + CSP）
serve.bat            本地预览（python -m http.server 8080）
test.ps1             示例代码与页面完整性校验
```

## 本地预览

```bat
serve.bat          :: 然后打开 http://localhost:8080
```

## 示例代码校验

页面里的代码块不是装饰：`test.ps1` 把 `index.html` 的每个 `<pre><code>` 抽出来，

- 含 `fn main` 的**原样编译运行并比对期望输出**；
- 命令块检查它引用的 `examples\*.yan` 确实存在；
- 标了 `data-check="skip"` 的块（工程文件示例，需要工程目录）只检查它依赖的 `lib/build.yan`；
- 最后检查所有页面引用的 `assets/*` 都存在、文档页含 0.12.0 的新章节锚点。

```bat
powershell -ExecutionPolicy Bypass -File test.ps1
```

改了页面代码块就要同步 `test.ps1` 顶部的 `$expect` 断言表 —— 否则脚本会报「块数与断言表不符」。

## 文档页生成

`yan-lang` 公开仓的 `docs/TUTORIAL.md` / `docs/SPEC.md` 是唯一内容源，版本号取自公开仓 `VERSION`。
每次公开仓同步后，在本目录运行：

```bat
python build_docs.py
```

脚本用标准库把两篇 Markdown 渲染成 `tutorial.html` / `spec.html`，
并刷新 `sitemap.xml` 和 `robots.txt`；生成物提交进仓库，站点本身不需要构建步骤。

生成器处理的几件事（都是公开仓文档里真实出现的形态）：

- 标题上的 `<a id="...">` 显式锚点保留，正文里的「目录」由侧栏承载；
- `<!-- doc-check: skip -->` 这类 HTML 注释行不渲染到页面；
- 列表支持缩进嵌套、续行、项内代码块；
- 代码块右上角带复制按钮，着色在生成期完成（`yan` / `c` / `bash` / `bat` / `powershell`）；
- 输出统一 LF。

## 部署

线上：**https://yan-lang.org**

| 项 | 值 |
| --- | --- |
| 框架预设 | None（纯静态） |
| 根目录 | 本目录 |
| 构建命令 | **留空** |
| 输出目录 | `.` |
| 生产分支 | `main` |

把仓库连到静态托管平台，按上表填即可；推送到 `main` 自动发布。
也可以直接上传本目录，`_headers` 会一起生效。

`_headers` 只放安全头与 CSP，缓存用平台默认值。

## 改内容时的三条约束

1. **三色封顶**：`#1a1a1a` 墨 / `#f5f1e6` 宣纸 / `#c8322b` 朱砂。加第四色就是设计走偏。
2. **不引外部资源**：不引 CDN、不引 Google Fonts（大陆访问会卡，且破坏"零依赖"的一致性）。
3. **文案以 `yan-lang` 公开仓为准**：`docs/SPEC.md` 是语法权威，`TUTORIAL.md` 是教程；
   首页只做"三十秒说清它是什么"，文档页由 `build_docs.py` 从公开仓生成，不手抄规范细节。

形象素材的用法与禁忌见 [`assets/logo/README.md`](./assets/logo/README.md) 与
[`assets/mascot/README.md`](./assets/mascot/README.md)。
