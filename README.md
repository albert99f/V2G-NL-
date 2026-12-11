# NL LV Grid Congestion — Snakemake Data Pipeline

Reproducible data pipeline compiling district-level inputs for Dutch low-voltage (LV) grid congestion modelling.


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
