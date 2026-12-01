[CmdletBinding()]
param(
    [ValidateSet('office', 'pdf')]
    [string]$Runtime = 'office',
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$RuntimeArguments
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

$skillRoot = Split-Path -Parent $PSScriptRoot
. (Join-Path $PSScriptRoot 'runtime-root.ps1')
$manifestName = if ($Runtime -eq 'pdf') { 'pdf-runtime-manifest.json' } else { 'runtime-manifest.json' }
$manifest = Get-Content -LiteralPath (Join-Path $skillRoot (Join-Path 'references' $manifestName)) -Raw -Encoding UTF8 | ConvertFrom-Json
$architecture = [Runtime.InteropServices.RuntimeInformation]::OSArchitecture.ToString().ToLowerInvariant()
$platform = switch ($architecture) { 'x64' { 'win-x64' } 'arm64' { 'win-arm64' } default { throw "Unsupported Windows architecture: $architecture" } }
$entry = $manifest.platforms.PSObject.Properties[$platform]
if ($null -eq $entry) { throw "The pinned runtime does not support $platform." }
$runtimeRoot = Resolve-OfficeAssistantRuntimeRoot -SkillRoot $skillRoot
$executable = Join-Path $runtimeRoot (Join-Path ([string]$manifest.id) (Join-Path ([string]$manifest.version) (Join-Path $platform ([string]$entry.Value.fileName))))
if (-not (Test-Path -LiteralPath $executable -PathType Leaf)) {
    throw "Pinned runtime is not installed: $executable"
}
& $executable @RuntimeArguments
exit $LASTEXITCODE
