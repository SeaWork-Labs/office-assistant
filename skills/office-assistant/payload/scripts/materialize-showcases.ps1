[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$DestinationDirectory
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

function Get-Sha256([byte[]]$Bytes) {
    $sha = [Security.Cryptography.SHA256]::Create()
    try { return ([Convert]::ToHexString($sha.ComputeHash($Bytes))).ToLowerInvariant() }
    finally { $sha.Dispose() }
}

function Assert-SafeEntry([string]$Name) {
    if ([string]::IsNullOrWhiteSpace($Name) -or $Name.Contains('\') -or [IO.Path]::IsPathRooted($Name)) {
        throw "Unsafe showcase archive entry: '$Name'."
    }
    $parts = $Name.Split('/')
    if ($parts | Where-Object { $_ -eq '' -or $_ -eq '.' -or $_ -eq '..' }) {
        throw "Unsafe showcase archive entry: '$Name'."
    }
    if ($Name.Contains(':')) { throw "Unsafe showcase archive entry: '$Name'." }
}

$skillRoot = Split-Path -Parent $PSScriptRoot
$packRoot = Join-Path $skillRoot 'assets\showcases\v1'
$manifestPath = Join-Path $packRoot 'resource-pack.json'
if (-not (Test-Path -LiteralPath $manifestPath -PathType Leaf)) { throw 'The showcase resource manifest is missing.' }
$manifest = Get-Content -LiteralPath $manifestPath -Raw -Encoding UTF8 | ConvertFrom-Json
if ($manifest.schemaVersion -ne 1 -or $manifest.format -ne 'office-showcases-zip-base64-v1') {
    throw 'The showcase resource manifest format is unsupported.'
}
$payloadPath = Join-Path $packRoot ([string]$manifest.payload)
$envelope = Get-Content -LiteralPath $payloadPath -Raw -Encoding UTF8
$parts = $envelope -split "\r?\n\r?\n", 2
if ($parts.Count -ne 2 -or $parts[0].Trim() -ne 'OFFICE_SHOWCASE_PACK_BASE64_V1') {
    throw 'The showcase resource envelope is invalid.'
}
try { $archive = [Convert]::FromBase64String(($parts[1] -replace '\s', '')) }
catch { throw 'The showcase resource payload is not valid Base64.' }
if ($archive.Length -ne [int64]$manifest.archiveSizeBytes -or $archive.Length -gt [int64]$manifest.limits.maxArchiveBytes) {
    throw 'The showcase resource archive size does not match its manifest.'
}
if ((Get-Sha256 $archive) -ne [string]$manifest.archiveSha256) {
    throw 'The showcase resource archive hash does not match its manifest.'
}

$destination = [IO.Path]::GetFullPath($DestinationDirectory)
if (Test-Path -LiteralPath $destination) { throw "Showcase destination already exists: '$destination'." }
$parent = Split-Path -Parent $destination
if ([string]::IsNullOrWhiteSpace($parent)) { throw 'Showcase destination must have a parent directory.' }
New-Item -ItemType Directory -Path $parent -Force | Out-Null
$staging = Join-Path $parent ('.office-showcases-staging-' + [Guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $staging | Out-Null

try {
    $stream = [IO.MemoryStream]::new($archive, $false)
    try {
        $zip = [IO.Compression.ZipArchive]::new($stream, [IO.Compression.ZipArchiveMode]::Read, $false)
        try {
            if ($zip.Entries.Count -ne [int]$manifest.entryCount -or $zip.Entries.Count -gt [int]$manifest.limits.maxEntries) {
                throw 'The showcase archive entry count does not match its manifest.'
            }
            $seen = [Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
            [int64]$total = 0
            foreach ($entry in $zip.Entries) {
                Assert-SafeEntry $entry.FullName
                if (-not $seen.Add($entry.FullName)) { throw "Duplicate showcase archive entry: '$($entry.FullName)'." }
                if ([string]::IsNullOrEmpty($entry.Name)) { throw "Directory entries are not allowed: '$($entry.FullName)'." }
                if ($entry.Length -gt [int64]$manifest.limits.maxEntryBytes) { throw "Showcase entry is too large: '$($entry.FullName)'." }
                $total += $entry.Length
                if ($total -gt [int64]$manifest.limits.maxUncompressedBytes) { throw 'The showcase archive expands beyond its declared safety limit.' }
            }
            if ($total -ne [int64]$manifest.uncompressedSizeBytes) { throw 'The showcase archive expanded size does not match its manifest.' }
            foreach ($entry in $zip.Entries) {
                $target = Join-Path $staging ($entry.FullName.Replace('/', [IO.Path]::DirectorySeparatorChar))
                $targetParent = Split-Path -Parent $target
                New-Item -ItemType Directory -Path $targetParent -Force | Out-Null
                $input = $entry.Open()
                try {
                    $output = [IO.File]::Open($target, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::None)
                    try { $input.CopyTo($output) } finally { $output.Dispose() }
                } finally { $input.Dispose() }
            }
        } finally { $zip.Dispose() }
    } finally { $stream.Dispose() }

    $contentManifestPath = Join-Path $staging 'manifest.json'
    $contentManifest = Get-Content -LiteralPath $contentManifestPath -Raw -Encoding UTF8 | ConvertFrom-Json
    foreach ($file in $contentManifest.files) {
        Assert-SafeEntry ([string]$file.path)
        $path = Join-Path $staging (([string]$file.path).Replace('/', [IO.Path]::DirectorySeparatorChar))
        if (-not (Test-Path -LiteralPath $path -PathType Leaf)) { throw "Showcase resource is incomplete: '$($file.path)'." }
        $bytes = [IO.File]::ReadAllBytes($path)
        if ($bytes.Length -ne [int64]$file.sizeBytes -or (Get-Sha256 $bytes) -ne [string]$file.sha256) {
            throw "Showcase resource failed integrity verification: '$($file.path)'."
        }
    }
    Move-Item -LiteralPath $staging -Destination $destination
    $staging = $null
    [ordered]@{ ok = $true; operation = 'materialize-showcases'; destination = $destination; entries = [int]$manifest.entryCount; sha256 = [string]$manifest.archiveSha256 } | ConvertTo-Json -Compress
} finally {
    if ($null -ne $staging -and (Test-Path -LiteralPath $staging)) { Remove-Item -LiteralPath $staging -Recurse -Force }
}
