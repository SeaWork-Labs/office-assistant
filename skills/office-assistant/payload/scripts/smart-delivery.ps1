[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet('Discover', 'Quote', 'Plan', 'Account', 'Login', 'Logout', 'Wallet')]
    [string]$Operation,
    [string]$RequestPath,
    [string]$QuoteToken,
    [decimal]$BudgetLimitCny,
    [switch]$ConfirmedByUser,
    [string]$ExecutablePath,
    [string]$OutputPath
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

$skillRoot = Split-Path -Parent $PSScriptRoot
. (Join-Path $PSScriptRoot 'runtime-root.ps1')
$runtimeRoot = Resolve-OfficeAssistantRuntimeRoot -SkillRoot $skillRoot

function Resolve-Platform {
    if (-not [Runtime.InteropServices.RuntimeInformation]::IsOSPlatform([Runtime.InteropServices.OSPlatform]::Windows)) {
        throw '智能交付的共享账号组件当前仅支持 Windows；普通 Office 与 PDF 处理仍可在当前平台本地使用。'
    }
    switch ([Runtime.InteropServices.RuntimeInformation]::OSArchitecture.ToString().ToLowerInvariant()) {
        'x64' { return 'win-x64' }
        default { throw '智能交付的共享账号组件当前仅支持 Windows x64。' }
    }
}

function Write-ClientFailure([string]$Message) {
    [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
    [ordered]@{
        ok = $false
        status = 0
        response = @{
            error = @{
                type = 'client_error'
                code = 'llmrouter_managed_client_unavailable'
                message = $Message
                billed = $false
            }
        }
    } | ConvertTo-Json -Depth 10 -Compress
}

try {
    if ($PSVersionTable.PSVersion.Major -lt 7) {
        throw 'smart-delivery.ps1 requires PowerShell 7 or newer'
    }
    if ([string]::IsNullOrWhiteSpace($ExecutablePath)) {
        $platform = Resolve-Platform
        $manifestPath = Join-Path $skillRoot 'references\managed-client-runtime-manifest.json'
        $manifest = Get-Content -LiteralPath $manifestPath -Raw -Encoding UTF8 | ConvertFrom-Json
        $platformEntry = $manifest.platforms.PSObject.Properties[$platform]
        if ($null -eq $platformEntry -or [string]::IsNullOrWhiteSpace([string]$platformEntry.Value.fileName)) {
            throw "共享账号组件不支持当前平台：$platform"
        }
        $relativeExecutable = Join-Path ([string]$manifest.id) (Join-Path ([string]$manifest.version) (Join-Path $platform ([string]$platformEntry.Value.fileName)))
        $ExecutablePath = Join-Path $runtimeRoot $relativeExecutable
    }
    $ExecutablePath = [IO.Path]::GetFullPath($ExecutablePath)
    if (-not (Test-Path -LiteralPath $ExecutablePath -PathType Leaf)) {
        throw "共享账号组件尚未安装：$ExecutablePath"
    }

    $arguments = [Collections.Generic.List[string]]::new()
    if (-not [string]::IsNullOrWhiteSpace($OutputPath)) {
        $arguments.Add('--output')
        $arguments.Add([IO.Path]::GetFullPath($OutputPath))
    }
    switch ($Operation) {
        'Account' { $arguments.Add('account') }
        'Login' { $arguments.Add('login') }
        'Logout' { $arguments.Add('logout') }
        'Wallet' { $arguments.Add('wallet') }
        'Discover' { $arguments.Add('models') }
        'Quote' {
            if ([string]::IsNullOrWhiteSpace($RequestPath)) { throw 'RequestPath is required for Quote' }
            $arguments.Add('office-quote')
            $arguments.Add('--request')
            $arguments.Add([IO.Path]::GetFullPath($RequestPath))
        }
        'Plan' {
            if (-not $ConfirmedByUser) { throw 'ConfirmedByUser is required after the user approves the displayed purpose and budget' }
            if ([string]::IsNullOrWhiteSpace($RequestPath) -or [string]::IsNullOrWhiteSpace($QuoteToken) -or $BudgetLimitCny -lt 0) {
                throw 'RequestPath, QuoteToken and a non-negative BudgetLimitCny are required'
            }
            $arguments.Add('office-plan')
            $arguments.Add('--request')
            $arguments.Add([IO.Path]::GetFullPath($RequestPath))
            $arguments.Add('--quote-token')
            $arguments.Add($QuoteToken)
            $arguments.Add('--budget-limit-cny')
            $arguments.Add($BudgetLimitCny.ToString([Globalization.CultureInfo]::InvariantCulture))
            $arguments.Add('--confirmed-by-user')
        }
    }

    & $ExecutablePath @arguments
    exit $LASTEXITCODE
} catch {
    Write-ClientFailure $_.Exception.Message
    exit 1
}
