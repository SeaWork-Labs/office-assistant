[CmdletBinding()]
param(
    [string]$CurrentVersion,
    [string]$ExecutablePath,
    [ValidateSet('office', 'pdf', 'account')]
    [string]$Runtime = 'office'
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

$maximumResponseBytes = 262144
$semverPattern = '^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$'
$skillRoot = Split-Path -Parent $PSScriptRoot
. (Join-Path $PSScriptRoot 'runtime-root.ps1')
$runtimeRoot = Resolve-OfficeAssistantRuntimeRoot -SkillRoot $skillRoot
$manifestName = switch ($Runtime) {
    'pdf' { 'pdf-runtime-manifest.json' }
    'account' { 'managed-client-runtime-manifest.json' }
    default { 'runtime-manifest.json' }
}
$manifestPath = Join-Path $skillRoot (Join-Path 'references' $manifestName)

function Assert-SemVer([string]$Value, [string]$Name) {
    if ([string]::IsNullOrWhiteSpace($Value) -or $Value -cnotmatch $semverPattern) {
        throw "$Name must be an exact SemVer value."
    }
}

function Compare-SemVer([string]$Left, [string]$Right) {
    $leftParts = $Left.Split('.') | ForEach-Object { [uint64]$_ }
    $rightParts = $Right.Split('.') | ForEach-Object { [uint64]$_ }
    for ($index = 0; $index -lt 3; $index += 1) {
        if ($leftParts[$index] -lt $rightParts[$index]) { return -1 }
        if ($leftParts[$index] -gt $rightParts[$index]) { return 1 }
    }
    return 0
}

function Resolve-Platform {
    if (-not [Runtime.InteropServices.RuntimeInformation]::IsOSPlatform([Runtime.InteropServices.OSPlatform]::Windows)) {
        throw 'Use scripts/check-update.sh on macOS or Linux.'
    }
    $arch = [Runtime.InteropServices.RuntimeInformation]::OSArchitecture.ToString().ToLowerInvariant()
    switch ($arch) {
        'x64' { return 'win-x64' }
        'arm64' { return 'win-arm64' }
        default { throw "Unsupported Windows architecture: $arch" }
    }
}

function Throw-UpdateFailure([string]$Kind, [string]$Message) {
    $exception = [InvalidOperationException]::new($Message)
    $exception.Data['UpdateFailureKind'] = $Kind
    throw $exception
}

function Get-BoundedJson([string]$Url, [bool]$AllowNotFound = $false) {
    $response = $null
    for ($attempt = 1; $attempt -le 3; $attempt += 1) {
        try {
            $response = Invoke-WebRequest -UseBasicParsing -Method Get -Uri $Url -Headers @{
                Accept = 'application/json'
                'Cache-Control' = 'no-cache'
            } -MaximumRedirection 2 -TimeoutSec 10
            break
        } catch {
            $statusCode = $null
            if ($_.Exception.Response) {
                $statusCode = [int]$_.Exception.Response.StatusCode
            }
            if ($AllowNotFound -and $statusCode -eq 404) {
                return $null
            }
            $transient = $null -eq $statusCode -or $statusCode -in @(408, 425, 429) -or $statusCode -ge 500
            if ($transient -and $attempt -lt 3) {
                Start-Sleep -Milliseconds (250 * $attempt)
                continue
            }
            if ($transient) {
                Throw-UpdateFailure 'temporary' "Public metadata request failed after $attempt attempts: $($_.Exception.Message)"
            }
            Throw-UpdateFailure 'invalid' "Public metadata request was rejected with HTTP $statusCode."
        }
    }
    $content = [string]$response.Content
    if ([Text.Encoding]::UTF8.GetByteCount($content) -gt $maximumResponseBytes) {
        Throw-UpdateFailure 'invalid' "Metadata response exceeds $maximumResponseBytes bytes."
    }
    try {
        return $content | ConvertFrom-Json
    } catch {
        Throw-UpdateFailure 'invalid' "Metadata response was not valid JSON: $($_.Exception.Message)"
    }
}

function Get-ExecutableVersion([string]$Path) {
    if ([string]::IsNullOrWhiteSpace($Path)) { return $null }
    $absolute = [IO.Path]::GetFullPath($Path)
    if (-not (Test-Path -LiteralPath $absolute -PathType Leaf)) {
        throw "Configured Runtime executable does not exist: '$absolute'."
    }
    $text = (& $absolute --version 2>&1 | Out-String).Trim()
    $match = [regex]::Match($text, '(?<!\d)(\d+\.\d+\.\d+)(?!\d)')
    if (-not $match.Success) { throw 'Configured Runtime did not report an exact SemVer.' }
    return $match.Groups[1].Value
}

function Get-PackageRuntimePath([object]$Manifest, [string]$Platform) {
    $platformProperty = $Manifest.platforms.PSObject.Properties[$Platform]
    if ($null -eq $platformProperty) {
        throw "Package-pinned Runtime manifest does not support '$Platform'."
    }
    $fileName = [string]$platformProperty.Value.fileName
    if ([string]::IsNullOrWhiteSpace($fileName) -or [IO.Path]::GetFileName($fileName) -cne $fileName) {
        throw 'Package-pinned Runtime manifest contains an invalid executable file name.'
    }
    $runtimeId = [string]$Manifest.id
    if ($runtimeId -cnotmatch '^[a-z0-9]+(?:-[a-z0-9]+)*$') {
        throw 'Package-pinned Runtime manifest contains an invalid Runtime id.'
    }
    return Join-Path $runtimeRoot (Join-Path $runtimeId (Join-Path ([string]$Manifest.version) (Join-Path $Platform $fileName)))
}

function Write-Failure([System.Management.Automation.ErrorRecord]$Failure) {
    $kind = [string]$Failure.Exception.Data['UpdateFailureKind']
    $temporary = $kind -eq 'temporary'
    [ordered]@{
        ok = $false
        operation = 'check-update'
        code = if ($temporary) { 'update.network_temporary' } else { 'update.metadata_invalid' }
        userMessage = if ($temporary) { '暂时无法连接公开更新服务，已安装文件不会被改动。' } else { '更新元数据或本地运行配置无效，已安装文件不会被改动。' }
        nextAction = if ($temporary) { '如果当前本地运行组件可以正常工作，可先继续本次任务，稍后再检查更新。' } else { '请检查包内清单、运行组件路径或公开元数据后再试。' }
        retryable = $temporary
        attempts = if ($temporary) { 3 } else { 1 }
        technical = [string]$Failure.Exception.Message
    } | ConvertTo-Json -Compress
}

try {
    if (-not (Test-Path -LiteralPath $manifestPath -PathType Leaf)) {
        throw "Package-pinned Runtime manifest is missing: '$manifestPath'."
    }
    $manifest = Get-Content -LiteralPath $manifestPath -Raw -Encoding UTF8 | ConvertFrom-Json
    $platform = Resolve-Platform
    Assert-SemVer ([string]$manifest.skillVersion) 'Pinned Skill version'
    Assert-SemVer ([string]$manifest.version) 'Pinned Runtime version'

    if ([string]::IsNullOrWhiteSpace($CurrentVersion)) {
        if ([string]::IsNullOrWhiteSpace($ExecutablePath)) {
            $packageRuntimePath = Get-PackageRuntimePath $manifest $platform
            if (Test-Path -LiteralPath $packageRuntimePath -PathType Leaf) {
                $ExecutablePath = $packageRuntimePath
            }
        }
        $CurrentVersion = Get-ExecutableVersion $ExecutablePath
    } else {
        Assert-SemVer $CurrentVersion 'Current Runtime version'
    }

    $skillDetail = Get-BoundedJson ([string]$manifest.skillDetailUrl) $true
    $latestSkillVersion = $null
    if ($null -ne $skillDetail -and $null -ne $skillDetail.latestVersion) {
        $latestSkillVersion = [string]$skillDetail.latestVersion.version
        Assert-SemVer $latestSkillVersion 'SkillHub Skill version'
    }

    $resolver = '{0}?platform={1}' -f [string]$manifest.resolverUrl, $platform
    $runtimeResolution = Get-BoundedJson $resolver
    foreach ($property in @('id', 'version', 'platform', 'downloadUrl', 'checksum', 'sizeBytes', 'format')) {
        if ($null -eq $runtimeResolution.PSObject.Properties[$property]) {
            throw "Hub Runtime resolution omitted '$property'."
        }
    }
    if ([string]$runtimeResolution.id -cne [string]$manifest.id -or [string]$runtimeResolution.platform -cne $platform -or
        [string]$runtimeResolution.format -cne 'executable') {
        throw 'Hub Runtime resolution returned an unexpected package identity.'
    }
    $latestRuntimeVersion = [string]$runtimeResolution.version
    Assert-SemVer $latestRuntimeVersion 'Hub Runtime version'
    if ([string]$runtimeResolution.checksum -cnotmatch '^[0-9a-f]{64}$' -or [int64]$runtimeResolution.sizeBytes -le 0) {
        throw 'Hub Runtime resolution returned invalid integrity metadata.'
    }

    $skillUpdate = $false
    if (-not [string]::IsNullOrWhiteSpace($latestSkillVersion)) {
        $skillUpdate = (Compare-SemVer ([string]$manifest.skillVersion) $latestSkillVersion) -lt 0
    }
    $runtimeUpdate = [string]::IsNullOrWhiteSpace($CurrentVersion)
    if (-not $runtimeUpdate) {
        $runtimeUpdate = (Compare-SemVer $CurrentVersion $latestRuntimeVersion) -lt 0
    }

    [ordered]@{
        ok = $true
        operation = 'check-update'
        skillId = [string]$manifest.skillId
        currentSkillVersion = [string]$manifest.skillVersion
        latestSkillVersion = $latestSkillVersion
        skillUpdateAvailable = $skillUpdate
        runtimeId = [string]$manifest.id
        platform = $platform
        currentRuntimeVersion = if ([string]::IsNullOrWhiteSpace($CurrentVersion)) { $null } else { $CurrentVersion }
        latestRuntimeVersion = $latestRuntimeVersion
        runtimeUpdateAvailable = $runtimeUpdate
        installRequired = [string]::IsNullOrWhiteSpace($CurrentVersion)
        requestUpgrade = $skillUpdate -or $runtimeUpdate
        skillPageUrl = [string]$manifest.skillPageUrl
        userMessage = if ($skillUpdate -or $runtimeUpdate) {
            '发现可用更新；请先说明版本变化并征得用户同意。'
        } else {
            'Office 全能助手和当前本地运行组件已是公开可用的最新版本。'
        }
        nextAction = if ($skillUpdate -or $runtimeUpdate) {
            '只提出一次升级请求；用户同意后再使用 Skill 更新入口或包内运行组件安装脚本。'
        } else {
            '继续当前 Office 任务，本任务不再重复检查。'
        }
    } | ConvertTo-Json -Compress
} catch {
    Write-Failure $_
    exit 1
}
