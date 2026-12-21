$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
python -m PyInstaller --noconfirm --onefile --windowed --name ftp_client --icon "$PSScriptRoot/owl_icon.ico" --distpath dist/v1.0.19 --workpath build/v1.0.19 --specpath build/v1.0.19/spec --add-data "$PSScriptRoot/owl_icon.ico;." --add-data "$PSScriptRoot/icon.ico;." --add-data "$PSScriptRoot/icon.png;." --add-data "$PSScriptRoot/ilrehberim-icon.png;." --add-data "$PSScriptRoot/ilrehberim-icon250x250.png;." "$PSScriptRoot/ftp_client.py"
if ($LASTEXITCODE) { throw "Build failed" }
Get-FileHash dist/v1.0.19/ftp_client.exe
