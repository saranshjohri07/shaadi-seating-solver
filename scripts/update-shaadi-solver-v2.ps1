<#
.SYNOPSIS
    Build the solver Lambda v2 image, push it to ECR, and update the existing
    shaadi-solver Lambda function idempotently.

.DESCRIPTION
    Uses AWS profile "shaadi" and region "ap-south-1" by default.
    The script reads the current Lambda configuration first and:
      - merges the required environment variables with existing variables;
      - skips the environment update when nothing changed;
      - compares the Lambda resolved image digest with the pushed ECR digest;
      - skips the code update when the function already runs that digest.

    Run from any directory:
      powershell -ExecutionPolicy Bypass -File .\scripts\update-shaadi-solver-v2.ps1

.PARAMETER FunctionName
    Existing Lambda function name. Default: shaadi-solver.

.PARAMETER EcrRepository
    Existing ECR repository name. Default: shaadi-solver.

.PARAMETER ImageTag
    ECR image tag to build and push. Default: v2.

.PARAMETER Profile
    AWS CLI profile. Default: shaadi.

.PARAMETER Region
    AWS region. Default: ap-south-1.

.PARAMETER SolverTimeLimitSeconds
    Value for SOLVER_TIME_LIMIT_SECONDS. Default: 30.

.PARAMETER SolverNumWorkers
    Value for SOLVER_NUM_WORKERS. Default: 4.

.PARAMETER SkipBuild
    Skip docker build. The image must already exist locally with the target URI.
#>

[CmdletBinding()]
param(
    [string]$FunctionName = "shaadi-solver",
    [string]$EcrRepository = "shaadi-solver",
    [string]$ImageTag = "v2",
    [string]$Profile = "shaadi",
    [string]$Region = "ap-south-1",
    [int]$SolverTimeLimitSeconds = 30,
    [int]$SolverNumWorkers = 4,
    [switch]$SkipBuild
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

function Invoke-Aws {
    param(
        [Parameter(Mandatory = $true)][string[]]$Arguments,
        [switch]$AllowEmpty
    )

    $output = & aws @Arguments --profile $Profile --region $Region --output json
    $code = $LASTEXITCODE
    if ($code -ne 0) {
        throw "AWS CLI command failed with exit code $code`: aws $($Arguments -join ' ')"
    }
    if ($AllowEmpty -and -not $output) {
        return $null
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

function Get-CodeImageUri {
    param([object]$Config)

    $code = Get-Property -Object $Config -Name "Code"
    if ($null -eq $code) {
        return ""
    }
    $resolved = Get-Property -Object $code -Name "ResolvedImageUri"
    if ($resolved) {
        return [string]$resolved
    }
    $imageUri = Get-Property -Object $code -Name "ImageUri"
    if ($imageUri) {
        return [string]$imageUri
    }
    return ""
}

function Wait-FunctionUpdated {
    param([string]$Name)

    & aws lambda wait function-updated --function-name $Name --profile $Profile --region $Region
    if ($LASTEXITCODE -ne 0) {
        throw "Lambda function $Name did not finish updating."
    }

    $config = (Invoke-Aws -Arguments @(
        "lambda", "get-function-configuration", "--function-name", $Name
    )) | ConvertFrom-Json

    $lastUpdateStatus = Get-Property -Object $config -Name "LastUpdateStatus"
    $lastUpdateReason = Get-Property -Object $config -Name "LastUpdateReason"
    if ($lastUpdateStatus -and $lastUpdateStatus -ne "Successful") {
        throw "Lambda update status is $lastUpdateStatus`: $lastUpdateReason"
    }
    $state = Get-Property -Object $config -Name "State"
    if ($state -and $state -ne "Active") {
        throw "Lambda state is $state."
    }
    return $config
}

function Test-EnvironmentEqual {
    param(
        [hashtable]$Left,
        [hashtable]$Right
    )

    if ($Left.Count -ne $Right.Count) {
        return $false
    }
    foreach ($key in $Right.Keys) {
        if (-not $Left.ContainsKey($key)) {
            return $false
        }
        if ([string]$Left[$key] -ne [string]$Right[$key]) {
            return $false
        }
    }
    return $true
}

# Resolve repository paths.
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$BackendDir = Join-Path $RepoRoot "backend"
$Dockerfile = Join-Path $RepoRoot "infra\solver_lambda_v2\Dockerfile"

if (-not (Test-Path -LiteralPath $Dockerfile)) {
    throw "Dockerfile not found: $Dockerfile"
}
if (-not (Test-Path -LiteralPath (Join-Path $BackendDir "app\solver_lambda_handler.py"))) {
    throw "Solver handler not found under $BackendDir\app."
}
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    throw "docker CLI is not available on PATH."
}
if (-not (Get-Command aws -ErrorAction SilentlyContinue)) {
    throw "aws CLI is not available on PATH."
}

Write-Host "Reading current Lambda configuration for $FunctionName..."
$current = (Invoke-Aws -Arguments @(
    "lambda", "get-function-configuration", "--function-name", $FunctionName
)) | ConvertFrom-Json

# Resolve the AWS account and ECR repository URI.
$identity = (Invoke-Aws -Arguments @("sts", "get-caller-identity")) | ConvertFrom-Json
$AccountId = [string]$identity.Account
if (-not $AccountId) {
    throw "Could not resolve AWS account ID from sts get-caller-identity."
}

$repo = (Invoke-Aws -Arguments @(
    "ecr", "describe-repositories", "--repository-names", $EcrRepository
)) | ConvertFrom-Json
$RepositoryUri = [string]$repo.repositories[0].repositoryUri
if (-not $RepositoryUri) {
    throw "ECR repository $EcrRepository was not found in $Region."
}

$Registry = "$AccountId.dkr.ecr.$Region.amazonaws.com"
$TargetTagUri = "$RepositoryUri`:$ImageTag"

# Match the build architecture to the existing Lambda function.
$Architecture = "x86_64"
$architectures = Get-Property -Object $current -Name "Architectures"
if ($architectures -and $architectures.Count -gt 0) {
    $Architecture = [string]$architectures[0]
}
if ($Architecture -eq "arm64") {
    $Platform = "linux/arm64"
} elseif ($Architecture -eq "x86_64") {
    $Platform = "linux/amd64"
} else {
    throw "Unsupported Lambda architecture: $Architecture"
}
Write-Host "Lambda architecture: $Architecture ($Platform)"

# Required environment variables, verified from backend/app/core/config.py,
# backend/app/core/dynamodb.py and backend/app/solver/optimizer.py.
# AWS_REGION is reserved by Lambda and is set automatically to the function
# region, so the script does not write it.
$RequiredEnvironment = @{
    PERSISTENCE_BACKEND         = "dynamodb"
    EVENTS_TABLE                = "shaadi-events"
    CONSTRAINTS_TABLE           = "shaadi-constraints"
    JOBS_TABLE                  = "shaadi-jobs"
    PLANS_TABLE                 = "shaadi-plans"
    SNAPSHOTS_TABLE             = "shaadi-snapshots"
    SOLVER_TIME_LIMIT_SECONDS   = [string]$SolverTimeLimitSeconds
    SOLVER_NUM_WORKERS          = [string]$SolverNumWorkers
}

$MergedEnvironment = @{}
$currentEnvironment = Get-Property -Object $current -Name "Environment"
$currentVariables = Get-Property -Object $currentEnvironment -Name "Variables"
if ($currentVariables) {
    $currentVariables.PSObject.Properties | ForEach-Object {
        $MergedEnvironment[$_.Name] = [string]$_.Value
    }
}
$ExistingEnvironment = @{}
foreach ($key in $MergedEnvironment.Keys) {
    $ExistingEnvironment[$key] = [string]$MergedEnvironment[$key]
}
foreach ($key in $RequiredEnvironment.Keys) {
    $MergedEnvironment[$key] = [string]$RequiredEnvironment[$key]
}
$EnvironmentChanged = -not (Test-EnvironmentEqual -Left $ExistingEnvironment -Right $MergedEnvironment)

# Build the image if requested.
if (-not $SkipBuild) {
    Write-Host "Building $TargetTagUri for $Platform..."
    & docker build --platform $Platform -f $Dockerfile -t $TargetTagUri $BackendDir
    if ($LASTEXITCODE -ne 0) {
        throw "docker build failed with exit code $LASTEXITCODE."
    }
}

# Log in to ECR and push the image.
Write-Host "Logging in to ECR registry $Registry..."
$loginPassword = (& aws ecr get-login-password --profile $Profile --region $Region)
if ($LASTEXITCODE -ne 0 -or -not $loginPassword) {
    throw "Could not get an ECR login token."
}
$loginPassword | & docker login --username AWS --password-stdin $Registry
if ($LASTEXITCODE -ne 0) {
    throw "docker login failed with exit code $LASTEXITCODE."
}

Write-Host "Pushing $TargetTagUri..."
& docker push $TargetTagUri
if ($LASTEXITCODE -ne 0) {
    throw "docker push failed with exit code $LASTEXITCODE."
}

# Use the ECR digest so repeated runs compare exact image content.
$imageDetails = (Invoke-Aws -Arguments @(
    "ecr", "describe-images",
    "--repository-name", $EcrRepository,
    "--image-ids", "imageTag=$ImageTag"
)) | ConvertFrom-Json
$ImageDigest = [string]$imageDetails.imageDetails[0].imageDigest
if (-not $ImageDigest) {
    throw "Could not read image digest for $EcrRepository`:$ImageTag."
}
$TargetDigestUri = "$RepositoryUri@$ImageDigest"

# Check which digest the Lambda currently runs.
$CurrentImage = Get-CodeImageUri -Config $current
$ImageChanged = ($CurrentImage -ne $TargetDigestUri)

if (-not $EnvironmentChanged -and -not $ImageChanged) {
    Write-Host "No changes required. $FunctionName already uses $TargetDigestUri with the required environment."
    exit 0
}

# Update environment variables first when needed.
if ($EnvironmentChanged) {
    Write-Host "Updating environment variables on $FunctionName..."
    $environmentJson = @{ Variables = $MergedEnvironment } | ConvertTo-Json -Compress -Depth 4
    Invoke-Aws -Arguments @(
        "lambda", "update-function-configuration",
        "--function-name", $FunctionName,
        "--environment", $environmentJson
    ) | Out-Null
    $current = Wait-FunctionUpdated -Name $FunctionName
} else {
    Write-Host "Environment variables already match. Skipping environment update."
}

# Update the container image when needed.
if ($ImageChanged) {
    Write-Host "Updating function code to $TargetDigestUri..."
    Invoke-Aws -Arguments @(
        "lambda", "update-function-code",
        "--function-name", $FunctionName,
        "--image-uri", $TargetDigestUri
    ) | Out-Null
    $current = Wait-FunctionUpdated -Name $FunctionName
} else {
    Write-Host "Function code already uses $TargetDigestUri. Skipping code update."
}

$finalImage = Get-CodeImageUri -Config $current
$finalState = Get-Property -Object $current -Name "State"
$finalStatus = Get-Property -Object $current -Name "LastUpdateStatus"

Write-Host "Update complete for $FunctionName."
Write-Host "Image: $finalImage"
Write-Host "State: $finalState, LastUpdateStatus: $finalStatus"
