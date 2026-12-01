[CmdletBinding()]
param(
    [switch]$ConfirmedByUser,
    [string]$Version,
    [ValidateSet('office', 'pdf', 'account')]
    [string]$Runtime = 'office'
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

$skillRoot = Split-Path -Parent $PSScriptRoot
. (Join-Path $PSScriptRoot 'runtime-root.ps1')
$runtimeRoot = Resolve-OfficeAssistantRuntimeRoot -SkillRoot $skillRoot
$manifestName = switch ($Runtime) {
    'pdf' { 'pdf-runtime-manifest.json' }
    'account' { 'managed-client-runtime-manifest.json' }
    default { 'runtime-manifest.json' }
}
$manifestPath = Join-Path $skillRoot (Join-Path 'references' $manifestName)
$semverPattern = '^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$'

function Resolve-Platform {
    if (-not [Runtime.InteropServices.RuntimeInformation]::IsOSPlatform([Runtime.InteropServices.OSPlatform]::Windows)) {
        throw 'Use scripts/install-runtime.sh on macOS or Linux.'
    }
    $arch = [Runtime.InteropServices.RuntimeInformation]::OSArchitecture.ToString().ToLowerInvariant()
    switch ($arch) {
        'x64' { return 'win-x64' }
        'arm64' { return 'win-arm64' }
        default { throw "Unsupported Windows architecture: $arch" }
    }
}

function Write-Failure([System.Management.Automation.ErrorRecord]$Failure) {
    $technical = [string]$Failure.Exception.Message
    $code = 'runtime.install_failed'
    $userMessage = '本地运行组件没有安装成功，现有版本和文件没有被替换。'
    $nextAction = '请检查网络后重试；若服务持续不可用，请继续使用已有且已验证的版本。'
    $retryable = $true
    if ($technical -match 'Version must|Unsupported Windows architecture|Use scripts/install-runtime\.sh|manifest is missing') {
        $code = 'runtime.input_invalid'
        $userMessage = '安装参数或当前平台不符合要求。'
        $nextAction = '请按提示修正 Runtime、Version 或操作系统入口后再试；这不是网络故障。'
        $retryable = $false
    } elseif ($technical -match 'integrity|checksum|SHA-256|size differs|unexpected package identity|metadata differs|unapproved host|Existing version directory') {
        $code = 'runtime.integrity_failed'
        $userMessage = '运行组件的身份或完整性校验失败，现有版本和文件没有被替换。'
        $nextAction = '请停止重试并保留现有文件，核对版本清单或联系发布方；不得绕过校验。'
        $retryable = $false
    }
    [ordered]@{
        ok = $false
        operation = 'install-runtime'
        code = $code
        userMessage = $userMessage
        nextAction = $nextAction
        retryable = $retryable
        technical = $technical
    } | ConvertTo-Json -Compress
}

function Write-ConfirmationRequired {
    [ordered]@{
        ok = $false
        operation = 'install-runtime'
        code = 'runtime.confirmation_required'
        userMessage = '尚未收到安装本地运行组件的明确确认。'
        nextAction = '获得用户同意后，请使用 -ConfirmedByUser，并明确指定 -Runtime 与 -Version。'
        retryable = $false
    } | ConvertTo-Json -Compress
}

if (-not $ConfirmedByUser) {
    Write-ConfirmationRequired
    exit 2
}

try {
    $templateMaterializer = Join-Path $PSScriptRoot 'materialize-templates.ps1'
    if (-not (Test-Path -LiteralPath $templateMaterializer -PathType Leaf)) {
        throw "The packaged template materializer is missing: '$templateMaterializer'."
    }
    $materializerOutput = & pwsh -NoProfile -File $templateMaterializer
    if ($LASTEXITCODE -ne 0) { throw "Packaged template materialization failed: $materializerOutput" }
    $materializerState = $materializerOutput | ConvertFrom-Json
    if (-not [bool]$materializerState.ok -or [int]$materializerState.count -ne 3) {
        throw 'Packaged template materialization returned an invalid result.'
    }
    $templateDirectory = [string]$materializerState.templateDirectory

    if (-not (Test-Path -LiteralPath $manifestPath -PathType Leaf)) {
        throw "The package-pinned Runtime manifest is missing: '$manifestPath'."
    }
    $manifest = Get-Content -LiteralPath $manifestPath -Raw -Encoding UTF8 | ConvertFrom-Json
    $runtimeId = [string]$manifest.id
    $platform = Resolve-Platform
    if ([string]::IsNullOrWhiteSpace($Version)) { $Version = [string]$manifest.version }
    if ($Version -cnotmatch $semverPattern) { throw 'Version must be an exact SemVer.' }

    $resolverUrl = '{0}?platform={1}&version={2}' -f [string]$manifest.resolverUrl, $platform, $Version
    $resolution = Invoke-RestMethod -Method Get -Uri $resolverUrl -Headers @{ Accept = 'application/json' } `
        -MaximumRedirection 2 -TimeoutSec 20
    foreach ($property in @('id', 'version', 'platform', 'downloadUrl', 'checksum', 'sizeBytes', 'format')) {
        if ($null -eq $resolution.PSObject.Properties[$property]) { throw "Hub Runtime resolution omitted '$property'." }
    }
    if ([string]$resolution.id -cne [string]$manifest.id -or [string]$resolution.version -cne $Version -or
        [string]$resolution.platform -cne $platform -or [string]$resolution.format -cne 'executable') {
        throw 'Hub Runtime resolution returned an unexpected package identity.'
    }
    $checksum = [string]$resolution.checksum
    $sizeBytes = [int64]$resolution.sizeBytes
    if ($checksum -cnotmatch '^[0-9a-f]{64}$' -or $sizeBytes -le 0) {
        throw 'Hub Runtime resolution returned invalid integrity metadata.'
    }

    $pinned = $manifest.platforms.PSObject.Properties[$platform].Value
    if ($Version -ceq [string]$manifest.version) {
        if ($null -eq $pinned -or [string]$pinned.checksum -cne $checksum -or [int64]$pinned.sizeBytes -ne $sizeBytes) {
            throw 'Hub Runtime metadata differs from the package-pinned Runtime manifest.'
        }
    }

    $downloadUri = [Uri][string]$resolution.downloadUrl
    if (-not $downloadUri.IsAbsoluteUri -or $downloadUri.Scheme -cne 'https' -or
        @($manifest.allowedDownloadHosts) -cnotcontains $downloadUri.Host) {
        throw 'Hub Runtime download URL uses an unapproved host.'
    }

    $fileName = if ($Version -ceq [string]$manifest.version -and $null -ne $pinned) {
        [string]$pinned.fileName
    } elseif ($platform.StartsWith('win-')) {
        "$runtimeId.exe"
    } else {
        $runtimeId
    }
    $destinationDirectory = Join-Path $runtimeRoot "$runtimeId\$Version\$platform"
    $destination = Join-Path $destinationDirectory $fileName
    New-Item -ItemType Directory -Path $destinationDirectory -Force | Out-Null

    if (Test-Path -LiteralPath $destination -PathType Leaf) {
        $existing = Get-Item -LiteralPath $destination
        $existingHash = (Get-FileHash -LiteralPath $destination -Algorithm SHA256).Hash.ToLowerInvariant()
        if ($existing.Length -eq $sizeBytes -and $existingHash -ceq $checksum) {
            [ordered]@{ ok = $true; operation = 'install-runtime'; installed = $false; reused = $true; id = [string]$manifest.id; version = $Version; platform = $platform; executablePath = $destination; checksum = $checksum; sizeBytes = $sizeBytes; templateDirectory = $templateDirectory } | ConvertTo-Json -Compress
            exit 0
        }
        throw 'Existing version directory contains a file that failed integrity verification.'
    }

    $temporary = Join-Path $destinationDirectory ('.download-' + [IO.Path]::GetRandomFileName())
    try {
        Invoke-WebRequest -UseBasicParsing -Method Get -Uri $downloadUri.AbsoluteUri -MaximumRedirection 2 `
            -TimeoutSec 120 -OutFile $temporary
        $downloaded = Get-Item -LiteralPath $temporary
        if ($downloaded.Length -ne $sizeBytes) { throw "Downloaded size differs: expected $sizeBytes, got $($downloaded.Length)." }
        $downloadedHash = (Get-FileHash -LiteralPath $temporary -Algorithm SHA256).Hash.ToLowerInvariant()
        if ($downloadedHash -cne $checksum) { throw 'Downloaded SHA-256 differs from the Hub Runtime manifest.' }
        Move-Item -LiteralPath $temporary -Destination $destination
    } finally {
        if (Test-Path -LiteralPath $temporary -PathType Leaf) { Remove-Item -LiteralPath $temporary -Force -ErrorAction SilentlyContinue }
    }

    [ordered]@{ ok = $true; operation = 'install-runtime'; installed = $true; reused = $false; id = [string]$manifest.id; version = $Version; platform = $platform; executablePath = $destination; checksum = $checksum; sizeBytes = $sizeBytes; templateDirectory = $templateDirectory } | ConvertTo-Json -Compress
} catch {
    Write-Failure $_
    exit 1
}
