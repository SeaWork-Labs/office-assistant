[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

$skillRoot = Split-Path -Parent $PSScriptRoot
. (Join-Path $PSScriptRoot 'runtime-root.ps1')
$runtimeRoot = Resolve-OfficeAssistantRuntimeRoot -SkillRoot $skillRoot
$manifestPath = Join-Path $skillRoot 'assets\templates\v1\manifest.json'
$outputRoot = Join-Path $runtimeRoot 'templates\v1'

try {
    if (-not (Test-Path -LiteralPath $manifestPath -PathType Leaf)) {
        throw "The packaged template manifest is missing: '$manifestPath'."
    }
    $manifest = Get-Content -LiteralPath $manifestPath -Raw -Encoding UTF8 | ConvertFrom-Json
    if ([int]$manifest.schemaVersion -ne 1 -or @($manifest.templates).Count -ne 3) {
        throw 'The packaged template manifest has an unexpected schema or template count.'
    }

    New-Item -ItemType Directory -Path $outputRoot -Force | Out-Null
    $materialized = @()
    foreach ($template in @($manifest.templates)) {
        $fileName = [string]$template.file
        $payloadPath = [string]$template.payload
        $expectedHash = [string]$template.sha256
        $expectedSize = [int64]$template.sizeBytes
        if ($fileName -cnotmatch '^[A-Za-z0-9._-]+\.(docx|xlsx|pptx)$' -or
            $payloadPath -cnotmatch '^encoded/[A-Za-z0-9._-]+\.base64\.txt$' -or
            $expectedHash -cnotmatch '^[0-9a-f]{64}$' -or $expectedSize -le 0) {
            throw 'A packaged template entry contains invalid identity or integrity metadata.'
        }

        $envelopePath = Join-Path (Split-Path -Parent $manifestPath) ($payloadPath -replace '/', '\')
        if (-not (Test-Path -LiteralPath $envelopePath -PathType Leaf)) {
            throw "The packaged template payload is missing: '$payloadPath'."
        }
        $lines = (Get-Content -LiteralPath $envelopePath -Raw -Encoding UTF8) -split "\r?\n"
        $separator = [Array]::IndexOf($lines, '')
        if ($lines.Count -lt 6 -or $lines[0] -cne 'OFFICE_TEMPLATE_BASE64_V1' -or $separator -ne 4) {
            throw "The packaged template payload has an invalid envelope: '$payloadPath'."
        }
        $headers = @{}
        foreach ($line in $lines[1..3]) {
            $pair = $line -split '=', 2
            if ($pair.Count -ne 2) { throw "The packaged template payload has an invalid header: '$payloadPath'." }
            $headers[$pair[0]] = $pair[1]
        }
        if ([string]$headers.file -cne $fileName -or [string]$headers.sha256 -cne $expectedHash -or
            [int64]$headers.sizeBytes -ne $expectedSize) {
            throw "The packaged template payload metadata differs from its manifest: '$payloadPath'."
        }

        $encoded = [string]::Concat(@($lines[($separator + 1)..($lines.Count - 1)])) -replace '\s', ''
        $bytes = [Convert]::FromBase64String($encoded)
        $actualHash = [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($bytes)).ToLowerInvariant()
        if ($bytes.LongLength -ne $expectedSize -or $actualHash -cne $expectedHash) {
            throw "The packaged template payload failed SHA-256 or size verification: '$payloadPath'."
        }

        $destination = Join-Path $outputRoot $fileName
        $reuse = $false
        if (Test-Path -LiteralPath $destination -PathType Leaf) {
            $existing = Get-Item -LiteralPath $destination
            $existingHash = (Get-FileHash -LiteralPath $destination -Algorithm SHA256).Hash.ToLowerInvariant()
            $reuse = $existing.Length -eq $expectedSize -and $existingHash -ceq $expectedHash
        }
        if (-not $reuse) {
            $temporary = Join-Path $outputRoot ('.template-' + [IO.Path]::GetRandomFileName())
            try {
                [IO.File]::WriteAllBytes($temporary, $bytes)
                Move-Item -LiteralPath $temporary -Destination $destination -Force
            } finally {
                if (Test-Path -LiteralPath $temporary -PathType Leaf) {
                    Remove-Item -LiteralPath $temporary -Force -ErrorAction SilentlyContinue
                }
            }
        }
        $materialized += [ordered]@{ file = $fileName; path = $destination; sha256 = $expectedHash; sizeBytes = $expectedSize; reused = $reuse }
    }

    [ordered]@{ ok = $true; operation = 'materialize-templates'; templateDirectory = $outputRoot; count = $materialized.Count; templates = $materialized } | ConvertTo-Json -Compress -Depth 5
} catch {
    [ordered]@{ ok = $false; operation = 'materialize-templates'; code = 'template.integrity_failed'; userMessage = '内置可编辑模板未能通过完整性校验，未使用不可信模板。'; nextAction = '请重新安装当前 Skill 版本；若问题持续，请联系发布方。'; retryable = $false; technical = [string]$_.Exception.Message } | ConvertTo-Json -Compress
    exit 1
}
