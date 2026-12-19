<#
.SYNOPSIS
    Create or configure the shaadi-sfn-role IAM role for Step Functions.

.DESCRIPTION
    Uses AWS profile "shaadi" and region "ap-south-1" by default.
    The script is idempotent:
      - creates the role only when it does not exist;
      - updates the trust policy when the role already exists;
      - puts the fixed inline policy, replacing the same policy name in place.

    Policy templates live in infra/iam/shaadi-sfn-role/:
      - trust-policy.json
      - permissions-policy.json

    No managed policies are attached. Existing inline policies with other
    names on the role are not changed.

    Run from any directory:
      powershell -ExecutionPolicy Bypass -File .\scripts\setup-shaadi-sfn-role.ps1

.PARAMETER RoleName
    IAM role name. Default: shaadi-sfn-role.

.PARAMETER PolicyName
    Inline permission policy name. Default: shaadi-sfn-policy.

.PARAMETER FunctionName
    Solver Lambda function the state machine invokes. Default: shaadi-solver.

.PARAMETER StateMachineNamePattern
    State machine name pattern allowed in the trust policy SourceArn.
    Default: shaadi-* (all state machines in the account and region).

.PARAMETER Profile
    AWS CLI profile. Default: shaadi.

.PARAMETER Region
    AWS region. Default: ap-south-1.
#>

[CmdletBinding()]
param(
    [string]$RoleName = "shaadi-sfn-role",
    [string]$PolicyName = "shaadi-sfn-policy",
    [string]$FunctionName = "shaadi-solver",
    [string]$StateMachineNamePattern = "shaadi-*",
    [string]$Profile = "shaadi",
    [string]$Region = "ap-south-1"
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

function Invoke-Aws {
    param([Parameter(Mandatory = $true)][string[]]$Arguments)

    $output = & aws @Arguments --profile $Profile --region $Region --output json
    $code = $LASTEXITCODE
    if ($code -ne 0) {
        throw "AWS CLI command failed with exit code $code`: aws $($Arguments -join ' ')"
    }
    return $output
}

function Get-Property {
    param(
        [object]$Object,
        [string]$Name
    )

    if ($null -eq $Object) {
        return $null
    }
    if ($Object.PSObject.Properties.Name -contains $Name) {
        return $Object.$Name
    }
    return $null
}

function Invoke-AwsAllowFailure {
    param([Parameter(Mandatory = $true)][string[]]$Arguments)

    $stderrPath = [System.IO.Path]::GetTempFileName()
    try {
        $previousErrorAction = $ErrorActionPreference
        $ErrorActionPreference = "Continue"
        try {
            $stdout = & aws @Arguments --profile $Profile --region $Region --output json 2>$stderrPath
            $exitCode = $LASTEXITCODE
        }
        finally {
            $ErrorActionPreference = $previousErrorAction
        }

        $stderr = ""
        if (Test-Path -LiteralPath $stderrPath) {
            $stderr = [string](Get-Content -LiteralPath $stderrPath -Raw -ErrorAction SilentlyContinue)
        }

        return [pscustomobject]@{
            ExitCode = $exitCode
            StdOut   = [string]($stdout -join "`n")
            StdErr   = $stderr
        }
    }
    finally {
        Remove-Item -LiteralPath $stderrPath -Force -ErrorAction SilentlyContinue
    }
}

function Test-IsRoleNotFoundError {
    param([string]$ErrorText)

    if ([string]::IsNullOrWhiteSpace($ErrorText)) {
        return $false
    }
    return $ErrorText -match '\bNoSuchEntity(?:Exception)?\b'
}

function Write-TempJsonFile {
    param([string]$Content)

    $path = [System.IO.Path]::GetTempFileName()
    $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($path, $Content, $utf8NoBom)
    return $path
}

function ConvertTo-FileUri {
    param([string]$Path)

    $full = [System.IO.Path]::GetFullPath($Path) -replace '\\', '/'
    if (-not $full.StartsWith('/')) {
        $full = '/' + $full
    }
    return "file://$full"
}

if ($StateMachineNamePattern -notmatch '^[A-Za-z0-9_-]+\*?$') {
    throw "StateMachineNamePattern must contain only letters, digits, '-', '_' and an optional trailing '*'."
}

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$PolicyDir = Join-Path $RepoRoot "infra\iam\shaadi-sfn-role"
$TrustTemplatePath = Join-Path $PolicyDir "trust-policy.json"
$PermissionsTemplatePath = Join-Path $PolicyDir "permissions-policy.json"

if (-not (Test-Path -LiteralPath $TrustTemplatePath)) {
    throw "Trust policy template not found: $TrustTemplatePath"
}
if (-not (Test-Path -LiteralPath $PermissionsTemplatePath)) {
    throw "Permissions policy template not found: $PermissionsTemplatePath"
}
if (-not (Get-Command aws -ErrorAction SilentlyContinue)) {
    throw "aws CLI is not available on PATH."
}

# Resolve the AWS account ID used in policy ARNs and trust conditions.
$identity = (Invoke-Aws -Arguments @("sts", "get-caller-identity")) | ConvertFrom-Json
$AccountId = [string](Get-Property -Object $identity -Name "Account")
if (-not $AccountId) {
    throw "Could not resolve AWS account ID from sts get-caller-identity."
}

$TrustPolicy = (Get-Content -LiteralPath $TrustTemplatePath -Raw) `
    -replace "__ACCOUNT_ID__", $AccountId `
    -replace "__REGION__", $Region `
    -replace "__STATE_MACHINE_PATTERN__", $StateMachineNamePattern

$PermissionsPolicy = (Get-Content -LiteralPath $PermissionsTemplatePath -Raw) `
    -replace "__ACCOUNT_ID__", $AccountId `
    -replace "__REGION__", $Region `
    -replace "__FUNCTION_NAME__", $FunctionName

$TrustFile = Write-TempJsonFile -Content $TrustPolicy
$PermissionsFile = Write-TempJsonFile -Content $PermissionsPolicy

try {
    # Check whether the role already exists.
    $getRoleResult = Invoke-AwsAllowFailure -Arguments @(
        "iam", "get-role", "--role-name", $RoleName
    )
    if ($getRoleResult.ExitCode -eq 0) {
        if ([string]::IsNullOrWhiteSpace($getRoleResult.StdOut)) {
            throw "iam get-role returned empty output for role $RoleName. Cannot confirm whether the role exists."
        }
        try {
            $null = $getRoleResult.StdOut | ConvertFrom-Json
        }
        catch {
            throw "iam get-role returned invalid JSON for role ${RoleName}: $($_.Exception.Message)"
        }
        $roleExists = $true
    }
    else {
        $errorText = (@($getRoleResult.StdErr, $getRoleResult.StdOut) | Where-Object { $_ }) -join "`n"
        if (-not (Test-IsRoleNotFoundError -ErrorText $errorText)) {
            throw "Could not check whether IAM role $RoleName exists (AWS CLI exit code $($getRoleResult.ExitCode)). AWS CLI error: $errorText"
        }
        $roleExists = $false
    }

    if (-not $roleExists) {
        Write-Host "Creating IAM role $RoleName..."
        $created = (Invoke-Aws -Arguments @(
            "iam", "create-role",
            "--role-name", $RoleName,
            "--assume-role-policy-document", (ConvertTo-FileUri -Path $TrustFile),
            "--description", "Step Functions role for shaadi optimization workflows",
            "--tags", "Key=Project,Value=shaadi-seating-solver"
        )) | ConvertFrom-Json
        $RoleArn = [string](Get-Property -Object (Get-Property -Object $created -Name "Role") -Name "Arn")
    } else {
        Write-Host "IAM role $RoleName already exists. Updating trust policy..."
        $updated = (Invoke-Aws -Arguments @(
            "iam", "update-assume-role-policy",
            "--role-name", $RoleName,
            "--policy-document", (ConvertTo-FileUri -Path $TrustFile)
        )) | ConvertFrom-Json
        $RoleArn = [string](Get-Property -Object (Get-Property -Object $updated -Name "Role") -Name "Arn")
        if (-not $RoleArn) {
            $fetched = (Invoke-Aws -Arguments @(
                "iam", "get-role", "--role-name", $RoleName
            )) | ConvertFrom-Json
            $RoleArn = [string](Get-Property -Object (Get-Property -Object $fetched -Name "Role") -Name "Arn")
        }
    }

    Write-Host "Applying inline policy $PolicyName to $RoleName..."
    Invoke-Aws -Arguments @(
        "iam", "put-role-policy",
        "--role-name", $RoleName,
        "--policy-name", $PolicyName,
        "--policy-document", (ConvertTo-FileUri -Path $PermissionsFile)
    ) | Out-Null

    if (-not $RoleArn) {
        $fetched = (Invoke-Aws -Arguments @(
            "iam", "get-role", "--role-name", $RoleName
        )) | ConvertFrom-Json
        $RoleArn = [string](Get-Property -Object (Get-Property -Object $fetched -Name "Role") -Name "Arn")
    }

    Write-Host "Role ready: $RoleName"
    Write-Host "Role ARN: $RoleArn"
    Write-Host "Trust policy: $TrustTemplatePath"
    Write-Host "Inline policy: $PolicyName ($PermissionsTemplatePath)"
}
finally {
    Remove-Item -LiteralPath $TrustFile -Force -ErrorAction SilentlyContinue
    Remove-Item -LiteralPath $PermissionsFile -Force -ErrorAction SilentlyContinue
}
