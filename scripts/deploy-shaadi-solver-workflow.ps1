<#
.SYNOPSIS
    Create or update the shaadi-solver-workflow Step Functions state machine.

.DESCRIPTION
    Uses AWS profile "shaadi" and region "ap-south-1" by default.
    The script is idempotent:
      - creates the state machine only when AWS reports that it does not exist;
      - updates the definition and role when it already exists;
      - stops on any other AWS CLI error.

    It reads the existing shaadi-solver Lambda configuration to:
      - use the real function ARN in the definition;
      - set the task timeout to the Lambda timeout plus a buffer, so Step
        Functions does not time out before Lambda returns;
      - reject a Lambda timeout that is not larger than
        SOLVER_TIME_LIMIT_SECONDS.

    The ASL template lives at:
      infra/stepfunctions/shaadi-solver-workflow.asl.json

    The IAM role shaadi-sfn-role must already exist. Create it with:
      scripts/setup-shaadi-sfn-role.ps1

    Run from any directory:
      powershell -ExecutionPolicy Bypass -File .\scripts\deploy-shaadi-solver-workflow.ps1

.PARAMETER StateMachineName
    State machine name. Default: shaadi-solver-workflow.

.PARAMETER FunctionName
    Solver Lambda function name. Default: shaadi-solver.

.PARAMETER RoleName
    Step Functions IAM role name. Default: shaadi-sfn-role.

.PARAMETER TaskTimeoutBufferSeconds
    Seconds added to the Lambda timeout for the task timeout. Default: 30.

.PARAMETER ExecutionTimeoutBufferSeconds
    Seconds added to the task timeout for the execution timeout. Default: 60.

.PARAMETER Profile
    AWS CLI profile. Default: shaadi.

.PARAMETER Region
    AWS region. Default: ap-south-1.
#>

[CmdletBinding()]
param(
    [string]$StateMachineName = "shaadi-solver-workflow",
    [string]$FunctionName = "shaadi-solver",
    [string]$RoleName = "shaadi-sfn-role",
    [int]$TaskTimeoutBufferSeconds = 30,
    [int]$ExecutionTimeoutBufferSeconds = 60,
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

function Test-IsStateMachineNotFoundError {
    param([string]$ErrorText)

    if ([string]::IsNullOrWhiteSpace($ErrorText)) {
        return $false
    }
    return $ErrorText -match '\b(StateMachineDoesNotExist|ResourceNotFoundException|ResourceNotFound)\b'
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

if ($TaskTimeoutBufferSeconds -lt 1) {
    throw "TaskTimeoutBufferSeconds must be at least 1."
}
if ($ExecutionTimeoutBufferSeconds -lt 0) {
    throw "ExecutionTimeoutBufferSeconds must be 0 or more."
}

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$TemplatePath = Join-Path $RepoRoot "infra\stepfunctions\shaadi-solver-workflow.asl.json"

if (-not (Test-Path -LiteralPath $TemplatePath)) {
    throw "ASL template not found: $TemplatePath"
}
if (-not (Get-Command aws -ErrorAction SilentlyContinue)) {
    throw "aws CLI is not available on PATH."
}

# Resolve the AWS account ID.
$identity = (Invoke-Aws -Arguments @("sts", "get-caller-identity")) | ConvertFrom-Json
$AccountId = [string](Get-Property -Object $identity -Name "Account")
if (-not $AccountId) {
    throw "Could not resolve AWS account ID from sts get-caller-identity."
}

# Read the existing solver Lambda configuration and its timeout.
$functionConfig = (Invoke-Aws -Arguments @(
    "lambda", "get-function-configuration", "--function-name", $FunctionName
)) | ConvertFrom-Json
$FunctionArn = [string](Get-Property -Object $functionConfig -Name "FunctionArn")
if (-not $FunctionArn) {
    throw "Could not read FunctionArn for Lambda function $FunctionName."
}

$LambdaTimeout = [int](Get-Property -Object $functionConfig -Name "Timeout")
if ($LambdaTimeout -le 0) {
    throw "Could not read the timeout for Lambda function $FunctionName."
}

$environment = Get-Property -Object $functionConfig -Name "Environment"
$variables = Get-Property -Object $environment -Name "Variables"
$solverTimeLimitRaw = Get-Property -Object $variables -Name "SOLVER_TIME_LIMIT_SECONDS"
$SolverTimeLimit = 30
if ($solverTimeLimitRaw) {
    $parsed = 0
    if (-not [int]::TryParse([string]$solverTimeLimitRaw, [ref]$parsed)) {
        throw "SOLVER_TIME_LIMIT_SECONDS on $FunctionName is not an integer: $solverTimeLimitRaw"
    }
    $SolverTimeLimit = $parsed
}

if ($LambdaTimeout -le $SolverTimeLimit) {
    throw "Lambda timeout ($LambdaTimeout s) must be larger than SOLVER_TIME_LIMIT_SECONDS ($SolverTimeLimit s). Increase the Lambda timeout before deploying."
}

$TaskTimeoutSeconds = $LambdaTimeout + $TaskTimeoutBufferSeconds
$ExecutionTimeoutSeconds = $TaskTimeoutSeconds + $ExecutionTimeoutBufferSeconds

# Verify the Step Functions role exists and get its ARN.
$role = (Invoke-Aws -Arguments @(
    "iam", "get-role", "--role-name", $RoleName
)) | ConvertFrom-Json
$RoleArn = [string](Get-Property -Object (Get-Property -Object $role -Name "Role") -Name "Arn")
if (-not $RoleArn) {
    throw "Could not read the ARN for IAM role $RoleName."
}

# Build the final definition from the template.
$Definition = (Get-Content -LiteralPath $TemplatePath -Raw) `
    -replace "__SOLVER_FUNCTION_ARN__", $FunctionArn `
    -replace "__TASK_TIMEOUT_SECONDS__", [string]$TaskTimeoutSeconds `
    -replace "__EXECUTION_TIMEOUT_SECONDS__", [string]$ExecutionTimeoutSeconds

# Fail early if the rendered definition is not valid JSON.
try {
    $null = $Definition | ConvertFrom-Json
} catch {
    throw "Rendered ASL definition is not valid JSON: $($_.Exception.Message)"
}

$StateMachineArn = "arn:aws:states:$Region`:$AccountId`:stateMachine:$StateMachineName"

$describeResult = Invoke-AwsAllowFailure -Arguments @(
    "stepfunctions", "describe-state-machine", "--state-machine-arn", $StateMachineArn
)
if ($describeResult.ExitCode -eq 0) {
    if ([string]::IsNullOrWhiteSpace($describeResult.StdOut)) {
        throw "describe-state-machine returned empty output for $StateMachineName. Cannot confirm whether the state machine exists."
    }
    $stateMachineExists = $true
}
else {
    $errorText = (@($describeResult.StdErr, $describeResult.StdOut) | Where-Object { $_ }) -join "`n"
    if (-not (Test-IsStateMachineNotFoundError -ErrorText $errorText)) {
        throw "Could not describe state machine $StateMachineName (AWS CLI exit code $($describeResult.ExitCode)). AWS CLI error: $errorText"
    }
    $stateMachineExists = $false
}

if (-not $stateMachineExists) {
    Write-Host "Creating state machine $StateMachineName..."
    $requestJson = @{
        name       = $StateMachineName
        definition = $Definition
        roleArn    = $RoleArn
        type       = "STANDARD"
        tags       = @(
            @{ key = "Project"; value = "shaadi-seating-solver" }
        )
    } | ConvertTo-Json -Depth 10
    $requestFile = Write-TempJsonFile -Content $requestJson
    try {
        $created = (Invoke-Aws -Arguments @(
            "stepfunctions", "create-state-machine",
            "--cli-input-json", (ConvertTo-FileUri -Path $requestFile)
        )) | ConvertFrom-Json
        $StateMachineArn = [string](Get-Property -Object $created -Name "stateMachineArn")
    }
    finally {
        Remove-Item -LiteralPath $requestFile -Force -ErrorAction SilentlyContinue
    }
} else {
    Write-Host "State machine $StateMachineName already exists. Updating definition..."
    $requestJson = @{
        stateMachineArn = $StateMachineArn
        definition      = $Definition
        roleArn         = $RoleArn
    } | ConvertTo-Json -Depth 10
    $requestFile = Write-TempJsonFile -Content $requestJson
    try {
        Invoke-Aws -Arguments @(
            "stepfunctions", "update-state-machine",
            "--cli-input-json", (ConvertTo-FileUri -Path $requestFile)
        ) | Out-Null
    }
    finally {
        Remove-Item -LiteralPath $requestFile -Force -ErrorAction SilentlyContinue
    }
}

# Wait for the state machine to be ACTIVE.
$finalStatus = ""
for ($attempt = 0; $attempt -lt 30; $attempt++) {
    $described = (Invoke-Aws -Arguments @(
        "stepfunctions", "describe-state-machine", "--state-machine-arn", $StateMachineArn
    )) | ConvertFrom-Json
    $finalStatus = [string](Get-Property -Object $described -Name "status")
    if ($finalStatus -eq "ACTIVE") {
        break
    }
    Start-Sleep -Seconds 2
}
if ($finalStatus -ne "ACTIVE") {
    throw "State machine $StateMachineName did not become ACTIVE. Current status: $finalStatus"
}

Write-Host "State machine ready: $StateMachineName"
Write-Host "ARN: $StateMachineArn"
Write-Host "Role ARN: $RoleArn"
Write-Host "Lambda timeout: $LambdaTimeout s; solver time limit: $SolverTimeLimit s"
Write-Host "Task timeout: $TaskTimeoutSeconds s; execution timeout: $ExecutionTimeoutSeconds s"
