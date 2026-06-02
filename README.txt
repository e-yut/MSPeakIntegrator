# MS Peak Integrator v1

A Python desktop application for **targeted LC-MS peak integration** from `.mzML` files using **pyOpenMS**, with a Tkinter GUI for batch processing, editable search tables, optional peak image export, and manual retention-time refinement.

## What this tool does

`MS_Peak_Integrator_V1.py` loads LC-MS data from an `mzMLfiles/` folder, extracts ion traces defined by user-specified search windows, integrates the signal over chosen retention-time ranges, and exports the final peak areas to `results.tsv`.

The script supports:

- Batch processing of all `.mzML` files or only selected files.
- User-editable search definitions for `peak_name`, `detector`, `precursor`, `mz_start`, `mz_end`, `rt_start`, and `rt_end`.
- FT and ion-trap style MS2 handling by separating spectra into `FT` and `IT-<precursor>` groups.
- Trapezoidal peak integration using `pyopenms.PeakIntegrator`.
- Optional export of chromatogram images with highlighted RT windows and annotated apex/area values.
- A manual RT adjustment tool with interactive boundary dragging and CSV export/import.
- An m/z calculator for converting central masses and ppm tolerances into `mz_start` and `mz_end` windows.

## Main script

- `MS_Peak_Integrator_V1.py` — the main application.

## Python dependencies

Install these packages before running the script:

```bash
pip install pyopenms matplotlib pandas pillow
```

The script also uses Python standard library modules that do not need separate installation:

- `tkinter`
- `os`
- `csv`
- `threading`

## Required folders and files

The script expects a specific working-directory layout.

### Required on first run

- `MS_Peak_Integrator_V1.py`
- `mzMLfiles/` — folder containing your input `.mzML` files.

### Optional input/support files

- `default_searches.csv` — saved search table loaded automatically at startup if present.
- `rt_manual_adjustments.csv` — saved manual RT boundaries loaded automatically if present.
- `mz_calculator.csv` — optional import/export table for the m/z calculator tool.

### Automatically created output files/folders

- `results.tsv` — written after each integration run.
- `images/` — created only if **Save Images** is enabled and chromatogram JPGs are exported.

## Expected repository structure

```text
MS_Peak_Integrator/
├── MS_Peak_Integrator_V1.py
├── default_searches.csv              # optional
├── rt_manual_adjustments.csv         # optional
├── mz_calculator.csv                 # optional
├── mzMLfiles/                        # required input folder
│   ├── sample1.mzML
│   ├── sample2.mzML
│   └── ...
└── images/                           # created automatically if enabled
```

## Search table format

The main integration table uses these columns:

| Column | Meaning |
|---|---|
| `peak_name` | Name of the analyte or transition. |
| `detector` | `FT` for MS1 extraction, or another detector entry used with precursor-based MS2 grouping. |
| `precursor` | Precursor m/z used to define ion-trap/MS2 grouping; use `0` for FT entries. |
| `mz_start` | Lower bound of the extracted m/z window. |
| `mz_end` | Upper bound of the extracted m/z window. |
| `rt_start` | Integration start time in minutes. |
| `rt_end` | Integration end time in minutes. |

### Example `default_searches.csv`

```csv
peak_name,detector,precursor,mz_start,mz_end,rt_start,rt_end
Acetic_acid,FT,0,173.0,175.0,0.0,5.0
Propanoic_acid,FT,0,187.0,189.0,0.0,5.0
Butanoic_acid,FT,0,201.0,203.0,0.0,5.0
```

## How to use

### 1. Prepare the folder

Place your `.mzML` files inside the `mzMLfiles/` folder in the same directory as the script.

### 2. Launch the app

Run:

```bash
python MS_Peak_Integrator_V1.py
```

### 3. Define search regions

Use the search table in the GUI to:

- Add rows manually.
- Delete selected rows.
- Edit cells by double-clicking them.
- Save the table to `default_searches.csv`.
- Reload a previously saved table.

If `default_searches.csv` is absent, the script falls back to built-in default entries for several acids.

### 4. Choose files to process

- **Run All** processes every `.mzML` file listed from `mzMLfiles/`.
- **Run Selected** processes only the files highlighted in the listbox.

### 5. Review output

After processing, the script writes a tab-delimited results matrix to:

- `results.tsv`

Rows correspond to `peak_name` values, and columns correspond to filenames.

## Optional tools in the GUI

### Save Images

If **Save Images** is checked, the script saves integrated chromatogram images as `.jpg` files in the `images/` folder. Each image includes the chromatogram trace, shaded RT window, and apex/area annotation when available.

### Show Peak Images

This opens a viewer for previously saved JPG chromatograms, with filtering by detector suffix.

### m/z Calculator

The m/z calculator:

- Starts with a small default list of analytes and central masses.
- Converts central mass and ppm tolerance into `mz_start` and `mz_end`.
- Lets you edit entries directly in the table.
- Can insert calculator rows into the main search table as FT entries.
- Can export to `mz_calculator.csv` and import from it later.

### Manual RT Adjust

The manual RT adjustment tool:

- Displays chromatograms for selected files and target peaks.
- Lets you refine `rt_start` and `rt_end` visually.
- Supports draggable integration boundaries.
- Stores refined values in memory during the session.
- Can export all adjustments to `rt_manual_adjustments.csv`.
- Can import adjustment CSV files back into the tool.

At runtime, if a `(filename, peak_name)` pair exists in `rt_manual_adjustments.csv`, those saved RT boundaries override the default search-table RT values.

## Output files

### `results.tsv`

Main integration output. Format:

```text
peak_name	file1.mzML	file2.mzML
Acetic_acid	12345.6	11890.2
Propanoic_acid	4567.8	NA
```

### `images/`

Optional chromatogram image output, for example:

```text
images/
├── sample1.mzML_Acetic_acid_FT-173.00.jpg
├── sample1.mzML_Propanoic_acid_FT-187.00.jpg
└── ...
```

### `rt_manual_adjustments.csv`

Saved manual integration windows and view settings. Used to override default RT windows on future runs.

### `mz_calculator.csv`

Saved import/export table from the m/z calculator tool.

## Notes and assumptions

- Input data must be in valid `.mzML` format.
- The script searches for input files only inside `mzMLfiles/`.
- The GUI label says `MzML Files in 'data/' directory`, but the actual hardcoded input folder is `mzMLfiles/`.
- FT data are taken from MS1 spectra.
- MS2 data are grouped by rounded precursor m/z as `IT-<precursor>`.
- Integration uses trapezoidal area calculation through `pyopenms.PeakIntegrator`.

## Minimal setup checklist

Before first use, make sure you have:

- Python installed.
- `pyopenms`, `matplotlib`, `pandas`, and `pillow` installed.
- `MS_Peak_Integrator_V1.py` in your working directory.
- An `mzMLfiles/` folder containing at least one `.mzML` file.