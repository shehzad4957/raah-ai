# Takes RAAH AI offline without losing data: deletes the Cloud Run services and stops Cloud SQL.
# Keeps images, secrets, service accounts, VPC, jobs and the database. Redeploy with .\deploy\redeploy.ps1.
# Run after any manual change to a live service, re-export first:
#   gcloud run services describe <name> --format=export > deploy\services\<name>.yaml
$ErrorActionPreference = 'Stop'
$project = 'starry-diode-414116'
$region  = 'us-central1'

foreach ($s in 'shadraah', 'raah-web', 'raah-ai') {
    $exists = gcloud run services list --project=$project --region=$region --filter="metadata.name=$s" --format='value(metadata.name)'
    if ($exists) { gcloud run services delete $s --project=$project --region=$region --quiet }
}
gcloud sql instances patch raah-sql --activation-policy=NEVER --project=$project --quiet
Write-Host 'Offline. Cloud SQL stopped (storage still billed, a few USD/month).'
