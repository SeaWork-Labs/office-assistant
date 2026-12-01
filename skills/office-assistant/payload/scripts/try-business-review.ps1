[CmdletBinding()]
param(
    [string]$OutputDirectory,
    [string]$OfficeCliPath,
    [string]$OfficePdfPath,
    [switch]$NoOpen
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

$startedAt = Get-Date
$skillRoot = Split-Path -Parent $PSScriptRoot
$materializedRoot = $null
$sampleRoot = $null
. (Join-Path $PSScriptRoot 'runtime-root.ps1')

function Resolve-Platform {
    if (-not [Runtime.InteropServices.RuntimeInformation]::IsOSPlatform([Runtime.InteropServices.OSPlatform]::Windows)) {
        throw 'Use scripts/try-business-review.sh on macOS or Linux.'
    }
    $architecture = [Runtime.InteropServices.RuntimeInformation]::OSArchitecture.ToString().ToLowerInvariant()
    switch ($architecture) {
        'x64' { return 'win-x64' }
        'arm64' { return 'win-arm64' }
        default { throw "Unsupported Windows architecture: $architecture" }
    }
}

function Resolve-PinnedExecutable([string]$ManifestName, [string]$ConfiguredPath) {
    if (-not [string]::IsNullOrWhiteSpace($ConfiguredPath)) {
        $absolute = [IO.Path]::GetFullPath($ConfiguredPath)
        if (-not (Test-Path -LiteralPath $absolute -PathType Leaf)) {
            throw "Configured local file processor does not exist: '$absolute'."
        }
        return $absolute
    }

    $manifestPath = Join-Path $skillRoot (Join-Path 'references' $ManifestName)
    $manifest = Get-Content -LiteralPath $manifestPath -Raw -Encoding UTF8 | ConvertFrom-Json
    $platform = Resolve-Platform
    $platformEntry = $manifest.platforms.PSObject.Properties[$platform]
    if ($null -eq $platformEntry) { throw "The package does not support '$platform'." }
    $runtimeRoot = Resolve-OfficeAssistantRuntimeRoot -SkillRoot $skillRoot
    $platformDirectory = Join-Path $platform ([string]$platformEntry.Value.fileName)
    $versionDirectory = Join-Path ([string]$manifest.version) $platformDirectory
    $runtimeDirectory = Join-Path ([string]$manifest.id) $versionDirectory
    return Join-Path $runtimeRoot $runtimeDirectory
}

function Write-ProgressEvent([string]$Message) {
    [Console]::Error.WriteLine("[Office Assistant] $Message")
}

function Write-AgentEventSummary([string]$Line) {
    if ([string]::IsNullOrWhiteSpace($Line)) { return }
    try { $event = $Line | ConvertFrom-Json -ErrorAction Stop } catch {
        Write-ProgressEvent $Line
        return
    }
    $eventNameProperty = $event.PSObject.Properties['event']
    if ($null -eq $eventNameProperty) { return }
    $eventName = [string]$eventNameProperty.Value
    $stageName = if ($null -ne $event.PSObject.Properties['stageName']) { [string]$event.PSObject.Properties['stageName'].Value } else { '' }
    $summary = if ($null -ne $event.PSObject.Properties['summary']) { [string]$event.PSObject.Properties['summary'].Value } else { '' }
    $artifact = if ($null -ne $event.PSObject.Properties['currentArtifact']) { [string]$event.PSObject.Properties['currentArtifact'].Value } else { '' }
    $checkpoint = if ($null -ne $event.PSObject.Properties['checkpointId']) { [string]$event.PSObject.Properties['checkpointId'].Value } else { '' }
    $count = ''
    $completed = $event.PSObject.Properties['completedItems']
    $total = $event.PSObject.Properties['totalItems']
    if ($null -ne $completed -and $null -ne $total) {
        $count = "（$($completed.Value)/$($total.Value)）"
    }
    switch ($eventName) {
        'stage.started' { Write-ProgressEvent "开始${stageName}：$summary" }
        'stage.progress' { Write-ProgressEvent "${stageName}${count}：$summary；当前：$artifact" }
        'stage.completed' { Write-ProgressEvent "已完成${stageName}${count}：$summary" }
        'artifact.ready' { Write-ProgressEvent "阶段产物已就绪：$artifact。$summary" }
        'checkpoint.saved' { Write-ProgressEvent "已保存可恢复节点 ${checkpoint}：$summary" }
        'task.resumed' { Write-ProgressEvent "已从有效 checkpoint 恢复：$summary" }
        'task.validating' { Write-ProgressEvent $summary }
        'warning.detected' { Write-ProgressEvent "发现需要关注的问题：$summary" }
        'retry.started' { Write-ProgressEvent "正在自动修复并重试：$summary" }
        'review.required' { Write-ProgressEvent "等待审阅：$summary" }
        'task.failed' { Write-ProgressEvent "任务在${stageName}阶段失败：$summary" }
        'task.completed' { Write-ProgressEvent $summary }
    }
}

function Get-AgentFailureDetail([Collections.Generic.List[string]]$DiagnosticLines, [string]$StandardOutput) {
    for ($index = $DiagnosticLines.Count - 1; $index -ge 0; $index--) {
        $line = $DiagnosticLines[$index]
        if ([string]::IsNullOrWhiteSpace($line)) { continue }
        try { $event = $line | ConvertFrom-Json -ErrorAction Stop } catch { return $line.Trim() }
        $message = $event.PSObject.Properties['message']
        if ($null -ne $message -and -not [string]::IsNullOrWhiteSpace([string]$message.Value)) {
            $code = $event.PSObject.Properties['code']
            if ($null -ne $code) { return "$($code.Value)：$($message.Value)" }
            return [string]$message.Value
        }
        $eventName = $event.PSObject.Properties['event']
        $summary = $event.PSObject.Properties['summary']
        if ($null -ne $eventName -and $eventName.Value -eq 'task.failed' -and $null -ne $summary) {
            return [string]$summary.Value
        }
    }
    if (-not [string]::IsNullOrWhiteSpace($StandardOutput)) { return $StandardOutput.Trim() }
    return '本地文件处理组件未返回可读错误。'
}

function Invoke-JsonCommand([string]$Executable, [string[]]$Arguments, [string]$Stage) {
    $start = [Diagnostics.ProcessStartInfo]::new()
    $start.FileName = $Executable
    $start.UseShellExecute = $false
    $start.CreateNoWindow = $true
    $start.RedirectStandardOutput = $true
    $start.RedirectStandardError = $true
    $start.StandardOutputEncoding = [Text.UTF8Encoding]::new($false)
    $start.StandardErrorEncoding = [Text.UTF8Encoding]::new($false)
    $start.Environment['OFFICECLI_NO_AUTO_RESIDENT'] = '1'
    $start.Environment['OFFICECLI_NO_FINGERPRINT'] = '1'
    $start.Environment['OFFICECLI_RESIDENT_IDLE_SECONDS'] = '1'
    $start.Environment['PYTHONUTF8'] = '1'
    $start.Environment['PYTHONIOENCODING'] = 'utf-8'
    foreach ($argument in $Arguments) { [void]$start.ArgumentList.Add($argument) }
    $process = [Diagnostics.Process]::new()
    $process.StartInfo = $start
    $diagnosticHistory = [Collections.Generic.List[string]]::new()
    try {
        if (-not $process.Start()) { throw 'The local file processor did not start.' }
        $stdoutTask = $process.StandardOutput.ReadToEndAsync()
        $stderrTask = $process.StandardError.ReadLineAsync()
        $stderrClosed = $false
        $lastProgress = Get-Date
        while (-not $process.HasExited -or -not $stderrClosed) {
            $received = $false
            while (-not $stderrClosed -and $stderrTask.IsCompleted) {
                $line = $stderrTask.GetAwaiter().GetResult()
                if ($null -eq $line) {
                    $stderrClosed = $true
                } else {
                    $diagnosticHistory.Add($line)
                    Write-AgentEventSummary $line
                    $received = $true
                    $stderrTask = $process.StandardError.ReadLineAsync()
                }
            }
            if ($received) { $lastProgress = Get-Date }
            if (((Get-Date) - $lastProgress).TotalSeconds -ge 25) {
                $elapsed = [math]::Round(((Get-Date) - $startedAt).TotalSeconds)
                Write-ProgressEvent "$Stage 正在执行当前子任务，已耗时 $elapsed 秒；最终文件尚未进入交付目录。"
                $lastProgress = Get-Date
            }
            if (-not $process.HasExited -or -not $stderrClosed) { Start-Sleep -Milliseconds 200 }
        }
        $process.WaitForExit()
        $output = $stdoutTask.GetAwaiter().GetResult().Trim()
        if ($process.ExitCode -ne 0) {
            $detail = Get-AgentFailureDetail -DiagnosticLines $diagnosticHistory -StandardOutput $output
            throw "Local generation failed: $detail"
        }
    } finally {
        $process.Dispose()
    }
    if ([string]::IsNullOrWhiteSpace($output)) { return $null }
    return $output | ConvertFrom-Json
}

function Resolve-PythonInvocation {
    $candidates = @(
        [pscustomobject]@{ Name = 'py'; Prefix = @('-3') },
        [pscustomobject]@{ Name = 'python3'; Prefix = @() },
        [pscustomobject]@{ Name = 'python'; Prefix = @() }
    )
    foreach ($candidate in $candidates) {
        $command = Get-Command $candidate.Name -ErrorAction SilentlyContinue
        if ($null -eq $command) { continue }
        try {
            & $command.Source @($candidate.Prefix) '--version' *> $null
            if ($LASTEXITCODE -eq 0) {
                return [pscustomobject]@{ Executable = $command.Source; Prefix = @($candidate.Prefix) }
            }
        } catch {
            continue
        }
    }
    throw 'Python 3 is required to build the visible Agent-production checkpoint chain.'
}

function New-RuntimeAgentProject([string]$SourceProject, [string]$DestinationProject, [string]$Workspace) {
    $python = Resolve-PythonInvocation
    $agentScript = Join-Path $PSScriptRoot 'agent-production.py'
    $agentWork = Join-Path $Workspace 'agent-production'
    $stageInputDirectory = Join-Path $agentWork 'signed-stage-inputs'
    $taskId = 'business-review-content-' + [Guid]::NewGuid().ToString('N')
    $baseArguments = @($python.Prefix) + @($agentScript)

    # The zero-input demo replays signed, deterministic stage content only. The
    # runtime still creates a new provenance record, artifact hashes and an
    # independently verifiable checkpoint chain. New-material creative ability
    # is proven by the separate blind-test workflow, never by this fixture.
    [void](Invoke-JsonCommand -Executable $python.Executable -Stage 'Agent production start' -Arguments ($baseArguments + @('start', '--project', $SourceProject, '--work-dir', $agentWork, '--review-mode', 'auto', '--task-id', $taskId, '--artifact-source', 'fixture-replay')))

    $signed = Get-Content -LiteralPath $SourceProject -Raw -Encoding UTF8 | ConvertFrom-Json
    $expectedStages = @('material_parse', 'fact_editor', 'business_editor', 'decision_editor', 'structure_editor', 'expression_editor', 'execution_editor', 'professional_content', 'narrative_script', 'visual_direction', 'storyboard')
    $stages = @($signed.agentProduction.stages)
    if ($stages.Count -ne $expectedStages.Count) {
        throw "The signed sample must contain exactly $($expectedStages.Count) typed stage artifacts."
    }
    New-Item -ItemType Directory -Path $stageInputDirectory -Force | Out-Null
    for ($index = 0; $index -lt $expectedStages.Count; $index++) {
        $stage = $stages[$index]
        if ([string]$stage.stageId -ne $expectedStages[$index]) {
            throw "The signed sample stage order is invalid at position $($index + 1)."
        }
        $artifactPath = Join-Path $stageInputDirectory ('{0:D2}-{1}.json' -f ($index + 1), $expectedStages[$index])
        $stage | ConvertTo-Json -Depth 100 | Set-Content -LiteralPath $artifactPath -Encoding UTF8
        $commitArguments = $baseArguments + @('commit', '--work-dir', $agentWork, '--artifact', $artifactPath)
        $stageRisks = @($signed.agentProduction.risks | Where-Object { [string]$_.stageId -eq $expectedStages[$index] })
        if ($stageRisks.Count -gt 0) {
            $riskPath = Join-Path $stageInputDirectory ('{0:D2}-{1}-risks.json' -f ($index + 1), $expectedStages[$index])
            [ordered]@{ risks = $stageRisks } | ConvertTo-Json -Depth 100 | Set-Content -LiteralPath $riskPath -Encoding UTF8
            $commitArguments += @('--risks', $riskPath)
        }
        [void](Invoke-JsonCommand -Executable $python.Executable -Stage "Agent stage $($index + 1)/$($expectedStages.Count)" -Arguments $commitArguments)
    }

    [void](Invoke-JsonCommand -Executable $python.Executable -Stage 'Agent production validation' -Arguments ($baseArguments + @('finalize', '--work-dir', $agentWork, '--out-project', $DestinationProject, '--as-of-date', (Get-Date -Format 'yyyy-MM-dd'))))
}

function Write-Failure([string]$Code, [string]$Message, [string]$NextAction) {
    [ordered]@{
        ok = $false
        operation = 'try-business-review'
        code = $Code
        userMessage = $Message
        nextAction = $NextAction
    } | ConvertTo-Json -Depth 6 -Compress
}

try {
    Write-ProgressEvent '[1/6] Preparing the signed built-in sample.'
    $materializedRoot = Join-Path ([IO.Path]::GetTempPath()) ('office-assistant-showcases-' + [Guid]::NewGuid().ToString('N'))
    [void](& (Join-Path $PSScriptRoot 'materialize-showcases.ps1') -DestinationDirectory $materializedRoot)
    $sampleRoot = Join-Path $materializedRoot 'business-review'
    foreach ($relative in @(
        'office-project.json',
        'inputs\prior-report.docx',
        'inputs\current-data.xlsx',
        'inputs\company-presentation-template.pptx',
        'inputs\loose-materials.txt',
        'evidence\brand-profile.json',
        'evidence\brand-theme.json',
        'evidence\enterprise-memory.json',
        'evidence\report-edits.json',
        'evidence\dashboard-edits.json',
        'evidence\presentation-edits.json'
    )) {
        if (-not (Test-Path -LiteralPath (Join-Path $sampleRoot $relative) -PathType Leaf)) {
            throw "The built-in sample is incomplete: '$relative'."
        }
    }

    $OfficeCliPath = Resolve-PinnedExecutable 'runtime-manifest.json' $OfficeCliPath
    $OfficePdfPath = Resolve-PinnedExecutable 'pdf-runtime-manifest.json' $OfficePdfPath
    $missing = @(@($OfficeCliPath, $OfficePdfPath) | Where-Object { -not (Test-Path -LiteralPath $_ -PathType Leaf) })
    if ($missing.Count -gt 0) {
        Write-Failure 'runtime.install_required' '首次体验需要准备本地文件处理组件，尚未下载任何内容。' '请先征得用户同意，再运行包内安装入口；完成后重新执行本示例。'
        exit 2
    }

    if ([string]::IsNullOrWhiteSpace($OutputDirectory)) {
        $documents = [Environment]::GetFolderPath([Environment+SpecialFolder]::MyDocuments)
        if ([string]::IsNullOrWhiteSpace($documents)) { $documents = (Get-Location).Path }
        $OutputDirectory = Join-Path $documents ('Office全能助手-经营月报示例-' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
    }
    $OutputDirectory = [IO.Path]::GetFullPath($OutputDirectory)
    if (Test-Path -LiteralPath $OutputDirectory) {
        throw "Output directory already exists: '$OutputDirectory'."
    }

    $workspace = Join-Path $OutputDirectory '示例材料'
    $deliverables = Join-Path $OutputDirectory '最终交付包'
    $previews = Join-Path $OutputDirectory '成果预览'
    New-Item -ItemType Directory -Path $workspace -Force | Out-Null
    Copy-Item -LiteralPath (Join-Path $sampleRoot 'inputs') -Destination (Join-Path $workspace 'inputs') -Recurse
    New-Item -ItemType Directory -Path (Join-Path $workspace 'evidence') -Force | Out-Null
    foreach ($name in @('brand-profile.json', 'brand-theme.json', 'enterprise-memory.json', 'report-edits.json', 'dashboard-edits.json', 'presentation-edits.json')) {
        Copy-Item -LiteralPath (Join-Path $sampleRoot (Join-Path 'evidence' $name)) -Destination (Join-Path $workspace (Join-Path 'evidence' $name))
    }
    Copy-Item -LiteralPath (Join-Path $sampleRoot 'office-project.json') -Destination (Join-Path $workspace 'signed-sample-project.json')
    $sourceProject = Join-Path $workspace 'signed-sample-project.json'
    $project = Join-Path $workspace 'office-project.json'

    Write-ProgressEvent '[2/6] Rebuilding the Agent-production artifacts and checkpoint chain at runtime.'
    New-RuntimeAgentProject -SourceProject $sourceProject -DestinationProject $project -Workspace $workspace
    Write-ProgressEvent '[3/6] Validating project facts, templates and delivery plan.'
    [void](Invoke-JsonCommand -Executable $OfficePdfPath -Stage 'Project validation' -Arguments @('project-validate', $project))
    Write-ProgressEvent '[4/6] Generating three editable files and their PDFs.'
    $taskId = 'business-review-' + [Guid]::NewGuid().ToString('N')
    $execute = Invoke-JsonCommand -Executable $OfficePdfPath -Stage 'Document generation' -Arguments @('project-execute', $project, '--out-dir', $deliverables, '--officecli', $OfficeCliPath, '--review-mode', 'auto', '--events-jsonl', '--task-id', $taskId)
    Write-ProgressEvent '[5/6] Rendering and independently checking the final package.'
    $check = Invoke-JsonCommand -Executable $OfficePdfPath -Stage 'Delivery verification' -Arguments @('project-check', $project, '--out-dir', $deliverables, '--officecli', $OfficeCliPath, '--render-dir', $previews, '--events-jsonl', '--task-id', $taskId)
    if ($null -eq $execute -or $execute.ok -ne $true -or $execute.committed -ne $true -or $execute.passed -ne $true) {
        throw 'The sample package was not atomically committed.'
    }
    if ($null -eq $check -or $check.ok -ne $true -or $check.verified -ne $true -or $check.passed -ne $true) {
        throw 'The sample package did not pass independent readback.'
    }

    $editable = @('report.docx', 'dashboard.xlsx', 'presentation.pptx') | ForEach-Object { Join-Path $deliverables $_ }
    $pdf = @('report.pdf', 'dashboard.pdf', 'presentation.pdf') | ForEach-Object { Join-Path $deliverables $_ }
    $previewFiles = @(Get-ChildItem -LiteralPath $previews -Filter '*.png' -File -Recurse | Sort-Object FullName | Select-Object -ExpandProperty FullName)
    $guide = @(
        'Office 全能助手经营月报示例已完成。',
        '',
        '可以继续编辑：',
        '  report.docx      经营报告',
        '  dashboard.xlsx   数据看板（保留公式和图表）',
        '  presentation.pptx 管理层汇报',
        '',
        '用于分享或打印：',
        '  report.pdf / dashboard.pdf / presentation.pdf',
        '',
        '下一步：把“示例材料”中的旧报告、数据表和演示模板替换为自己的文件，再让 Office 全能助手生成同样结构的交付包。'
    )
    Set-Content -LiteralPath (Join-Path $OutputDirectory '从这里开始.txt') -Value $guide -Encoding UTF8

    $receipt = [ordered]@{
        ok = $true
        operation = 'try-business-review'
        outputDirectory = $OutputDirectory
        elapsedSeconds = [math]::Round(((Get-Date) - $startedAt).TotalSeconds, 1)
        editableFiles = $editable
        pdfFiles = $pdf
        previewFiles = $previewFiles
        consistencyPassed = $true
        userMessage = '经营月报完整交付包已生成；DOCX、XLSX、PPTX 可以继续编辑，三份 PDF 可直接分享或打印。'
        nextAction = '请把示例材料替换为自己的旧报告、本月数据和公司模板。'
    }
    $receiptPath = Join-Path $OutputDirectory '示例结果.json'
    $receipt | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath $receiptPath -Encoding UTF8

    if (-not $NoOpen) {
        if ($previewFiles.Count -gt 0) { Start-Process -FilePath $previewFiles[0] }
        Start-Process -FilePath $OutputDirectory
    }
    Write-ProgressEvent '[6/6] Complete. Editable sources, PDFs and previews passed verification.'
    $receipt | ConvertTo-Json -Depth 8 -Compress
} catch {
    Write-Failure 'demo.failed' '内置示例没有完成，未把半成品当成交付结果。' ([string]$_.Exception.Message)
    exit 1
} finally {
    if ($null -ne $materializedRoot -and (Test-Path -LiteralPath $materializedRoot)) {
        Remove-Item -LiteralPath $materializedRoot -Recurse -Force
    }
}
