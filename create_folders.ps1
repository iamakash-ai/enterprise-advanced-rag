$folders = @(
    "app",
    "app/api",
    "app/api/routes",
    "app/core",
    "app/schemas",
    "app/storage",
    "tests",
    "tests/unit",
    "tests/integration",
    "infrastructure",
    "docs/architecture",
    "docs/decisions",
    "scripts"
)

foreach ($folder in $folders) {
    New-Item -ItemType Directory -Force -Path $folder
}

$packages = @(
    "app/__init__.py",
    "app/api/__init__.py",
    "app/api/routes/__init__.py",
    "app/core/__init__.py",
    "app/schemas/__init__.py",
    "app/storage/__init__.py"
)

foreach ($file in $packages) {
    New-Item -ItemType File -Force -Path $file
}