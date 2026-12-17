# Step 2 (GPU): COLMAP 4.2.1 CUDA build. Same output as run_colmap.py, much faster feature extraction and matching.
# Usage: .\pipeline\run_colmap_gpu.ps1 data\work [-Matcher sequential|exhaustive] [-Overlap 20] [-MaxFeatures 8192] [-FocalPx 1160] [-Mapper mapper|global_mapper]
#        [-Features sift|aliked] [-LightGlue]
param(
  [Parameter(Mandatory=$true)][string]$Work,
  [ValidateSet('sequential','exhaustive')][string]$Matcher = 'sequential',
  [int]$Overlap = 20,
  [ValidateSet('mapper','global_mapper')][string]$Mapper = 'mapper',
  [ValidateSet('sift','aliked')][string]$Features = 'sift',
  [switch]$LightGlue,
  [switch]$Levels,              # the venue has steps or a stage (see repair_poses.py --levels)
  [int]$MaxFeatures = 8192,
  [double]$FocalPx = 0          # focal length in pixels of the extracted frames (phone video carries none); 0 = unknown
)
$ErrorActionPreference = 'Stop'
$colmap = Join-Path $PSScriptRoot '..\tools\colmap\app\bin\colmap.exe'
$images = Join-Path $Work 'images'
$dir    = Join-Path $Work 'colmap'
$sparse = Join-Path $dir 'sparse'
$db     = Join-Path $dir 'database.db'
$ds     = Join-Path $Work 'brush_dataset'
if (-not (Test-Path "$images\*.jpg")) { throw "no .jpg frames in $images; run extract_frames.py first" }
if (Test-Path $dir) { Remove-Item $dir -Recurse -Force }
New-Item -ItemType Directory -Force $sparse | Out-Null
function Step($name, [scriptblock]$b) { $t = Get-Date; & $b; if ($LASTEXITCODE -ne 0) { throw "$name failed ($LASTEXITCODE)" }; "{0}: {1:n0}s" -f $name, ((Get-Date) - $t).TotalSeconds }

if ($Features -eq 'aliked') {
  $dlls = @((Join-Path $PSScriptRoot '..\tools\cuda_rt\nvidia\cuda_runtime\bin')) + ($env:NAMMA_CUDA_DLLS -split ';' | Where-Object { $_ })
  $env:PATH = (($dlls | Where-Object { Test-Path $_ }) -join ';') + ';' + $env:PATH
  $featArgs = @('--FeatureExtraction.type', 'ALIKED_N16ROT', '--AlikedExtraction.max_num_features', 4096)
  $matchType = if ($LightGlue) { 'ALIKED_LIGHTGLUE' } else { 'ALIKED_BRUTEFORCE' }
} else {
  $featArgs = @('--SiftExtraction.max_num_features', $MaxFeatures)
  $matchType = if ($LightGlue) { 'SIFT_LIGHTGLUE' } else { 'SIFT_BRUTEFORCE' }
}
$camArgs = @('--ImageReader.single_camera', 1, '--ImageReader.camera_model', 'SIMPLE_RADIAL')
if ($FocalPx -gt 0) {
  Add-Type -AssemblyName System.Drawing
  $first = [System.Drawing.Image]::FromFile((Get-ChildItem "$images\*.jpg" | Select-Object -First 1).FullName)
  $camArgs += @('--ImageReader.camera_params', ('{0},{1},{2},0' -f $FocalPx, ($first.Width / 2), ($first.Height / 2)))
  $first.Dispose()
}
# every clip gets its own camera: two phones (or two zoom settings) do not share a focal length
$lists = @(Get-ChildItem (Join-Path $Work 'clips') -Filter *.txt -ErrorAction SilentlyContinue | Sort-Object Name)
if ($lists.Count -gt 1) {
  foreach ($l in $lists) {
    Step "features $($l.BaseName)" { & $colmap feature_extractor --database_path $db --image_path $images --image_list_path $l.FullName @camArgs @featArgs | Out-Null }
  }
} else {
  Step 'features' { & $colmap feature_extractor --database_path $db --image_path $images @camArgs @featArgs | Out-Null }
}
if ($Matcher -eq 'sequential') {
  Step 'matching' { & $colmap sequential_matcher --database_path $db --FeatureMatching.type $matchType `
    --SequentialMatching.overlap $Overlap --SequentialMatching.quadratic_overlap 1 `
    --SequentialMatching.loop_detection 1 --SequentialMatching.loop_detection_period 4 --SequentialMatching.loop_detection_num_images 60 | Out-Null }
} else {
  Step 'matching' { & $colmap exhaustive_matcher --database_path $db --FeatureMatching.type $matchType | Out-Null }
}
# the global mapper relies on a focal length: without one from the caller, estimate it from the image pairs first
if ($Mapper -eq 'global_mapper' -and $FocalPx -le 0) {
  Step 'focal' { & $colmap view_graph_calibrator --database_path $db | Out-Null }
}
# COLMAP's settings for video (global bundle adjustment less often) and the GPU solver where it is available
$mapArgs = if ($Mapper -eq 'mapper') { @('--Mapper.ba_global_frames_ratio', 1.4, '--Mapper.ba_global_points_ratio', 1.4, '--Mapper.ba_use_gpu', 1) } else { @() }
Step 'mapping' { & $colmap $Mapper --database_path $db --image_path $images --output_path $sparse @mapArgs | Out-Null }

# pick the model with most registered images
$best = Get-ChildItem $sparse -Directory | Sort-Object { (Get-Item "$($_.FullName)\images.bin").Length } -Descending | Select-Object -First 1
if (-not $best) { throw "COLMAP produced no model; recapture with more overlap" }
# remove wrongly placed cameras (a stretch can end up at the wrong height) and place them again against the good model
$py = Join-Path $PSScriptRoot '..\.venv\Scripts\python.exe'
if (-not (Test-Path $py)) { $py = 'python' }
$lv = @(if ($Levels) { '--levels' })
Step 'repair' { & $py (Join-Path $PSScriptRoot 'repair_poses.py') $best.FullName $db $images --colmap $colmap --report (Join-Path $Work 'pose_repair_report.json') @lv }

$ErrorActionPreference = 'Continue'  # COLMAP logs to stderr; that is not a failure
$stats = & $colmap model_analyzer --path $best.FullName 2>&1 | ForEach-Object { "$_" } | Select-String 'Registered images|Points|Mean reprojection|Mean track' | ForEach-Object { $_.Line -replace '^.*?\] ','' }
$stats
$ErrorActionPreference = 'Stop'
$nImg = (Get-ChildItem "$images\*.jpg").Count
if (($stats -join ' ') -match 'Registered images:\s*(\d+)') {
  $reg = [int]$Matches[1]
  if ($reg -lt 0.6 * $nImg) { "WARNING: only {0:n0}% of frames registered. Recapture the weak section: slower, more overlap, fewer plain-wall views." -f (100 * $reg / $nImg) }
}

if (Test-Path $ds) { Remove-Item $ds -Recurse -Force }
Step 'undistort' { & $colmap image_undistorter --image_path $images --input_path $best.FullName --output_path $ds --output_type COLMAP | Out-Null }
$s0 = Join-Path $ds 'sparse\0'
if (-not (Test-Path $s0) -and (Test-Path "$ds\sparse\cameras.bin")) { New-Item -ItemType Directory $s0 | Out-Null; Copy-Item "$ds\sparse\*.bin" $s0 }
"dataset ready: $ds"
