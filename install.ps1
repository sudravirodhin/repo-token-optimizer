[CmdletBinding()]
param(
    [switch]$InstallPlugin,
    [string]$TargetDir = '',
    [switch]$DryRun,
    [switch]$Help
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

if ($Help) {
    Write-Output @'
Usage: install.ps1 [-InstallPlugin] [-TargetDir <dir>] [-DryRun] [-Help]

Install the `repo-token-optimizer` skill or Antigravity plugin on Windows.

Parameters:
  -InstallPlugin    Install plugin bundle to ~\.gemini\config\plugins\repo-token-optimizer
  -TargetDir <dir>  Install skill under <dir>\repo-token-optimizer (e.g. .agents\skills or .claude\skills)
  -DryRun           Print planned actions without writing files
  -Help             Show this help message

Default (no target flag): installs global skill to ~\.gemini\config\skills\repo-token-optimizer.
'@
    exit 0
}

$RepoRoot = $PSScriptRoot
$SkillSrc = Join-Path $RepoRoot 'skills\repo-token-optimizer'
$GeminiDir = if (-not [string]::IsNullOrEmpty($env:AGY_GEMINI_DIR)) { $env:AGY_GEMINI_DIR } else { Join-Path $HOME '.gemini' }

$SkillDest = if (-not [string]::IsNullOrEmpty($TargetDir)) {
    Join-Path $TargetDir 'repo-token-optimizer'
}
else {
    Join-Path $GeminiDir 'config\skills\repo-token-optimizer'
}
$PluginDest = Join-Path $GeminiDir 'config\plugins\repo-token-optimizer'

if ($DryRun) {
    Write-Output "Dry run - no files modified:"
    if ($InstallPlugin) {
        Write-Output "  Install plugin: $RepoRoot -> $PluginDest"
    }
    else {
        Write-Output "  Install skill:  $SkillSrc -> $SkillDest"
    }
    exit 0
}

if ($InstallPlugin) {
    if (Test-Path -LiteralPath $PluginDest) {
        Remove-Item -LiteralPath $PluginDest -Recurse -Force
    }
    New-Item -Path (Join-Path $PluginDest 'skills') -ItemType Directory -Force | Out-Null
    foreach ($fn in @('plugin.json', 'README.md', 'LICENSE')) {
        Copy-Item -LiteralPath (Join-Path $RepoRoot $fn) -Destination (Join-Path $PluginDest $fn) -Force
    }
    Copy-Item -LiteralPath (Join-Path $RepoRoot 'assets') -Destination (Join-Path $PluginDest 'assets') -Recurse -Force
    Copy-Item -LiteralPath $SkillSrc -Destination (Join-Path $PluginDest 'skills\repo-token-optimizer') -Recurse -Force
    Write-Output "Installed plugin: $PluginDest"
}
else {
    if (Test-Path -LiteralPath $SkillDest) {
        Remove-Item -LiteralPath $SkillDest -Recurse -Force
    }
    New-Item -Path (Split-Path -Path $SkillDest -Parent) -ItemType Directory -Force | Out-Null
    Copy-Item -LiteralPath $SkillSrc -Destination $SkillDest -Recurse -Force
    Write-Output "Installed skill: $SkillDest"
}
