#Requires -Version 7

param(
    [Parameter(Mandatory = $true)]
    [string]$Prompt,

    [string]$OutputDir = ".\logs\codex-runs",

    [int]$MaxEvents = 80,

    [ValidateSet("inspect", "edit", "full")]
    [string]$PermissionProfile = "inspect",

    [ValidateSet("read-only", "workspace-write", "danger-full-access")]
    [string]$Sandbox = "",

    [string]$Model = "",

    [string]$Reasoning = "",

    [int]$LiveRefreshSeconds = 4,

    [switch]$SkipGitRepoCheck,

    [switch]$NoLiveIndex,

    [switch]$DryRun
)

$ErrorActionPreference = "Stop"
$utf8NoBom = [System.Text.UTF8Encoding]::new($false)
[Console]::OutputEncoding = $utf8NoBom
$OutputEncoding = $utf8NoBom
Write-Warning "invoke-codex-traced.ps1 is deprecated and keeps Windows advisory sandbox behavior. Use: python .\scripts\invoke_codex_traced.py --prompt `"YOUR TASK`""

$repoRoot = Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")
$visualizer = Join-Path $repoRoot "scripts\visualize_codex_jsonl.py"
$uiRenderer = Join-Path $repoRoot "scripts\render_codex_trace_ui.py"
$resolvedOutputDir = if ([System.IO.Path]::IsPathRooted($OutputDir)) {
    $OutputDir
} else {
    Join-Path $repoRoot $OutputDir
}

New-Item -ItemType Directory -Force -Path $resolvedOutputDir | Out-Null

function Get-RepoRelativePath {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Root,

        [Parameter(Mandatory = $true)]
        [string]$Path
    )

    $rootFull = [System.IO.Path]::GetFullPath($Root)
    $pathFull = [System.IO.Path]::GetFullPath($Path)
    if (-not $rootFull.EndsWith([System.IO.Path]::DirectorySeparatorChar)) {
        $rootFull += [System.IO.Path]::DirectorySeparatorChar
    }

    $rootUri = [Uri]$rootFull
    $pathUri = [Uri]$pathFull
    return [Uri]::UnescapeDataString($rootUri.MakeRelativeUri($pathUri).ToString()).Replace("/", "\")
}

function Get-GitStatusPath {
    param([Parameter(Mandatory = $true)][string]$Line)

    if ($Line.Length -lt 4) {
        return ""
    }

    $rawPath = $Line.Substring(3)
    if ($rawPath -match " -> ") {
        $rawPath = ($rawPath -split " -> ", 2)[1]
    }
    if ($rawPath.StartsWith('"') -and $rawPath.EndsWith('"') -and $rawPath.Length -gt 1) {
        $rawPath = $rawPath.Substring(1, $rawPath.Length - 2)
    }

    return $rawPath.Replace("\", "/")
}

function Test-IgnoredStatusLine {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Line,

        [string]$TraceOutputPrefix
    )

    $statusPath = Get-GitStatusPath -Line $Line
    if ([string]::IsNullOrWhiteSpace($statusPath)) {
        return $false
    }

    if ($TraceOutputPrefix) {
        if ($statusPath -eq $TraceOutputPrefix -or $statusPath.StartsWith("$TraceOutputPrefix/")) {
            return $true
        }
    }

    if ($statusPath -match "(^|/)__pycache__(/|$)" -or $statusPath.EndsWith(".pyc")) {
        return $true
    }

    return $false
}

function Get-GitStatusSnapshot {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Root,

        [string]$TraceOutputPrefix
    )

    try {
        $insideWorkTree = (& git -C $Root rev-parse --is-inside-work-tree 2>$null) -join ""
        if ($LASTEXITCODE -ne 0 -or $insideWorkTree.Trim() -ne "true") {
            return $null
        }

        $statusLines = & git -C $Root status --porcelain=v1 --untracked-files=all 2>$null
        if ($LASTEXITCODE -ne 0) {
            return $null
        }

        $filtered = @()
        foreach ($line in $statusLines) {
            if (-not (Test-IgnoredStatusLine -Line $line -TraceOutputPrefix $TraceOutputPrefix)) {
                $filtered += $line
            }
        }
        return $filtered
    } catch {
        return $null
    }
}

function Join-StatusLines {
    param([AllowNull()][string[]]$Lines)

    if ($null -eq $Lines) {
        return $null
    }
    if ($Lines.Count -eq 0) {
        return ""
    }
    return (($Lines | Sort-Object) -join [Environment]::NewLine)
}

function Format-StatusBlock {
    param([AllowNull()][string[]]$Lines)

    if ($null -eq $Lines) {
        return "_Unavailable_"
    }
    if ($Lines.Count -eq 0) {
        return "_No user workspace changes outside trace outputs._"
    }

    return ('```text' + [Environment]::NewLine + ($Lines -join [Environment]::NewLine) + [Environment]::NewLine + '```')
}

function Write-PermissionReport {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Path,

        [Parameter(Mandatory = $true)]
        [string]$Profile,

        [Parameter(Mandatory = $true)]
        [string]$EffectiveSandbox,

        [AllowNull()][string[]]$BeforeStatus,

        [AllowNull()][string[]]$AfterStatus,

        [Parameter(Mandatory = $true)]
        [string]$GuardResult
    )

    $content = @(
        "# Codex Trace Permission Report",
        "",
        ("- Permission profile: ``{0}``" -f $Profile),
        ("- Effective sandbox: ``{0}``" -f $EffectiveSandbox),
        ("- Guard result: ``{0}``" -f $GuardResult),
        "- Guard scope: compares git status before/after, excluding trace output files and Python cache files.",
        "",
        "## Before",
        "",
        (Format-StatusBlock -Lines $BeforeStatus),
        "",
        "## After",
        "",
        (Format-StatusBlock -Lines $AfterStatus),
        ""
    ) -join [Environment]::NewLine

    [System.IO.File]::WriteAllText($Path, $content, $utf8NoBom)
}

function Update-LiveTraceIndex {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Renderer,

        [Parameter(Mandatory = $true)]
        [string]$OutputDir,

        [Parameter(Mandatory = $true)]
        [string]$IndexPath,

        [Parameter(Mandatory = $true)]
        [int]$RefreshSeconds
    )

    $sources = @(
        Get-ChildItem -LiteralPath $OutputDir -Filter "codex-run-*.jsonl" -File -ErrorAction SilentlyContinue |
            Sort-Object LastWriteTime, Name |
            Select-Object -ExpandProperty FullName
    )
    if ($sources.Count -eq 0) {
        return $false
    }

    & python $Renderer @sources -o $IndexPath --live --refresh-seconds $RefreshSeconds *> $null
    return ($LASTEXITCODE -eq 0)
}

$timestamp = Get-Date -Format "yyyyMMdd-HHmmss-fff"
$baseName = "codex-run-$timestamp"
$jsonlPath = Join-Path $resolvedOutputDir "$baseName.jsonl"
$finalPath = Join-Path $resolvedOutputDir "$baseName-final.md"
$reportPath = Join-Path $resolvedOutputDir "$baseName-trace.md"
$uiPath = Join-Path $resolvedOutputDir "index.html"
$permissionPath = Join-Path $resolvedOutputDir "$baseName-permission.md"
$liveRefreshSeconds = [Math]::Max(1, $LiveRefreshSeconds)

$effectiveSandbox = $Sandbox
if (-not $effectiveSandbox) {
    switch ($PermissionProfile) {
        "inspect" { $effectiveSandbox = "danger-full-access" }
        "edit" { $effectiveSandbox = "danger-full-access" }
        "full" { $effectiveSandbox = "danger-full-access" }
    }
}

$effectivePrompt = $Prompt
if ($PermissionProfile -eq "inspect") {
    $effectivePrompt = @"
Permission profile: inspect. Do not modify files or persistent state. You may run local read/analysis commands. Do not read secrets unless explicitly requested. If the task requires edits, report that instead of making the change.

$Prompt
"@
} elseif ($PermissionProfile -eq "edit") {
    $effectivePrompt = @"
Permission profile: edit. Only modify files inside the current repository unless the user explicitly asks for a broader target. Do not perform destructive git operations, publish, install system software, edit secrets, or change user/system settings. If the task requires broader permission, report that instead of doing it.

$Prompt
"@
} elseif ($PermissionProfile -eq "full") {
    $effectivePrompt = @"
Permission profile: full. Perform only the requested task. Avoid destructive operations unless they are explicitly requested.

$Prompt
"@
}

$traceOutputPrefix = Get-RepoRelativePath -Root $repoRoot -Path $resolvedOutputDir
$traceOutputPrefix = $traceOutputPrefix.Replace("\", "/").TrimEnd("/")
if ($traceOutputPrefix.StartsWith("..")) {
    $traceOutputPrefix = ""
}
$gitStatusBefore = Get-GitStatusSnapshot -Root $repoRoot -TraceOutputPrefix $traceOutputPrefix

$extraCodexArgs = @()
if ($effectiveSandbox) {
    $extraCodexArgs += @("--sandbox", $effectiveSandbox)
}
if ($Model) {
    $extraCodexArgs += @("--model", $Model)
}
if ($Reasoning) {
    $extraCodexArgs += @("-c", "model_reasoning_effort=`"$Reasoning`"")
}
if ($SkipGitRepoCheck) {
    $extraCodexArgs += "--skip-git-repo-check"
}

$codexCommand = @(
    "exec",
    "--json",
    "--output-last-message",
    $finalPath
) + $extraCodexArgs + @($effectivePrompt)

if ($DryRun) {
    [pscustomobject]@{
        CodexCommand = "codex " + ($codexCommand -join " ")
        PermissionProfile = $PermissionProfile
        EffectiveSandbox = $effectiveSandbox
        JsonlPath = $jsonlPath
        FinalMessagePath = $finalPath
        TraceReportPath = $reportPath
        TraceUiPath = $uiPath
        PermissionReportPath = $permissionPath
        LiveIndex = -not $NoLiveIndex
        LiveRefreshSeconds = $liveRefreshSeconds
        Visualizer = $visualizer
        UiRenderer = $uiRenderer
    } | Format-List
    exit 0
}

Write-Host "Starting traced Codex exec..."
Write-Host "JSONL: $jsonlPath"
Write-Host "Final message: $finalPath"
Write-Host "Trace report: $reportPath"
Write-Host "Trace UI: $uiPath"
Write-Host "Live index: $(-not $NoLiveIndex)"
Write-Host "Permission profile: $PermissionProfile ($effectiveSandbox)"

if (Test-Path -LiteralPath $jsonlPath) {
    Remove-Item -LiteralPath $jsonlPath -Force
}

$lastLiveRender = (Get-Date).AddSeconds(-1 * $liveRefreshSeconds)
& codex @codexCommand | ForEach-Object {
    $line = [string]$_
    if ($line.Trim().Length -gt 0) {
        $capturedAt = (Get-Date).ToUniversalTime().ToString("o")
        try {
            $event = $line | ConvertFrom-Json -ErrorAction Stop
            $event | Add-Member -NotePropertyName "_captured_at" -NotePropertyValue $capturedAt -Force
            $outLine = $event | ConvertTo-Json -Compress -Depth 100
        } catch {
            $outLine = $line
        }
        [System.IO.File]::AppendAllText($jsonlPath, $outLine + [Environment]::NewLine, $utf8NoBom)
        Write-Output $outLine
        if (-not $NoLiveIndex -and ((Get-Date) - $lastLiveRender).TotalSeconds -ge $liveRefreshSeconds) {
            [void](Update-LiveTraceIndex -Renderer $uiRenderer -OutputDir $resolvedOutputDir -IndexPath $uiPath -RefreshSeconds $liveRefreshSeconds)
            $lastLiveRender = Get-Date
        }
    }
}
$codexExitCode = $LASTEXITCODE

if (Test-Path -LiteralPath $jsonlPath) {
    Write-Host "Rendering trace report..."
    & python $visualizer $jsonlPath -o $reportPath --max-events $MaxEvents
    if ($LASTEXITCODE -ne 0) {
        Write-Host "Trace rendering failed with exit code $LASTEXITCODE."
    }
    if (-not $NoLiveIndex) {
        Write-Host "Rendering trace UI index..."
        $indexRendered = Update-LiveTraceIndex -Renderer $uiRenderer -OutputDir $resolvedOutputDir -IndexPath $uiPath -RefreshSeconds $liveRefreshSeconds
        if (-not $indexRendered) {
            Write-Host "Trace UI index rendering failed."
        }
    }
} else {
    Write-Host "No JSONL file was created; skipping trace rendering."
}

$gitStatusAfter = Get-GitStatusSnapshot -Root $repoRoot -TraceOutputPrefix $traceOutputPrefix
$beforeComparable = Join-StatusLines -Lines $gitStatusBefore
$afterComparable = Join-StatusLines -Lines $gitStatusAfter
$guardResult = if ($null -eq $beforeComparable -or $null -eq $afterComparable) {
    "unavailable"
} elseif ($beforeComparable -eq $afterComparable) {
    "unchanged"
} else {
    "changed"
}
Write-PermissionReport -Path $permissionPath -Profile $PermissionProfile -EffectiveSandbox $effectiveSandbox -BeforeStatus $gitStatusBefore -AfterStatus $gitStatusAfter -GuardResult $guardResult
Write-Host "Permission report: $permissionPath"
if ($PermissionProfile -eq "inspect" -and $guardResult -eq "changed") {
    Write-Host "WARNING: inspect profile detected workspace changes outside trace outputs."
}

Write-Host "Traced Codex exec finished with exit code $codexExitCode."
exit $codexExitCode
