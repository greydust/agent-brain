#requires -Version 7.0
param([string]$ResultPath)
$ErrorActionPreference = 'Stop'
try {
    $testRoot = Join-Path ([IO.Path]::GetTempPath()) ('brain-install-' + [guid]::NewGuid())
    $repo = Join-Path $testRoot 'brain'
    [void][IO.Directory]::CreateDirectory($repo)
    Copy-Item -LiteralPath $PSScriptRoot -Destination $repo -Recurse
    Copy-Item -LiteralPath (Join-Path (Split-Path $PSScriptRoot -Parent) 'BRAIN.md') -Destination $repo
    $installer = Join-Path $repo 'install/install.ps1'
    $alias = Join-Path $testRoot '.brain'
    $codex = Join-Path $testRoot 'codex'
    $claude = Join-Path $testRoot 'claude'
    [void][IO.Directory]::CreateDirectory($codex)
    $original = Join-Path $codex 'AGENTS.md'
    [IO.File]::WriteAllText($original, 'Original instructions')
    $options = @{ BrainLinkPath = $alias; CodexDirectory = $codex; ClaudeDirectory = $claude }
    & $installer @options
    & $installer @options
    if ((Get-Item -LiteralPath $alias).LinkTarget -ne $repo) { throw 'Wrong directory target' }
    if ((Get-FileHash (Join-Path $alias 'BRAIN.md')).Hash -ne (Get-FileHash (Join-Path $repo 'BRAIN.md')).Hash) { throw 'Alias content mismatch' }
    # Simulate registered links to the old target, including a missing old file.
    foreach ($destination in $original, (Join-Path $claude 'CLAUDE.md')) {
        [IO.File]::Delete($destination)
        New-Item -ItemType SymbolicLink -Path $destination -Target (Join-Path $repo 'AGENTS.md') | Out-Null
    }
    & $installer @options
    & $installer @options
    foreach ($destination in $original, (Join-Path $claude 'CLAUDE.md')) {
        if ((Get-Item -LiteralPath $destination).LinkTarget -ne (Join-Path $repo 'BRAIN.md')) { throw 'Legacy link not migrated' }
    }
    & $installer @options -Uninstall -Tool Codex
    if (-not (Test-Path -LiteralPath $alias)) { throw 'Shared alias removed too early' }
    if ([IO.File]::ReadAllText($original) -ne 'Original instructions') { throw 'Original not restored' }
    & $installer @options -Uninstall -Tool Claude
    if (Get-Item -LiteralPath $alias -Force -ErrorAction Ignore) { throw 'Owned alias remained' }
    if (-not (Test-Path (Join-Path $repo 'BRAIN.md'))) { throw 'Checkout was removed' }
    [void][IO.Directory]::CreateDirectory($alias)
    try { & $installer @options; throw 'Collision accepted' }
    catch { if ($_.Exception.Message -notlike 'Existing path at*') { throw } }
    [IO.Directory]::Delete($alias)
    New-Item -ItemType SymbolicLink -Path $alias -Target $repo | Out-Null
    & $installer @options
    & $installer @options -Uninstall
    if ((Get-Item -LiteralPath $alias).LinkTarget -ne $repo) { throw 'Preexisting alias removed' }
    [IO.Directory]::Delete($alias)
    $result = "PASS: install, repeat install, legacy link migration, alias access, partial uninstall, full uninstall, collision protection, and preexisting alias preservation. Temporary fixtures at $testRoot"
    if ($ResultPath) { [IO.File]::WriteAllText($ResultPath, $result) }
    Write-Output $result
} catch {
    if ($ResultPath) { [IO.File]::WriteAllText($ResultPath, "FAIL: $_") }
    throw
}
