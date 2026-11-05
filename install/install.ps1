#requires -Version 7.0
[CmdletBinding()]
param(
    [ValidateSet('Both', 'Codex', 'Claude')]
    [string]$Tool = 'Both',
    [switch]$Uninstall,
    [string]$BrainLinkPath = (Join-Path $HOME '.brain'),
    [string]$CodexDirectory = $(if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $HOME '.codex' }),
    [string]$ClaudeDirectory = $(if ($env:CLAUDE_CONFIG_DIR) { $env:CLAUDE_CONFIG_DIR } else { Join-Path $HOME '.claude' })
)

$ErrorActionPreference = 'Stop'
$brain = Split-Path $PSScriptRoot -Parent
$source = Join-Path $brain 'BRAIN.md'
$legacySource = Join-Path $brain 'AGENTS.md'
if (-not [IO.File]::Exists($source)) { throw "Missing brain instructions: $source" }

function Set-BrainDirectory {
    $linkPath = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($BrainLinkPath)
    $record = Join-Path $brain 'original/brain-link.txt'
    $item = Get-Item -LiteralPath $linkPath -Force -ErrorAction Ignore
    $comparison = if ($IsWindows) { [StringComparison]::OrdinalIgnoreCase } else { [StringComparison]::Ordinal }
    $ownedTarget = $item -and $item.LinkType -eq 'SymbolicLink' -and
        [IO.Path]::GetFullPath($item.Target, (Split-Path $linkPath -Parent)).Equals($brain, $comparison)
    if ([IO.File]::Exists($record) -and -not [IO.File]::ReadAllText($record).Equals($linkPath, $comparison)) {
        throw "Directory link record belongs to another path. See $record"
    }
    if ($Uninstall) {
        if (-not [IO.File]::Exists($record)) { return }
        # Keep the shared alias while either registered tool still points to this brain.
        foreach ($name in 'codex', 'claude') {
            $destination = Join-Path $brain "original/$name/destination.txt"
            if ([IO.File]::Exists($destination)) {
                $path = [IO.File]::ReadAllText($destination)
                $instruction = Get-Item -LiteralPath $path -Force -ErrorAction Ignore
                if ($instruction -and $instruction.LinkType -eq 'SymbolicLink' -and
                    ([IO.Path]::GetFullPath($instruction.Target, (Split-Path $path -Parent)).Equals($source, $comparison) -or
                     [IO.Path]::GetFullPath($instruction.Target, (Split-Path $path -Parent)).Equals($legacySource, $comparison))) {
                    Write-Output "Retaining shared brain directory link at $linkPath"
                    return
                }
            }
        }
        if ($item -and -not $ownedTarget) { throw "Directory link changed at $linkPath. Leaving it intact." }
        if ($ownedTarget) { [IO.Directory]::Delete($linkPath) }
        [IO.File]::Delete($record)
        return
    }
    if ($item) {
        if (-not $ownedTarget) { throw "Existing path at $linkPath is not this brain's directory symlink. Leaving it intact." }
        Write-Output "Brain directory already linked at $linkPath"
        return
    }
    New-Item -ItemType SymbolicLink -Path $linkPath -Target $brain | Out-Null
    [IO.File]::WriteAllText($record, $linkPath)
    Write-Output "Brain directory linked at $linkPath"
}

function Set-BrainInstruction([string]$name, [string]$directory, [string]$filename) {
    $directory = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($directory)
    $path = Join-Path $directory $filename
    $backupDir = Join-Path $brain "original/$name"
    $record = Join-Path $backupDir 'destination.txt'
    $backup = Join-Path $backupDir $filename
    $absent = Join-Path $backupDir 'originally-absent'
    $comparison = if ($IsWindows) { [StringComparison]::OrdinalIgnoreCase } else { [StringComparison]::Ordinal }
    if ($path.Equals($source, $comparison) -or $directory.StartsWith("$brain$([IO.Path]::DirectorySeparatorChar)original", $comparison)) {
        throw "Invalid instruction destination: $path"
    }
    $item = Get-Item -LiteralPath $path -Force -ErrorAction Ignore
    $ourLink = $false
    $legacyLink = $false
    if ($item -and ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        $legacyLink = $item.LinkType -eq 'SymbolicLink' -and [IO.Path]::GetFullPath($item.Target, $directory).Equals($legacySource, $comparison)
        $ourLink = $legacyLink -or ($item.LinkType -eq 'SymbolicLink' -and [IO.Path]::GetFullPath($item.Target, $directory).Equals($source, $comparison))
        if (-not $ourLink) { throw "Existing link at $path belongs to another target. Leaving it intact." }
    } elseif ($item -and $item.PSIsContainer) { throw "Expected a file at $path" }

    $registered = [IO.File]::Exists($record)
    if ($registered -and ([IO.File]::Exists($backup) -eq [IO.File]::Exists($absent))) {
        throw "Incomplete or inconsistent original state in $backupDir"
    }
    if ($registered -and -not [IO.File]::ReadAllText($record).Equals($path, $comparison)) {
        throw "The saved $name backup belongs to another destination. See $record"
    }
    if ($Uninstall -and -not $ourLink) {
        Write-Output "$name has no brain link at $path. Left intact."
        return
    }
    if ($ourLink -and -not $registered) { throw "Cannot establish original state for $path. Missing $record" }
    if ($ourLink -and -not $legacyLink -and -not $Uninstall) { Write-Output "$name already linked at $path"; return }
    if (-not $Uninstall -and $registered -and -not $ourLink) {
        $hadOriginal = [IO.File]::Exists($backup)
        if ($hadOriginal -ne [bool]$item -or ($hadOriginal -and
            (Get-FileHash -LiteralPath $backup).Hash -ne (Get-FileHash -LiteralPath $path).Hash)) {
            throw "Current instructions differ from the saved original. Review $path and $backupDir before reinstalling."
        }
    }

    [void][IO.Directory]::CreateDirectory($directory)
    $temp = Join-Path $directory ('.brain-' + [guid]::NewGuid())
    try {
        if ($Uninstall) {
            if ([IO.File]::Exists($backup)) {
                [IO.File]::Copy($backup, $temp)
                [IO.File]::Move($temp, $path, $true)
            } else { [IO.File]::Delete($path) }
            Write-Output "$name restored at $path"
            return
        }
        # Check symlink support before changing the original instruction file.
        New-Item -ItemType SymbolicLink -Path $temp -Target $source | Out-Null
        if (-not $registered) {
            if ([IO.Directory]::Exists($backupDir)) { throw "Unrecognized backup at $backupDir" }
            $stage = Join-Path $brain ('original/.stage-' + [guid]::NewGuid())
            [void][IO.Directory]::CreateDirectory($stage)
            try {
                if ($item) { [IO.File]::Copy($path, (Join-Path $stage $filename)) }
                else { [IO.File]::WriteAllText((Join-Path $stage 'originally-absent'), '') }
                [IO.File]::WriteAllText((Join-Path $stage 'destination.txt'), $path)
                [IO.Directory]::Move($stage, $backupDir)
            } finally {
                if ([IO.Directory]::Exists($stage)) {
                    [IO.File]::Delete((Join-Path $stage $filename))
                    [IO.File]::Delete((Join-Path $stage 'destination.txt'))
                    [IO.File]::Delete((Join-Path $stage 'originally-absent'))
                    [IO.Directory]::Delete($stage)
                }
            }
        }
        [IO.File]::Move($temp, $path, [bool]$item)
        Write-Output "$name linked at $path"
    } finally { [IO.File]::Delete($temp) }
}

if (-not $Uninstall) {
    foreach ($folder in 'original', 'archive/worklog', 'worklog') {
        [void][IO.Directory]::CreateDirectory((Join-Path $brain $folder))
    }
    $guide = Join-Path $brain 'worklog/README.md'
    if (-not [IO.File]::Exists($guide)) { [IO.File]::Copy((Join-Path $PSScriptRoot 'worklog-template.md'), $guide) }
    $timestamp = Join-Path $brain 'last_update'
    if (-not [IO.File]::Exists($timestamp)) { [IO.File]::Open($timestamp, 'CreateNew').Dispose() }
    Set-BrainDirectory
}
if ($Tool -in 'Both', 'Codex') { Set-BrainInstruction 'codex' $CodexDirectory 'AGENTS.md' }
if ($Tool -in 'Both', 'Claude') { Set-BrainInstruction 'claude' $ClaudeDirectory 'CLAUDE.md' }
if ($Uninstall) { Set-BrainDirectory }
