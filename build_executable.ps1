Set-Location -LiteralPath $PSScriptRoot -ErrorAction Stop
$envFile = Join-Path $PSScriptRoot ".env"
if (-not (Test-Path -LiteralPath $envFile -PathType Leaf)) {
    throw "The project .env file is required to build the executable."
}
python -m PyInstaller --noconfirm --distpath output MPMDesktop.spec
if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
}
Copy-Item -LiteralPath $envFile -Destination (Join-Path $PSScriptRoot "output\.env") -Force -ErrorAction Stop
