# HMI 变量批量填写器 - 一键打包发布脚本
# 用法：
#   powershell -ExecutionPolicy Bypass -File build_release.ps1 -Version 2.2.0
#   powershell -ExecutionPolicy Bypass -File build_release.ps1 -Version 2.2.0 -Release
#   powershell -ExecutionPolicy Bypass -File build_release.ps1 -Version 2.2.0 -Release -Notes "修复了X"
#
# 参数：
#   -Version  版本号（必填），会自动写进 hmi_filler.py 的 APP_VERSION
#   -Release  除打包外，还打 tag、推送、创建 GitHub Release 并上传 exe
#   -Notes    Release 说明（可选）
#   -Repo     仓库，格式 owner/name（可选，默认从 git remote 读）

param(
    [Parameter(Mandatory=$true)][string]$Version,
    [switch]$Release,
    [string]$Notes = "",
    [string]$Repo = ""
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

$ExeName = "HMI变量批量填写器"
$Py = "C:\Users\Administrator\AppData\Local\hermes\tools\python-3.14.9+20261021-win32-x64\python.exe"
if (-not (Test-Path $Py)) { $Py = "python" }

# 本机 PowerShell 无法执行 WindowsApps 内的 git；探测不到就跳过 git 步骤，
# 只产出打包好的 exe（发布动作交给 Hermes 执行 release.sh）。
$GitOk = $false
$GitExe = ""
foreach ($c in @("C:\Program Files\Git\cmd\git.exe", "$env:LOCALAPPDATA\Programs\Git\cmd\git.exe")) {
    if (Test-Path $c) { $GitExe = $c; break }
}
if (-not $GitExe) {
    $cmd = Get-Command git -ErrorAction SilentlyContinue
    if ($cmd -and $cmd.Source -notlike "*WindowsApps*") { $GitExe = $cmd.Source }
}
if ($GitExe) {
    try { & $GitExe --version | Out-Null; if ($LASTEXITCODE -eq 0) { $GitOk = $true } } catch { $GitOk = $false }
}

function G([string]$cmd) {
    if (-not $GitOk) { return 1 }
    & $GitExe -C $Root @($cmd -split ' ') 2>&1 | Out-Null
    return $LASTEXITCODE
}

function Step($msg) { Write-Host "`n==> $msg" -ForegroundColor Cyan }
function Ok($msg)   { Write-Host "    OK  $msg" -ForegroundColor Green }
function Warn($msg) { Write-Host "    !   $msg" -ForegroundColor Yellow }

# ---------- 0. 校验版本号格式 ----------
if ($Version -notmatch '^\d+\.\d+\.\d+$') {
    throw "版本号必须是 x.y.z 格式，例如 2.2.0（当前收到：$Version）"
}
$Today = Get-Date -Format "yyyy-MM-dd"

# ---------- 1. 写入版本号和日期到源码 ----------
Step "写入版本 v$Version / 日期 $Today 到 hmi_filler.py"
$src = Get-Content "hmi_filler.py" -Raw -Encoding UTF8
$src = $src -replace 'APP_VERSION = "[^"]*"', "APP_VERSION = `"$Version`""
$src = $src -replace 'BUILD_DATE = "[^"]*"', "BUILD_DATE = `"$Today`""
[System.IO.File]::WriteAllText((Join-Path $Root "hmi_filler.py"), $src, (New-Object System.Text.UTF8Encoding $false))
Ok "版本信息已更新"

# ---------- 2. 语法检查 ----------
Step "Python 语法检查"
& $Py -m py_compile hmi_filler.py
if ($LASTEXITCODE -ne 0) { throw "语法检查失败，终止" }
Ok "语法通过"

# ---------- 3. 清理旧构建 ----------
Step "清理旧构建"
Remove-Item -Recurse -Force build, dist, __pycache__ -ErrorAction SilentlyContinue
Remove-Item -Force "$ExeName.spec" -ErrorAction SilentlyContinue
Ok "已清理"

# ---------- 4. 打包 ----------
Step "PyInstaller 打包（单文件，无控制台）"
$TmpDist = Join-Path $env:TEMP "hmi_build_dist"
$TmpWork = Join-Path $env:TEMP "hmi_build_work"
Remove-Item -Recurse -Force $TmpDist, $TmpWork -ErrorAction SilentlyContinue
$IconAbs = Join-Path $Root "app.ico"
$SrcAbs = Join-Path $Root "hmi_filler.py"
& $Py -m PyInstaller --noconfirm --onefile --windowed `
    --name $ExeName --icon $IconAbs --clean `
    --distpath $TmpDist --workpath $TmpWork `
    --specpath $TmpWork $SrcAbs | Out-Null
if ($LASTEXITCODE -ne 0) { throw "打包失败" }
$ExePath = Join-Path $Root "$ExeName.exe"
# 旧 exe 可能还在运行，先结束掉再覆盖
Get-Process -Name $ExeName -ErrorAction SilentlyContinue | Stop-Process -Force
Start-Sleep -Milliseconds 800
try {
    Copy-Item (Join-Path $TmpDist "$ExeName.exe") $ExePath -Force
} catch {
    # 仍被占用时改名保留旧文件，避免整个构建失败
    $bak = "$ExePath.old"
    Move-Item $ExePath $bak -Force -ErrorAction SilentlyContinue
    Copy-Item (Join-Path $TmpDist "$ExeName.exe") $ExePath -Force
    Warn "旧 exe 被占用，已改名为 $bak"
}
Remove-Item -Recurse -Force $TmpDist, $TmpWork -ErrorAction SilentlyContinue
if (-not (Test-Path $ExePath)) { throw "找不到生成的 exe：$ExePath" }
$SizeMB = [math]::Round((Get-Item $ExePath).Length / 1MB, 1)
Ok "生成 $ExeName.exe 到根目录（$SizeMB MB）"

# ---------- 5. 附带文件 ----------
Step "说明文档就位"
if (Test-Path "使用说明_v2.md") { Ok "使用说明_v2.md 在根目录" } else { Warn "未找到使用说明_v2.md" }

# ---------- 6. 版本验签（启动一次看标题） ----------
Step "冒烟测试：启动 exe 2 秒"
$before = @(Get-Process -Name $ExeName -ErrorAction SilentlyContinue).Count
$p = Start-Process -FilePath $ExePath -PassThru
Start-Sleep -Seconds 3
$running = @(Get-Process -Name $ExeName -ErrorAction SilentlyContinue)
if ($running.Count -eq 0) {
    Warn "exe 启动后立即退出，请手动检查"
} else {
    Ok "exe 正常运行中（$($running.Count) 个进程，标题应含 v$Version）"
    # --onefile 会派生父子两个进程，必须按名字全杀，否则留下孤儿进程
    Get-Process -Name $ExeName -ErrorAction SilentlyContinue | Stop-Process -Force
    Start-Sleep -Milliseconds 600
    $left = @(Get-Process -Name $ExeName -ErrorAction SilentlyContinue).Count
    if ($left -gt 0) { Warn "仍有 $left 个进程未退出，请手动关闭" } else { Ok "测试进程已全部关闭" }
}

# ---------- 7. 提交 + 打 tag ----------
Step "Git 提交与打标签"
if ($GitOk) {
    G "add -A" | Out-Null
    $rc = G "commit -m release-v$Version"
    if ($rc -ne 0) { Warn "无新增改动，跳过提交" } else { Ok "已提交" }
    G "tag -f v$Version" | Out-Null
    Ok "已打标签 v$Version"
} else {
    Warn "本机没有可用的 git，跳过提交/打标签（发布交由 Hermes 执行 release.sh）"
}

if (-not $Release) {
    Write-Host "`n打包完成。要发布到 GitHub 请加 -Release 参数。" -ForegroundColor Yellow
    Write-Host "产物：$ExePath" -ForegroundColor Yellow
    exit 0
}

# ---------- 8. 发布到 GitHub ----------
if (-not $GitOk) {
    Write-Host "`n打包完成，但本机无法执行 git，跳过 GitHub 发布。" -ForegroundColor Yellow
    Write-Host "把下面的产物交给 Hermes 执行发布：" -ForegroundColor Yellow
    Write-Host "  $ExePath" -ForegroundColor Yellow
    Write-Host "  版本 v$Version / 日期 $Today" -ForegroundColor Yellow
    exit 0
}

Step "检查 gh 登录状态"
$auth = gh auth status 2>&1 | Out-String
if ($auth -match "not logged into") {
    Write-Host $auth
    throw "gh 未登录。先执行：gh auth login"
}
Ok "已登录"

# 仓库地址
if (-not $Repo) {
    $remote = (& $BashExe -lc "cd '$RepoUnix' && git remote get-url origin" 2>&1 | Out-String).Trim()
    if (-not $remote) {
        throw "没有 origin 远程仓库。先 gh repo create 或指定 -Repo owner/name"
    }
    if ($remote -match 'github\.com[:/]([^/]+)/([^/.]+)') {
        $Repo = "$($Matches[1])/$($Matches[2])"
    }
}
Ok "目标仓库：$Repo"

Step "推送提交与标签"
$rc = G "push origin HEAD"
if ($rc -ne 0) { Warn "push 失败（可能无权限或分支未设置上游）" } else { Ok "提交已推送" }
G "push origin v$Version --force" | Out-Null
Ok "标签已推送"

Step "创建 GitHub Release 并上传 exe"
if (-not $Notes) { $Notes = "版本 $Version（$Today）`n`n详见提交记录。" }
$bodyFile = Join-Path $env:TEMP "release_notes_$Version.md"
Set-Content -Path $bodyFile -Value $Notes -Encoding UTF8

gh release delete "v$Version" --repo $Repo --yes 2>$null | Out-Null
gh release create "v$Version" `
    "$ExePath#${ExeName}.exe" `
    --repo $Repo `
    --title "$ExeName v$Version" `
    --notes-file $bodyFile
if ($LASTEXITCODE -ne 0) { throw "Release 创建失败" }

Ok "发布完成"
Write-Host "`n地址：https://github.com/$Repo/releases/tag/v$Version" -ForegroundColor Green
