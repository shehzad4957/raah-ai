# Redeploys RAAH AI to Cloud Run from the saved service definitions in deploy/services/.
# Uses the existing images, secrets, service accounts, VPC and the stopped Cloud SQL instance (data preserved).
# Usage (Windows PowerShell 5.1, from the repo root):  .\deploy\redeploy.ps1
$ErrorActionPreference = 'Stop'
$project = 'starry-diode-414116'
$region  = 'us-central1'
$dir     = Join-Path $PSScriptRoot 'services'

Write-Host 'Starting Cloud SQL raah-sql (this takes a few minutes)...'
gcloud sql instances patch raah-sql --activation-policy=ALWAYS --project=$project --quiet
if ($LASTEXITCODE -ne 0) { throw 'Cloud SQL start failed' }

# raah-ai first: the web services check it in /health/ready.
foreach ($s in 'raah-ai', 'shadraah') {
    Write-Host "Deploying $s..."
    gcloud run services replace (Join-Path $dir "$s.yaml") --project=$project --region=$region --quiet
    if ($LASTEXITCODE -ne 0) { throw "Deploy of $s failed" }

    # Restore the saved IAM policy (shadraah is public; raah-ai is internal ingress). The old etag is dropped.
    $policy = Get-Content (Join-Path $dir "$s.iam.json") -Raw | ConvertFrom-Json
    $policy.PSObject.Properties.Remove('etag')
    $tmp = Join-Path $env:TEMP "$s.iam.json"
    $policy | ConvertTo-Json -Depth 10 | Out-File -Encoding ascii $tmp
    gcloud run services set-iam-policy $s $tmp --project=$project --region=$region --quiet
    if ($LASTEXITCODE -ne 0) { throw "IAM policy for $s failed" }
    Remove-Item $tmp
}

Write-Host 'Done. App: https://shadraah-140416044456.us-central1.run.app (check /health/ready)'
# raah-web (the superseded first web service) is saved in services/raah-web.yaml but not redeployed.
