# NL LV Grid Congestion — Snakemake Data Pipeline

Reproducible data pipeline compiling district-level inputs for Dutch low-voltage (LV) grid congestion modelling.

## Important Windows Setup Notes

1. **Keep this Git repository outside OneDrive** (for example `C:\Projects\V2G-NL-`).
   OneDrive sync locks `.git/`, `.venv/`, and `.snakemake/` metadata files and causes frequent errors.
2. **Keep the 6 GB ElaadNL CSV in OneDrive** (or anywhere on disk) and point `elaadnl.raw_csv` in `config/config.yaml` to it using forward slashes (`/`). Snakemake only reads it; nothing in `data/` is pushed to GitHub.

## Quick Start (Windows PowerShell)

```powershell
# 1. Clone your GitHub repository into a local folder outside OneDrive
mkdir C:\Projects -Force
cd C:\Projects
git clone https://github.com/albert99f/V2G-NL-.git
cd V2G-NL-

# 2. Unzip lv_grid_pipeline_starter_v1.zip directly into this folder
Expand-Archive -Path "$HOME\Downloads\lv_grid_pipeline_starter_v1.zip" -DestinationPath . -Force

# 3. Create and activate a virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# 4. Edit config/config.yaml and set elaadnl.raw_csv to your 6 GB CSV path

# 5. Dry-run to verify the DAG
snakemake -n

# 6. Run the pipeline (4 CPU cores)
snakemake --cores 4
```
