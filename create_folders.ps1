# 

# Step 1: Define directories
$folders = @(
    "app\ingestion",
    "app\ingestion\loaders",
    "app\ingestion\parsers",
    "app\ingestion\preprocessors",
    "app\ingestion\chunkers",
    "app\ingestion\pipelines",
    "app\ingestion\validators",
    "app\storage",
    "app\storage\object_storage",
    "app\workers",
    "tests\unit\ingestion",
    "tests\integration\ingestion",
    "storage"
)

# Step 2: Create directories
foreach ($folder in $folders) {
    New-Item -ItemType Directory -Force -Path $folder | Out-Null
}

# Step 3: Create Python package initialization files
$pythonFolders = $folders | Where-Object {
    $_ -like "app\*"
}

foreach ($folder in $pythonFolders) {
    $initFile = Join-Path $folder "__init__.py"

    if (-not (Test-Path $initFile)) {
        New-Item -ItemType File -Path $initFile | Out-Null
    }
}

Write-Host "Project folders and Python packages created successfully!" -ForegroundColor Green