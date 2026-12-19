# Solver Lambda v2 — build and update instructions

These steps build the full solver Lambda image and update the existing
`shaadi-solver` function. They use AWS profile `shaadi` and region `ap-south-1`.
No AWS command was run while preparing this file.

## What v2 contains

| Item | Value |
| --- | --- |
| Dockerfile | `infra/solver_lambda_v2/Dockerfile` |
| Build context | `backend/` |
| Base image | `public.ecr.aws/lambda/python:3.13` |
| Handler | `app.solver_lambda_handler.lambda_handler` |
| Requirements | `backend/requirements-solver-lambda.txt` (pinned backend Lambda set plus `boto3==1.45.5`) |
| Health/smoke handler | Not included. v1 files under `lambda_solver/` and `infra/solver_lambda/` are unchanged. |

The handler accepts `{"job_id": "...", "event_id": "..."}` and writes to
DynamoDB. It needs the DynamoDB tables and OR-Tools settings below.

## Exact environment variable names

Names come from `backend/app/core/config.py` (pydantic-settings maps field names
to upper-case environment variables), `backend/app/core/dynamodb.py`, and
`backend/app/solver/optimizer.py`.

| Variable | Value for this deployment | Source |
| --- | --- | --- |
| `PERSISTENCE_BACKEND` | `dynamodb` | `Settings.persistence_backend` |
| `AWS_REGION` | `ap-south-1` | `Settings.aws_region` |
| `EVENTS_TABLE` | `shaadi-events` | `Settings.events_table` |
| `CONSTRAINTS_TABLE` | `shaadi-constraints` | `Settings.constraints_table` |
| `JOBS_TABLE` | `shaadi-jobs` | `Settings.jobs_table` |
| `PLANS_TABLE` | `shaadi-plans` | `Settings.plans_table` |
| `SNAPSHOTS_TABLE` | `shaadi-snapshots` | `Settings.snapshots_table` |
| `SOLVER_TIME_LIMIT_SECONDS` | `30` | `default_options()` reads `os.environ` directly |
| `SOLVER_NUM_WORKERS` | `4` | `default_options()` reads `os.environ` directly |

Notes:

- `AWS_REGION` is reserved by Lambda. The runtime sets it to the function
  region (`ap-south-1`). The update script does not write it to the function
  environment.
- `SOLVER_TIME_LIMIT_SECONDS` and `SOLVER_NUM_WORKERS` must be in the Lambda
  environment because `optimizer.default_options()` reads `os.environ`
  directly, not `Settings`.
- `STATE_MACHINE_ARN` exists in `Settings` but the solver handler does not read
  it. Leave any existing value unchanged.
- The table names match the `Settings` defaults. They are set explicitly so
  the function does not depend on defaults.
- The update script keeps any other existing environment variables.

## Manual build and push (PowerShell)

Run from the repository root:

```powershell
$Profile = "shaadi"
$Region = "ap-south-1"
$Function = "shaadi-solver"
$Repo = "shaadi-solver"
$Tag = "v2"

# Read the existing function architecture (x86_64 or arm64).
$arch = (aws lambda get-function-configuration --function-name $Function --profile $Profile --region $Region --query "Architectures[0]" --output text)
$platform = if ($arch -eq "arm64") { "linux/arm64" } else { "linux/amd64" }

# Resolve the ECR registry and account.
$account = (aws sts get-caller-identity --profile $Profile --region $Region --query "Account" --output text)
$registry = "$account.dkr.ecr.$Region.amazonaws.com"
$image = "$registry/${Repo}:${Tag}"

# Build for the Lambda architecture. Build context is backend/.
docker build --platform $platform -f infra/solver_lambda_v2/Dockerfile -t $image backend

# Log in and push.
aws ecr get-login-password --profile $Profile --region $Region | docker login --username AWS --password-stdin $registry
docker push $image

# Get the pushed digest and use a digest URI for the Lambda update.
$digest = (aws ecr describe-images --repository-name $Repo --image-ids "imageTag=$Tag" --profile $Profile --region $Region --query "imageDetails[0].imageDigest" --output text)
$digestUri = "$($image -replace ':[^:]+$', '')@$digest"

aws lambda update-function-code --function-name $Function --image-uri $digestUri --profile $Profile --region $Region
aws lambda wait function-updated --function-name $Function --profile $Profile --region $Region
```

Update environment variables only if they differ from the running function:

```powershell
aws lambda update-function-configuration --function-name $Function `
  --environment '{"Variables":{"PERSISTENCE_BACKEND":"dynamodb","EVENTS_TABLE":"shaadi-events","CONSTRAINTS_TABLE":"shaadi-constraints","JOBS_TABLE":"shaadi-jobs","PLANS_TABLE":"shaadi-plans","SNAPSHOTS_TABLE":"shaadi-snapshots","SOLVER_TIME_LIMIT_SECONDS":"30","SOLVER_NUM_WORKERS":"4"}}' `
  --profile $Profile --region $Region
aws lambda wait function-updated --function-name $Function --profile $Profile --region $Region
```

`update-function-configuration --environment` replaces the whole map. The
PowerShell script merges existing variables first; if you run the manual
command, include any extra variables the function already has.

## Idempotent PowerShell script

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\update-shaadi-solver-v2.ps1
```

Optional parameters:

```powershell
.\scripts\update-shaadi-solver-v2.ps1 `
  -FunctionName shaadi-solver `
  -EcrRepository shaadi-solver `
  -ImageTag v2 `
  -Profile shaadi `
  -Region ap-south-1 `
  -SolverTimeLimitSeconds 30 `
  -SolverNumWorkers 4
```

Use `-SkipBuild` to push an image that already exists locally.

The script:

1. Reads the existing function configuration and matches the Docker build
   platform to its architecture.
2. Builds `backend/` with `infra/solver_lambda_v2/Dockerfile` and pushes it
   to the existing `shaadi-solver` ECR repository.
3. Reads the ECR image digest. It compares the Lambda resolved image URI with
   the digest URI and skips the code update if they match.
4. Merges the required environment variables with existing function
   variables and skips the configuration update if nothing changed.
5. Waits for each update and reports the final image and state.

Running the script twice with the same image and values makes no AWS update on
the second run.

## Post-update checks (run manually)

```powershell
aws lambda get-function-configuration --function-name shaadi-solver --profile shaadi --region ap-south-1 --query "{State:State,LastUpdateStatus:LastUpdateStatus,Code:Code,Environment:Environment.Variables,Architectures:Architectures,Timeout:Timeout,MemorySize:MemorySize}"
```

Then invoke the function with a queued job from DynamoDB:

```powershell
aws lambda invoke --function-name shaadi-solver --profile shaadi --region ap-south-1 --payload '{"job_id":"<job_id>","event_id":"<event_id>"}' --cli-binary-format raw-in-base64-out response.json
```

## Deployment requirements

- The ECR repository must already exist in `ap-south-1`.
- The Lambda execution role needs DynamoDB read/write access to the five
  tables used by the handler.
- The function timeout must be larger than `SOLVER_TIME_LIMIT_SECONDS` plus
  DynamoDB and cold-start time. The script does not change timeout, memory,
  role, or architecture.
- The existing function must be able to pull the pushed ECR image.
- Docker with `buildx` must be available. Building `linux/arm64` on an
  `x86_64` machine needs buildx emulation support.
