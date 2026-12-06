# Installs what the optional AI vocal removal needs: Python 3, PyTorch (CUDA
# build when a NVIDIA graphics card is found) and Demucs.
# Run by the Windows installer when "AI vocal removal (optional)" is ticked;
# it can also be run by hand. Everything already installed is skipped.
# Exit code 0 = ready, 1 = something failed (the game then uses its live filter).

$ErrorActionPreference = 'Stop'
$Host.UI.RawUI.WindowTitle = 'UltraStar Community Edition - AI vocal removal setup'

function Step($Text) { Write-Host ""; Write-Host "== $Text" -ForegroundColor Cyan }

# A real Python 3 (not the Microsoft Store alias, which only opens the Store)
function Find-Python {
    $py = Get-Command py.exe -ErrorAction SilentlyContinue
    if ($py) {
        $exe = & $py.Source -3 -c "import sys; print(sys.executable)" 2>$null
        if ($LASTEXITCODE -eq 0 -and $exe) { return $exe.Trim() }
    }
    foreach ($dir in Get-ChildItem "$env:LOCALAPPDATA\Programs\Python" -Directory -ErrorAction SilentlyContinue |
                    Sort-Object Name -Descending) {
        $exe = Join-Path $dir.FullName 'python.exe'
        if (Test-Path $exe) { return $exe }
    }
    $python = Get-Command python.exe -ErrorAction SilentlyContinue
    if ($python -and $python.Source -notlike '*WindowsApps*') { return $python.Source }
    return $null
}

function Test-Import($Python, $Code) {
    & $Python -c $Code 2>$null | Out-Null
    return ($LASTEXITCODE -eq 0)
}

try {
    # an active virtual environment would get the packages instead
    Remove-Item Env:VIRTUAL_ENV -ErrorAction SilentlyContinue

    Step 'Python 3'
    $python = Find-Python
    if (-not $python) {
        if (-not (Get-Command winget.exe -ErrorAction SilentlyContinue)) {
            throw 'Python is missing and winget is not available: install Python 3.12 from https://www.python.org, then run this script again.'
        }
        Write-Host 'Installing Python 3.12 (winget)...'
        & winget.exe install --exact --id Python.Python.3.12 --scope user --silent `
            --accept-package-agreements --accept-source-agreements
        $python = Find-Python
        if (-not $python) { throw 'Python could not be installed.' }
    }
    Write-Host "Using $python"

    Step 'PyTorch'
    if (Test-Import $python 'import torch') {
        Write-Host 'Already installed.'
    } else {
        $nvidia = Get-CimInstance Win32_VideoController | Where-Object { $_.Name -match 'NVIDIA' }
        if ($nvidia) {
            Write-Host "NVIDIA graphics card found ($($nvidia[0].Name)): installing the CUDA build (about 2.5 GB)..."
            & $python -m pip install --upgrade torch --index-url https://download.pytorch.org/whl/cu124
        } else {
            Write-Host 'No NVIDIA graphics card: installing the CPU build (slower, about a minute per song)...'
            & $python -m pip install --upgrade torch --index-url https://download.pytorch.org/whl/cpu
        }
        if ($LASTEXITCODE -ne 0) { throw 'PyTorch could not be installed.' }
    }

    Step 'Demucs'
    if (Test-Import $python 'import demucs.api') {
        Write-Host 'Already installed.'
    } else {
        & $python -m pip install --upgrade 'demucs>=4.1'
        if ($LASTEXITCODE -ne 0) { throw 'Demucs could not be installed.' }
    }

    Step 'Done'
    Write-Host 'AI vocal removal is ready. In the game: Options > Sound > AI vocal removal = On.' -ForegroundColor Green
    Start-Sleep -Seconds 4
    exit 0
} catch {
    Write-Host ""
    Write-Host "AI vocal removal setup failed: $($_.Exception.Message)" -ForegroundColor Red
    Write-Host 'The game is installed and works; it uses its lighter live vocal filter instead.'
    Write-Host "You can run this script again later: $PSCommandPath"
    Read-Host 'Press Enter to close'
    exit 1
}
