# Deploys deploy\<name> to Cloudflare Pages (free plan, static files, commercial use allowed).
# One-time setup by the owner: run `npx wrangler login` (opens a browser) OR set CLOUDFLARE_API_TOKEN and CLOUDFLARE_ACCOUNT_ID.
# Usage: .\scripts\deploy_cloudflare.ps1 [-Name namma-space-r2]
param([string]$Name = 'namma-space-r2')
$ErrorActionPreference = 'Stop'
$root = Resolve-Path (Join-Path $PSScriptRoot '..')
python "$root\scripts\stage_deploy.py" $Name
if ($LASTEXITCODE -ne 0) { exit 1 }
Set-Location $root
npx --yes wrangler whoami | Out-Null
if ($LASTEXITCODE -ne 0) { Write-Error 'Not logged in to Cloudflare. Run: npx wrangler login'; exit 1 }
npx --yes wrangler pages project create $Name --production-branch main 2>$null | Out-Null   # fine if it already exists
npx --yes wrangler pages deploy "deploy\$Name" --project-name $Name --branch main --commit-dirty=true
if ($LASTEXITCODE -ne 0) { exit 1 }
Write-Host "Live: https://$Name.pages.dev"
Write-Host "Check it: node scripts/check_live.mjs https://$Name.pages.dev"
