# File: tools/exe_ui_smoke.ps1
# Purpose: Repeatable Windows-only smoke check for the packaged EXE. Drives the
#          real wizard through UI Automation in demo mode, exports the three
#          Word drafts and verifies that they were written to a temporary
#          Desktop (never the real one).
# Encoding: UTF-8 with BOM (Windows PowerShell 5.1 needs the BOM for Chinese
#           literals such as the window titles and button labels).
<#
.SYNOPSIS
    Runs a packaged-EXE UI smoke check on Windows.

.DESCRIPTION
    Launches dist\民事立案文书助手\民事立案文书助手.exe in demo mode, waits for
    the wizard, fills the demo case, walks the five wizard steps,
    clicks "生成 Word 初稿" and checks that the three expected .docx files exist.

    Each child process uses a unique synthetic profile, with explicit preference
    and encrypted profile paths and no inherited Python source path. Word and
    self-test artifacts are retained in EvidenceRoot for readback and review.

    This script needs an interactive desktop session and is therefore not part
    of CI. It complements, but does not replace, the pytest suite and the
    manual restricted acceptance.

.PARAMETER ExePath
    Optional path to the packaged EXE. Defaults to the build.bat output.

.PARAMETER StartupTimeoutSeconds
    How long to wait for the main wizard window. Defaults to 30 seconds.
.PARAMETER EvidenceRoot
    Parent directory for a new uniquely named synthetic evidence folder.
    Defaults to the current temporary directory; no existing directory is removed.
#>
[CmdletBinding()]
param(
    [string]$ExePath = "",
    [int]$StartupTimeoutSeconds = 30,
    [string]$EvidenceRoot = $env:TEMP
)

$ErrorActionPreference = "Stop"

Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
Add-Type -AssemblyName System.IO.Compression.FileSystem
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
if (-not $ExePath) {
    $ExePath = Join-Path $repoRoot "dist\民事立案文书助手\民事立案文书助手.exe"
}
if (-not (Test-Path $ExePath)) {
    throw "找不到 EXE：$ExePath。请先在仓库根目录运行 build.bat。"
}
$ExePath = (Resolve-Path $ExePath).Path
$runRoot = Join-Path ([System.IO.Path]::GetFullPath($EvidenceRoot)) ('cfa-exe-validation-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $runRoot | Out-Null
Write-Host "本轮虚构验收材料目录：$runRoot"
Write-Host "EXE SHA256：$((Get-FileHash -LiteralPath $ExePath -Algorithm SHA256).Hash.ToLowerInvariant())"

function Set-IsolatedEnvironment($startInfo, [string]$testHome) {
    $startInfo.EnvironmentVariables["USERPROFILE"] = $testHome
    $startInfo.EnvironmentVariables["HOME"] = $testHome
    $startInfo.EnvironmentVariables["CFA_PREFS_PATH"] = Join-Path $testHome "preferences.json"
    $startInfo.EnvironmentVariables["CFA_PROFILES_PATH"] = Join-Path $testHome "profiles.cfprofiles"
    $startInfo.EnvironmentVariables["QT_QPA_PLATFORM"] = "windows"
    $startInfo.EnvironmentVariables.Remove("PYTHONPATH")
    $startInfo.EnvironmentVariables.Remove("PYTHONHOME")
}

function Get-DocxText([string]$Path) {
    $archive = [System.IO.Compression.ZipFile]::OpenRead($Path)
    try {
        $entry = $archive.GetEntry("word/document.xml")
        if ($null -eq $entry) {
            throw "DOCX 缺少 word/document.xml：$Path"
        }
        $reader = New-Object System.IO.StreamReader($entry.Open())
        try {
            $xmlText = $reader.ReadToEnd()
        } finally {
            $reader.Dispose()
        }
    } finally {
        $archive.Dispose()
    }
    [xml]$xml = $xmlText
    $ns = New-Object System.Xml.XmlNamespaceManager($xml.NameTable)
    $ns.AddNamespace("w", "http://schemas.openxmlformats.org/wordprocessingml/2006/main")
    $nodes = $xml.SelectNodes("//w:t", $ns)
    return (($nodes | ForEach-Object { $_.InnerText }) -join "")
}

function Get-TopWindows([int]$processId) {
    $cond = New-Object System.Windows.Automation.PropertyCondition(
        [System.Windows.Automation.AutomationElement]::ProcessIdProperty, $processId)
    return [System.Windows.Automation.AutomationElement]::RootElement.FindAll(
        [System.Windows.Automation.TreeScope]::Children, $cond)
}

function Wait-MainWindow([System.Diagnostics.Process]$process, [int]$seconds) {
    $deadline = (Get-Date).AddSeconds($seconds)
    while ((Get-Date) -lt $deadline) {
        if ($process.HasExited) {
            throw "EXE 在启动阶段退出，退出码 $($process.ExitCode)。"
        }
        foreach ($window in (Get-TopWindows $process.Id)) {
            if ($window.Current.ClassName -eq "LawsuitWizard") {
                return $window
            }
        }
        Start-Sleep -Milliseconds 500
    }
    throw "主窗口在 $seconds 秒内未出现。"
}

function Find-Button($root, [string]$name) {
    $cond = New-Object System.Windows.Automation.AndCondition(
        (New-Object System.Windows.Automation.PropertyCondition(
            [System.Windows.Automation.AutomationElement]::NameProperty, $name)),
        (New-Object System.Windows.Automation.PropertyCondition(
            [System.Windows.Automation.AutomationElement]::ControlTypeProperty,
            [System.Windows.Automation.ControlType]::Button)))
    return $root.FindFirst([System.Windows.Automation.TreeScope]::Descendants, $cond)
}

function Invoke-Button($root, [string]$name) {
    $element = Find-Button $root $name
    if ($null -eq $element) {
        throw "找不到按钮：$name"
    }
    if (-not $element.Current.IsEnabled) {
        throw "按钮当前不可用：$name"
    }
    $element.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke()
    Write-Host "  点击：$name"
}

function Show-VisibleButtons($window) {
    $names = @()
    $all = $window.FindAll([System.Windows.Automation.TreeScope]::Descendants,
        [System.Windows.Automation.Condition]::TrueCondition)
    foreach ($element in $all) {
        if ($element.Current.ControlType.ProgrammaticName -eq 'ControlType.Button' -and
            -not $element.Current.IsOffscreen) {
            $names += $element.Current.Name
        }
    }
    Write-Host "  可见按钮：$($names -join ' | ')"
}

function Clear-Notices($main) {
    # Message boxes are transient children of the wizard, so they are found in
    # its subtree rather than as top-level windows.
    for ($round = 1; $round -le 5; $round++) {
        $cond = New-Object System.Windows.Automation.PropertyCondition(
            [System.Windows.Automation.AutomationElement]::ClassNameProperty, "QMessageBox")
        $boxes = $main.FindAll([System.Windows.Automation.TreeScope]::Descendants, $cond)
        if ($boxes.Count -eq 0) {
            return
        }
        foreach ($box in $boxes) {
            Write-Host "  对话框：$($box.Current.Name)"
            $button = Find-Button $box "确认覆盖"
            if ($null -eq $button) {
                $button = Find-Button $box "确定"
            }
            if ($null -eq $button -or -not $button.Current.IsEnabled) {
                throw "无法关闭对话框：$($box.Current.Name)"
            }
            $button.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke()
            Start-Sleep -Seconds 1
        }
    }
}

function Invoke-SmokeScenario {
    param(
        [string]$Name,
        [string]$DemoArguments,
        [int]$ExpectedDocumentCount = 3,
        [string[]]$ExpectedDocumentKeywords = @("起诉状", "证据清单", "送达地址确认书"),
        [string]$TextDocumentPattern = "*民事起诉状*",
        [string[]]$ExpectedPhrases = @(),
        [string[]]$ForbiddenPhrases = @()
    )

    $testHome = Join-Path $runRoot $Name
    New-Item -ItemType Directory -Force -Path (Join-Path $testHome "Desktop") | Out-Null

    $process = $null
    $passed = $false
    try {
        Write-Host "[$Name] EXE：$ExePath"
        Write-Host "[$Name] 临时 USERPROFILE：$testHome"

        $startInfo = New-Object System.Diagnostics.ProcessStartInfo
        $startInfo.FileName = $ExePath
        $startInfo.Arguments = $DemoArguments
        $startInfo.WorkingDirectory = Split-Path $ExePath
        $startInfo.UseShellExecute = $false
        Set-IsolatedEnvironment $startInfo $testHome
        $process = [System.Diagnostics.Process]::Start($startInfo)
        Write-Host "[$Name] PID：$($process.Id)"

        $main = Wait-MainWindow $process $StartupTimeoutSeconds
        if ($main.Current.Name -cne "民事立案文书助手") {
            throw "主窗口标题不符合预期：$($main.Current.Name)"
        }
        Write-Host "主窗口：$($main.Current.Name)"
        Show-VisibleButtons $main

        # Party cards are created only when the party page is first shown, so the
        # demo fill is run twice: once for the claim pages, then again after the
        # party page has been visited.
        Invoke-Button $main "一键填写测试数据"
        Start-Sleep -Seconds 2
        Clear-Notices $main

        Invoke-Button $main "下一步"
        Start-Sleep -Seconds 2
        Clear-Notices $main
        Invoke-Button $main "下一步"
        Start-Sleep -Seconds 2
        Clear-Notices $main

        Invoke-Button $main "上一步"
        Start-Sleep -Seconds 1
        Invoke-Button $main "上一步"
        Start-Sleep -Seconds 1
        Clear-Notices $main

        Invoke-Button $main "一键填写测试数据"
        Start-Sleep -Seconds 2
        Clear-Notices $main
        Show-VisibleButtons $main

        for ($step = 1; $step -le 5; $step++) {
            $main = Wait-MainWindow $process $StartupTimeoutSeconds
            Clear-Notices $main
            Invoke-Button $main "下一步"
            Start-Sleep -Seconds 2
            Clear-Notices $main
        }

        $main = Wait-MainWindow $process $StartupTimeoutSeconds
        Invoke-Button $main "生成 Word 初稿"

        $documents = @()
        $deadline = (Get-Date).AddSeconds(20)
        while ((Get-Date) -lt $deadline) {
            Clear-Notices $main
            $documents = @(Get-ChildItem (Join-Path $testHome "Desktop") -Recurse -File `
                -Filter *.docx -ErrorAction SilentlyContinue)
            if ($documents.Count -ge $ExpectedDocumentCount) {
                break
            }
            Start-Sleep -Seconds 1
        }

        if ($documents.Count -ne $ExpectedDocumentCount) {
            throw "期望生成 $ExpectedDocumentCount 份文书，实际 $($documents.Count) 份。"
        }
        foreach ($keyword in $ExpectedDocumentKeywords) {
            if (-not ($documents | Where-Object { $_.Name -like "*$keyword*" })) {
                throw "缺少文书：$keyword"
            }
        }

        if ($ExpectedPhrases.Count -gt 0 -or $ForbiddenPhrases.Count -gt 0) {
            $textDocument = $documents |
                Where-Object { $_.Name -like $TextDocumentPattern } |
                Select-Object -First 1
            if ($null -eq $textDocument) {
                throw "找不到用于文本校验的文书：$TextDocumentPattern"
            }
            $text = Get-DocxText $textDocument.FullName
            foreach ($phrase in $ExpectedPhrases) {
                if (-not $text.Contains($phrase)) {
                    throw "文书 $($textDocument.Name) 缺少预期内容：$phrase"
                }
            }
            foreach ($phrase in $ForbiddenPhrases) {
                if ($text.Contains($phrase)) {
                    throw "文书 $($textDocument.Name) 含不应出现的措辞：$phrase"
                }
            }
            if ($ExpectedPhrases.Count -gt 0) {
                Write-Host "  文书文本校验：$($ExpectedPhrases -join ' / ')"
            }
            if ($ForbiddenPhrases.Count -gt 0) {
                Write-Host "  排除措辞校验：$($ForbiddenPhrases -join ' / ')"
            }
        }

        foreach ($document in $documents) {
            Write-Host "  生成：$($document.Name)（$($document.Length) 字节）"
        }
        $process.Refresh()
        $qtModules = @($process.Modules | Where-Object { $_.ModuleName -match '^Qt6.*\.dll$' } | ForEach-Object {$_.ModuleName.ToLowerInvariant()} | Sort-Object -Unique)
        $allowed = @('qt6core.dll','qt6gui.dll','qt6network.dll','qt6widgets.dll')
        if ($qtModules.Count -eq 0 -or @($qtModules | Where-Object {$_ -notin $allowed}).Count -gt 0) {
            throw "Unexpected or unobservable Qt runtime dependencies: $($qtModules -join ',')"
        }
        Write-Host "RUNTIME_QT[$Name]=$($qtModules -join ',')"
        $modulePaths = @($process.Modules | Where-Object { $_.ModuleName -match '^Qt6.*\.dll$|^qwindows\.dll$' } | ForEach-Object {$_.FileName})
        $modulePaths | Set-Content -LiteralPath (Join-Path $testHome "qt-loaded-module-paths.txt") -Encoding UTF8
        Write-Host "PASS[$Name]：EXE 启动、五步向导及 $ExpectedDocumentCount 份文书均正常。"
        $passed = $true
    } catch {
        Write-Host "FAIL[$Name]：$($_.Exception.Message)" -ForegroundColor Red
    } finally {
        if ($null -ne $process -and -not $process.HasExited) {
            $process.Kill()
            $process.WaitForExit()
        }
        Write-Host "保留本轮虚构验收材料：$testHome"
    }

    if ($passed) {
        return 0
    }
    return 1
}

function Invoke-PackagedSelfTest {
    $testHome = Join-Path $runRoot "self-test"
    New-Item -ItemType Directory -Force -Path $testHome | Out-Null
    $resultPath = Join-Path $testHome "result.json"
    $process = $null
    try {
        Write-Host "[packaged-self-test] EXE：$ExePath"
        $startInfo = New-Object System.Diagnostics.ProcessStartInfo
        $startInfo.FileName = $ExePath
        $startInfo.Arguments = "--self-test --self-test-output `"$resultPath`""
        $startInfo.WorkingDirectory = Split-Path $ExePath
        $startInfo.UseShellExecute = $false
        Set-IsolatedEnvironment $startInfo $testHome
        $process = [System.Diagnostics.Process]::Start($startInfo)
        Write-Host "[packaged-self-test] PID：$($process.Id)"

        if (-not $process.WaitForExit(60000)) {
            throw "打包自检在 60 秒内未结束。"
        }
        if ($process.ExitCode -ne 0) {
            throw "打包自检退出码为 $($process.ExitCode)。"
        }
        if (-not (Test-Path $resultPath)) {
            throw "打包自检没有生成结果文件。"
        }

        $result = Get-Content $resultPath -Raw | ConvertFrom-Json
        if (-not $result.ok) {
            throw "打包自检结果为失败。"
        }
        if (-not $result.draft.ok) {
            throw "草稿保存／恢复自检失败。"
        }
        if (-not $result.labour.ok -or $result.labour.state_count -ne 9) {
            throw "劳动九状态切换自检失败。"
        }
        if (-not $result.child_support.ok -or -not $result.child_support.route_to_evidence_ok) {
            throw "抚养费草稿与路由自检失败。"
        }

        Write-Host "  草稿保存／恢复：PASS（剩余本金 $($result.draft.remaining_principal)，还款记录 $($result.draft.repayment_rows) 条）"
        Write-Host "  劳动九状态切换：PASS（$($result.labour.state_count)/9）"
        Write-Host "  抚养费草稿自检：PASS（schema v$($result.child_support.schema_version)，实付记录 $($result.child_support.payment_rows) 条，路由回放通过）"
        Write-Host "PASS[packaged-self-test]：草稿、劳动九状态与抚养费草稿自检通过。"
        return 0
    } catch {
        Write-Host "FAIL[packaged-self-test]：$($_.Exception.Message)" -ForegroundColor Red
        return 1
    } finally {
        if ($null -ne $process -and -not $process.HasExited) {
            $process.Kill()
            $process.WaitForExit()
        }
        Write-Host "保留本轮虚构验收材料：$testHome"
    }
}

$results = @()
$results += Invoke-SmokeScenario -Name "default" -DemoArguments "--demo" -ExpectedPhrases @()
$results += Invoke-PackagedSelfTest
$results += Invoke-SmokeScenario -Name "loan-repayment" `
    -DemoArguments "--demo --demo-loan-repayment" `
    -ExpectedPhrases @("剩余借款本金", "还款情况如下", "2024-01-10", "35000")
$results += Invoke-SmokeScenario -Name "labor-pre-filing" `
    -DemoArguments "--demo --demo-labor-status not_applied" `
    -ExpectedDocumentCount 2 `
    -ExpectedDocumentKeywords @("劳动仲裁申请书", "证据清单") `
    -TextDocumentPattern "*劳动仲裁申请书*" `
    -ExpectedPhrases @(
        "劳 动 仲 裁 申 请 书",
        "申请人：",
        "被申请人：",
        "仲裁请求：",
        "裁决被申请人向申请人支付欠付工资",
        "北京市朝阳区劳动人事争议仲裁委员会"
    ) `
    -ForbiddenPhrases @("人民法院", "诉讼请求", "本案诉讼费")
$results += Invoke-SmokeScenario -Name "labor-non-final" `
    -DemoArguments "--demo --demo-labor-status non_final_award" `
    -ExpectedPhrases @("非终局仲裁裁决书", "北京市朝阳区人民法院")

if ($results -contains 1) {
    exit 1
}
Write-Host "PASS：全部 EXE 冒烟场景通过。"
exit 0
