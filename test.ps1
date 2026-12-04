# 校验官网内容：
#   1. index.html 里含 fn main 的 <pre><code> 块 —— 原样编译并运行，比对期望输出；
#   2. 其余代码块（"三十秒上手"的命令）—— 检查引用的 examples\*.yan 是否存在；
#   3. 标了 data-check="skip" 的块（工程文件示例，需要工程目录）—— 只检查它依赖的 lib/build.yan；
#   4. 页面完整性 —— 本地资源引用都存在、文档页含 0.12.0 的新章节锚点。
# 用法：powershell -ExecutionPolicy Bypass -File test.ps1 [-Yan <yan.exe 路径>]
param([string]$Yan = '')

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
if (-not $Yan) { $Yan = Join-Path $root '..\yan-lang\bin\yan.exe' }
if (-not (Test-Path $Yan)) {
    Write-Host "找不到编译器：$Yan（用 -Yan 指定）" -ForegroundColor Red
    exit 2
}
$Yan = (Resolve-Path $Yan).Path
$repo = Join-Path $root '..\yan-lang'

$html = Get-Content -Raw -Encoding UTF8 (Join-Path $root 'index.html')
$blocks = @([regex]::Matches($html, '(?s)<pre><code([^>]*)>(.*?)</code></pre>') |
    ForEach-Object { @{ attrs = $_.Groups[1].Value; body = $_.Groups[2].Value } })

# 期望输出按「含 fn main 的程序块」出现顺序排列；页面增删程序块时同步改这里
$expect = @(
    @{ name = 'fib + 数组求和';          lines = @('fib(20) = 6765, sum = 108') },
    @{ name = '引用（& / &mut）';        lines = @('20 10', '15') },
    @{ name = '按位访问（寄存器字段）';  lines = @('5', '41928') },
    @{ name = 'comptime 常量 + 条件编译'; lines = @('1024 KB', 'wide build') },
    @{ name = 'FFI（@dll + unsafe）';    lines = @('2^10 = 1024') }
)

$fail = 0
$progIdx = 0
$tmp = Join-Path $env:TEMP ('yanweb-test-' + [guid]::NewGuid().ToString('N').Substring(0, 8))
New-Item -ItemType Directory (Join-Path $tmp 'build') -Force | Out-Null

foreach ($b in $blocks) {
    $code = [System.Net.WebUtility]::HtmlDecode(($b.body -replace '<[^>]+>', '')).Trim()

    if ($b.attrs -match 'data-check="skip"') {
        # 跳过编译，但确认它依赖的工程库真的在公开仓里
        if ($code -match 'use\s+lib::build' -and -not (Test-Path (Join-Path $repo 'lib\build.yan'))) {
            $fail++
            Write-Host 'FAIL  跳过块依赖的 lib\build.yan 不在公开仓里' -ForegroundColor Red
        } else {
            Write-Host 'ok    跳过块（data-check=skip，依赖的工程库在）' -ForegroundColor Green
        }
        continue
    }

    if ($code -match 'fn main') {
        $exp = $expect[$progIdx]
        $progIdx++
        $file = Join-Path $tmp ("sample$progIdx.yan")
        # 必须无 BOM：Windows PowerShell 的 -Encoding UTF8 会加 BOM，Yan 的词法器会报 E0001
        [System.IO.File]::WriteAllText($file, $code, (New-Object System.Text.UTF8Encoding $false))

        Push-Location $tmp
        $out = & $Yan run $file 2>&1
        $rc = $LASTEXITCODE
        Pop-Location

        $text = ($out | ForEach-Object { "$_" }) -join "`n"
        $stdout = @($out | ForEach-Object { "$_" } | Where-Object { $_ -notmatch '^native: ' -and $_.Trim() -ne '' })
        $broken = $text -match 'error\[|超出 M4|不支持|语义分析失败'
        $miss = @($exp.lines | Where-Object { $stdout -notcontains $_ })

        if ($rc -ne 0 -or $broken -or $miss.Count -gt 0) {
            $fail++
            Write-Host ("FAIL  {0}" -f $exp.name) -ForegroundColor Red
            if ($rc -ne 0) { Write-Host "      退出码 $rc" }
            if ($miss.Count -gt 0) { Write-Host ("      缺少输出行：{0}" -f ($miss -join ' / ')) }
            Write-Host ($text -replace '(?m)^', '      ')
        } else {
            Write-Host ("ok    {0}  →  {1}" -f $exp.name, ($stdout -join ' | ')) -ForegroundColor Green
        }
    } else {
        $files = @([regex]::Matches($code, 'examples\\[\w.\-]+\.yan') | ForEach-Object { $_.Value })
        $gone = @($files | Where-Object { -not (Test-Path (Join-Path $repo $_)) })
        if ($gone.Count -gt 0) {
            $fail++
            Write-Host ("FAIL  命令块：引用了不存在的文件 {0}" -f ($gone -join ', ')) -ForegroundColor Red
        } else {
            Write-Host ("ok    命令块（{0} 个示例文件都在）" -f $files.Count) -ForegroundColor Green
        }
    }
}

if ($progIdx -ne $expect.Count) {
    $fail++
    Write-Host ("FAIL  页面上有 {0} 个程序块，断言表里是 {1} 个" -f $progIdx, $expect.Count) -ForegroundColor Red
}

# ---------------------------------------------------------------- 页面完整性
$pages = @('index.html', 'identity.html', 'tutorial.html', 'spec.html')
$assets = @()
foreach ($p in $pages) {
    $t = Get-Content -Raw -Encoding UTF8 (Join-Path $root $p)
    $assets += @([regex]::Matches($t, '(?:src|href)="(assets/[^"#?]+)"') | ForEach-Object { $_.Groups[1].Value })
}
$assets = @($assets | Sort-Object -Unique)
$gone = @($assets | Where-Object { -not (Test-Path (Join-Path $root $_)) })
if ($gone.Count -gt 0) {
    $fail++
    Write-Host ("FAIL  页面引用了不存在的资源：{0}" -f ($gone -join ', ')) -ForegroundColor Red
} else {
    Write-Host ("ok    资源引用（{0} 个文件都在）" -f $assets.Count) -ForegroundColor Green
}

$anchors = @(
    @{ page = 'tutorial.html'; id = 'ch-21' },
    @{ page = 'tutorial.html'; id = 'ch-22' },
    @{ page = 'tutorial.html'; id = 'app-d' },
    @{ page = 'spec.html';     id = 'sec-7a' },
    @{ page = 'spec.html';     id = 'sec-14a' },
    @{ page = 'spec.html';     id = 'sec-18' }
)
foreach ($a in $anchors) {
    $t = Get-Content -Raw -Encoding UTF8 (Join-Path $root $a.page)
    if ($t -notmatch ('id="{0}"' -f [regex]::Escape($a.id))) {
        $fail++
        Write-Host ("FAIL  {0} 缺少锚点 #{1}（文档页可能没重新生成）" -f $a.page, $a.id) -ForegroundColor Red
    }
}
if ($fail -eq 0) { Write-Host ("ok    文档页锚点（{0} 个）" -f $anchors.Count) -ForegroundColor Green }

Remove-Item -Recurse -Force $tmp -ErrorAction SilentlyContinue

Write-Host ''
if ($fail -gt 0) { Write-Host "$fail 处失败" -ForegroundColor Red; exit 1 }
Write-Host '全部通过' -ForegroundColor Green
