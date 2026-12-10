<#
  connect.ps1 — wire the Lecture Capture MCP into Claude Code and/or Codex.

  Run it from the folder that holds lecture-capture.exe:
      powershell -ExecutionPolicy Bypass -File connect.ps1

  What it does (each step is independent and safe to re-run):
    - Registers lecture-capture.exe as an MCP server named "lecture-capture"
      for Claude Code (user scope) and for Codex (~/.codex/config.toml).
    - Installs the companion "lecture-notes" skill for Claude Code
      (~/.claude/skills/lecture-notes). Codex has no skills system, so this
      step is Claude Code only.

  Flags: -ClaudeOnly  or  -CodexOnly  to limit which agent is configured.
#>
[CmdletBinding()]
param(
    [switch]$ClaudeOnly,
    [switch]$CodexOnly
)

$ErrorActionPreference = 'Continue'
$name = 'lecture-capture'
$exe  = Join-Path $PSScriptRoot 'lecture-capture.exe'

if (-not (Test-Path $exe)) {
    Write-Host "ERROR: lecture-capture.exe not found next to this script ($PSScriptRoot)." -ForegroundColor Red
    Write-Host "Put connect.ps1 in the same folder as the exe and run it again."
    exit 1
}
$doClaude = -not $CodexOnly
$doCodex  = -not $ClaudeOnly
$results  = @()

# ---------------------------------------------------------------- Claude Code
if ($doClaude) {
    $claude = Get-Command claude -ErrorAction SilentlyContinue
    if ($claude) {
        try {
            & claude mcp remove $name -s user 2>$null | Out-Null   # ignore "not found"
            & claude mcp add $name -s user -- "$exe"
            if ($LASTEXITCODE -eq 0) { $results += "Claude Code: MCP '$name' registered (user scope)." }
            else { $results += "Claude Code: 'claude mcp add' exited $LASTEXITCODE — see output above." }
        } catch {
            $results += "Claude Code: failed to run 'claude mcp add' ($_)."
        }
    } else {
        $results += "Claude Code: 'claude' CLI not on PATH. Add manually:  claude mcp add $name -s user -- `"$exe`""
    }

    # Install the lecture-notes skill (location Claude Code auto-discovers)
    $skillSrc = Join-Path $PSScriptRoot 'skills\lecture-notes\SKILL.md'
    if (Test-Path $skillSrc) {
        $skillDst = Join-Path $HOME '.claude\skills\lecture-notes'
        New-Item -ItemType Directory -Force $skillDst | Out-Null
        Copy-Item $skillSrc (Join-Path $skillDst 'SKILL.md') -Force
        $results += "Claude Code: skill 'lecture-notes' installed to $skillDst."
    } else {
        $results += "Claude Code: skill file not found ($skillSrc) — skipped skill install."
    }
}

# ----------------------------------------------------------------------- Codex
if ($doCodex) {
    $codexCfg = Join-Path $HOME '.codex\config.toml'
    # TOML literal string (single quotes) needs no backslash escaping.
    $block = @"
[mcp_servers.$name]
command = '$exe'
args = []
"@
    try {
        if (Test-Path $codexCfg) {
            $content = Get-Content $codexCfg -Raw
            $pattern = '(?ms)^\[mcp_servers\.' + [regex]::Escape($name) + '\].*?(?=^\[|\z)'
            if ($content -match $pattern) {
                $content = [regex]::Replace($content, $pattern, ($block + "`n"))
            } else {
                $content = $content.TrimEnd() + "`n`n" + $block + "`n"
            }
            Set-Content $codexCfg $content -Encoding utf8
        } else {
            New-Item -ItemType Directory -Force (Split-Path $codexCfg) | Out-Null
            Set-Content $codexCfg ($block + "`n") -Encoding utf8
        }
        $results += "Codex: MCP '$name' written to $codexCfg."
    } catch {
        $results += "Codex: failed to update config ($_)."
    }
}

# --------------------------------------------------------------------- summary
Write-Host ""
Write-Host "Lecture Capture MCP — setup summary" -ForegroundColor Cyan
foreach ($r in $results) { Write-Host "  - $r" }
Write-Host ""
Write-Host "Restart Claude Code / Codex to pick up the new server."
Write-Host "First capture downloads the Whisper model (needs internet once); after that it runs offline, CPU-only."
