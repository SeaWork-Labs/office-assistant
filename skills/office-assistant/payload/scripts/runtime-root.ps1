function Resolve-OfficeAssistantRuntimeRoot {
    param([Parameter(Mandatory = $true)][string]$SkillRoot)

    $baseRoot = [string]$env:SKILLHUB_RUNTIME_ROOT
    if ([string]::IsNullOrWhiteSpace($baseRoot)) {
        $userProfile = [Environment]::GetFolderPath([Environment+SpecialFolder]::UserProfile)
        if ([string]::IsNullOrWhiteSpace($userProfile)) {
            throw 'The current user profile directory could not be resolved.'
        }
        $baseRoot = Join-Path $userProfile '.skillhub\runtimes'
    } elseif (-not [IO.Path]::IsPathFullyQualified($baseRoot)) {
        throw 'SKILLHUB_RUNTIME_ROOT must be an absolute path.'
    }

    $resolvedSkillRoot = [IO.Path]::GetFullPath($SkillRoot).TrimEnd([IO.Path]::DirectorySeparatorChar, [IO.Path]::AltDirectorySeparatorChar)
    $resolvedRuntimeRoot = [IO.Path]::GetFullPath((Join-Path $baseRoot 'office-assistant')).TrimEnd([IO.Path]::DirectorySeparatorChar, [IO.Path]::AltDirectorySeparatorChar)
    $skillPrefix = $resolvedSkillRoot + [IO.Path]::DirectorySeparatorChar
    if ($resolvedRuntimeRoot -ceq $resolvedSkillRoot -or $resolvedRuntimeRoot.StartsWith($skillPrefix, [StringComparison]::OrdinalIgnoreCase)) {
        throw 'The Office Assistant Runtime root must be outside the signed Skill directory.'
    }
    return $resolvedRuntimeRoot
}
