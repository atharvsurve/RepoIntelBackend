# Acceptance smoke test for the RepoIntel FastAPI service (dev mode, local vectors, cloud off)
$ErrorActionPreference = "Stop"

$Root = Resolve-Path (Join-Path $PSScriptRoot "..")
$Py = Join-Path $Root ".venv\Scripts\python.exe"
$SmokeDir = Join-Path $env:TEMP ("repointel_smoke_" + [guid]::NewGuid().ToString("N").Substring(0, 8))
New-Item -ItemType Directory -Path $SmokeDir | Out-Null

$env:REPOINTEL_ENV = "dev"
$env:REPOINTEL_STORAGE_ROOT = $SmokeDir
$env:REPOINTEL_VECTOR_BACKEND = "faiss"
$env:REPOINTEL_EMBEDDING_PROVIDER = "hash"
$env:REPOINTEL_ALLOW_CLOUD = "false"
$env:REPOINTEL_EMBEDDED_WORKER = "true"

Write-Host "[1/6] Creating dev API key..."
$KeyJson = & $Py -m app.main api-key create --name "smoke-key" --scopes "read,write,admin" | ConvertFrom-Json
$ApiKey = $KeyJson.api_key
$Headers = @{ Authorization = "Bearer $ApiKey" }

$Port = 8019
$BaseUrl = "http://127.0.0.1:$Port"
Write-Host "[2/6] Starting uvicorn on $BaseUrl..."
$ServerOut = Join-Path $SmokeDir "uvicorn.out.log"
$ServerErr = Join-Path $SmokeDir "uvicorn.err.log"
$Proc = Start-Process -FilePath $Py -ArgumentList "-m", "uvicorn", "app.api.main:create_app", "--factory", "--host", "127.0.0.1", "--port", "$Port" -WorkingDirectory $Root -RedirectStandardOutput $ServerOut -RedirectStandardError $ServerErr -PassThru

try {
    for ($i = 0; $i -lt 40; $i++) {
        try {
            $r = Invoke-RestMethod -Uri "$BaseUrl/api/v1/health/ready" -Method Get
            if ($r.status -eq "ready") { break }
        } catch {
            Start-Sleep -Milliseconds 250
        }
    }

    Write-Host "[3/6] Packaging and uploading sample repository ZIP..."
    $SampleDir = Join-Path $Root "tests\fixtures\synthetic_booking_repo"
    $ZipPath = Join-Path $SmokeDir "sample.zip"
    Compress-Archive -Path (Join-Path $SampleDir "*") -DestinationPath $ZipPath -Force

    $RepoRespJson = & curl.exe -sS -X POST -H "Authorization: Bearer $ApiKey" -F "file=@$ZipPath" "$BaseUrl/api/v1/repositories/upload"
    $RepoResp = $RepoRespJson | ConvertFrom-Json
    $RepoId = $RepoResp.id
    Write-Host "  Uploaded repo_id=$RepoId; waiting for ready..."

    for ($i = 0; $i -lt 80; $i++) {
        $Det = Invoke-RestMethod -Uri "$BaseUrl/api/v1/repositories/$RepoId" -Method Get -Headers $Headers
        if ($Det.status -eq "ready") { break }
        if ($Det.status -eq "failed") { throw "Ingest failed: $($Det.error_message)" }
        Start-Sleep -Milliseconds 250
    }

    Write-Host "[4/6] Calling search and context endpoints..."
    $SearchBody = @{ query = "createBooking"; k = 3; mode = "rrf" } | ConvertTo-Json
    $SearchResp = Invoke-RestMethod -Uri "$BaseUrl/api/v1/repositories/$RepoId/search" -Method Post -Headers $Headers -ContentType "application/json" -Body $SearchBody
    Write-Host "  Search hits: $($SearchResp.hits.Count)"

    $CtxBody = @{ query = "How does createBooking work?"; token_budget = 1200 } | ConvertTo-Json
    $CtxResp = Invoke-RestMethod -Uri "$BaseUrl/api/v1/repositories/$RepoId/context" -Method Post -Headers $Headers -ContentType "application/json" -Body $CtxBody
    Write-Host "  Context tokens: $($CtxResp.total_token_count)"

    Write-Host "[5/6] Starting baseline ask run (local provider, cloud off)..."
    $RunBody = @{ task_type = "ask"; query = "How does createBooking work?"; mode = "baseline"; allow_cloud = $false } | ConvertTo-Json
    $RunResp = Invoke-RestMethod -Uri "$BaseUrl/api/v1/repositories/$RepoId/runs" -Method Post -Headers $Headers -ContentType "application/json" -Body $RunBody
    $RunId = $RunResp.id

    for ($i = 0; $i -lt 60; $i++) {
        $RDet = Invoke-RestMethod -Uri "$BaseUrl/api/v1/runs/$RunId" -Method Get -Headers $Headers
        if ($RDet.status -in @("completed", "failed", "cancelled")) { break }
        Start-Sleep -Milliseconds 250
    }
    $EventsText = & curl.exe -sS -N -H "Authorization: Bearer $ApiKey" "$BaseUrl/api/v1/runs/$RunId/events"
    Write-Host "[6/6] Streamed events:`n$EventsText"
    Write-Host "Final run status=$($RDet.status) stop_reason=$($RDet.stop_reason) verified=$($RDet.verified)"
} finally {
    if ($Proc -and -not $Proc.HasExited) {
        Stop-Process -Id $Proc.Id -Force
    }
    Remove-Item -Path $SmokeDir -Recurse -Force -ErrorAction SilentlyContinue
}
