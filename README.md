# Critical-mineral caps in New England's 2050 power grid

Code for a study of how limits on critical minerals change the least-cost 2050 grid of ISO New England (ISO-NE), planned separately for each of 260 simulated weather-years.
Authors: Daniel Xue and Ziqi Wei.

This repository holds code, model parameters and the solver log and status of every reported run (`run_logs/`). Climate data, model outputs and figures are not included.

## What the code does

1. `climate/` turns MRI-ESM2-0 CMIP6 output (13 runs of 5 SSP scenarios, 2041 to 2060) into hourly wind and solar capacity factors for the 6 ISO-NE zones. Quantile delta mapping corrects the model against WIND Toolkit and NSRDB data for 2007 to 2013. Three-hourly wind is interpolated to hourly values. Daily sunlight is given an hourly shape from similar observed days. For SSP3-7.0, whose onshore 10 m wind carries a land-use roughness artifact in MRI-ESM2-0, the 10 m wind is rescaled each year by the ratio of 10 m to 850 hPa wind speed in SSP2-4.5 run 1.
2. `model/` builds and solves MacroEnergy.jl cases. These are 2,340 single-year plans (260 weather-years, 3 CO2 limits, 3 mineral caps), 60 runs that may buy tonnes above the 10% cap, multi-year plans, and fixed-plan runs in weather-years the plans were not built for, including outage costs of $2,000 and $50,000/MWh.
3. `analysis/` collects the results, runs the statistics and draws the figures. `make_plot_data.py` writes one workbook with a row per model run.
4. `poster/` draws the poster figures and builds the 24 × 32 in poster.

## Layout

```
config/paths.env.example   paths to the data and the work directory (copy to config/paths.env)
environment/               Julia Project/Manifest (MacroEnergy pinned), Python environment, precompile job
params/
  template/                Macro inputs used by every case: assets (costs, mineral content per MW or MWh),
                           settings, nodes with the three CO2 limits, commodities, time data
  system_data.json         case definition
  mineral_caps/            caps.json (tonnes per mineral, 30% and 10% caps), caps_table.csv, ree_split.csv
climate/                   CMIP6 -> hourly capacity factors
  obs_data/                download of WIND Toolkit and NSRDB from NREL's public S3 buckets, 2 km -> 4 km WTK
model/                     case generation, Macro run driver, SLURM workers, result collection
analysis/                  statistics, figures, per-run workbook
poster/                    poster figures and pptx build
run_logs/                  Macro log and status of every reported run, index.csv
```

## Requirements

- Julia 1.12 and Gurobi 12. `environment/Project.toml` and `Manifest.toml` pin MacroEnergy to the mineral-constraint fork at commit `72110974` (https://github.com/RuaridhMacd/grid-critical-minerals-constraints, branch `mineral-constraints-v2`). That repository is private at the time of writing, so installing the environment needs read access to it.
- Python: `conda env create -f environment/environment.yml`.
- The SLURM scripts were written for the MIT ORCD cluster. Change the `module load` lines and add your partition and account.
- Poster only: Node.js with `pptxgenjs`, and LibreOffice for a PDF preview.

## Data not included

| Variable | Contents | Source |
|---|---|---|
| `ISONE_BASE_CASE` | PowerGenome case `pg_isone_6z_2050_ngcc`. `model/` reads its hourly `system/demand_1.csv` and `system/fuel_prices_1.csv`. `climate/` reads its `system/availability_1.csv`: the column layout, the hourly hydro, biomass and run-of-river profiles (copied unchanged into every weather-year), and the mean wind and PV capacity factor of each resource (used to scale each resource) | Built with PowerGenome from ReEDS demand and NREL ATB 2024 (ask the authors) |
| `ISONE_CMIP6` | MRI-ESM2-0 files in `MRI_ESN2_0_3hr/<exp>/<member>/3hr/<var>/gn/v*/` and `MRI_ESM2_0_daily/` (daily surface files; pressure levels in `plev/<exp>_<member>/`) | ESGF |
| `ISONE_CMIP6_ALT` | Second MRI-ESM2-0 location with `<exp>_<member>/surface/` and `<exp>_<member>/pressure_levels/`. The historical daily sunlight (`historical_<member>/surface/rsds`) is read from here | ESGF |
| `ISONE_WTK` | WIND Toolkit 4 km parquet files `wtk_isone4km_<year>_<u or v>_<100m or 200m>_part_*.parquet`, 2007 to 2013 | `climate/obs_data/download_wtk_isone_2km_s3.py`, then `aggregate_wtk_isone_4km.py` (NREL public S3, no key) |
| `ISONE_NSRDB` | NSRDB hourly parquet files `nsrdb_isone_<year>_part_*.parquet` with ghi, clearsky_ghi and air_temperature, 2007 to 2013 | `climate/obs_data/download_nsrdb_isone_s3.py` (NREL public S3, no key) |

Outputs go to `ISONE_CLIMATE` (capacity factors) and `ISONE_WORK` (cases, solver results, tables, figures).

## Setup

```
cp config/paths.env.example config/paths.env     # edit the paths
source config/paths.env
mkdir -p $ISONE_WORK/{logs,regret,analysis/cache,analysis/figs} && cd $ISONE_WORK
sbatch $ISONE_REPO/environment/precompile.sbatch
```

## Run order

Commands are run from `$ISONE_WORK` with `config/paths.env` sourced. `sbatch` needs your partition and time limit, for example `sbatch -p <partition> --time=12:00:00 --array=0-15 ...`. Several array tasks can share one task list.

**1. Climate**

```
python $ISONE_REPO/climate/build_obs.py                 # observed reference 2007-2013 (or climate/build_obs.sbatch)
python $ISONE_REPO/climate/build_gcm.py --list          # writes $ISONE_CLIMATE/tasks_ok.tsv
sbatch --array=0-<n-1> $ISONE_REPO/climate/build_gcm.sbatch
python $ISONE_REPO/climate/verify.py
```

The model reads the 3-hourly line, `$ISONE_CLIMATE/3hr/MRI-ESM2-0/<ssp>/<member>/<year>/availability_1.csv`.

**2. Single-year plans**

```
python $ISONE_REPO/model/make_cases.py                  # 2,340 cases, tasks/tasks_all.txt
sbatch --array=0-<k> $ISONE_REPO/model/worker.sbatch $ISONE_WORK/tasks/tasks_all.txt
bash $ISONE_REPO/model/status.sh                        # progress
python $ISONE_REPO/model/aggregate.py
python $ISONE_REPO/model/aggregate_extra.py
```

**3. Multi-year plans and runs in other weather-years**

```
python $ISONE_REPO/model/make_regret.py                 # picks the 10 test years (regret/years.json)
python $ISONE_REPO/model/make_saa.py 5                  # one plan over 5 cost-stratum weather-years per cell
python $ISONE_REPO/model/make_saa.py 5 --tail           # 4 cost-stratum years plus the costliest year
sbatch -c 32 --mem=180G --export=ALL,MACRO_PER_YEAR_CO2=1,MACRO_FALLBACK=robust --array=0-<k> $ISONE_REPO/model/worker.sbatch $ISONE_WORK/tasks/tasks_saa_K5.txt
sbatch -c 32 --mem=180G --export=ALL,MACRO_PER_YEAR_CO2=1,MACRO_FALLBACK=robust --array=0-<k> $ISONE_REPO/model/worker.sbatch $ISONE_WORK/tasks/tasks_saa_K5tail.txt
python $ISONE_REPO/model/make_regret.py --saa           # strict CO2 limit
python $ISONE_REPO/model/make_regret.py --saa --soft    # CO2 above the limit charged $2,500/t
sbatch --export=ALL,MACRO_FALLBACK=robust --array=0-<k> $ISONE_REPO/model/worker.sbatch $ISONE_WORK/tasks/tasks_regret_saa.txt
sbatch --export=ALL,MACRO_FALLBACK=robust --array=0-<k> $ISONE_REPO/model/worker.sbatch $ISONE_WORK/tasks/tasks_regret_soft_saa.txt
python $ISONE_REPO/model/aggregate_regret.py $ISONE_WORK/tasks/tasks_regret_saa.txt
python $ISONE_REPO/model/aggregate_regret.py $ISONE_WORK/tasks/tasks_regret_soft_saa.txt
```

Training years for both multi-year plans are drawn from the 250 weather-years outside the 10 test years and share no year. `make_regret.py --saa` uses every multi-year plan in `saa/` (K5 and K5tail). `MACRO_PER_YEAR_CO2=1` makes the CO2 limit hold in every year of a multi-year plan (`model/saa_fix_budget.jl`). `MACRO_FALLBACK=robust` switches the solver fallback to a barrier method without crossover. A run solved this way is accepted as near-optimal and marked with a `.near_optimal` file.

**4. Buying tonnes above the cap, and outage cost**

```
python $ISONE_REPO/model/make_minsoft.py                # 60 runs at 1, 10 and 100 times market price
sbatch --array=0-<k> $ISONE_REPO/model/worker.sbatch $ISONE_WORK/tasks/tasks_minsoft_v2.txt
python $ISONE_REPO/model/aggregate_minsoft.py
python $ISONE_REPO/model/make_voll.py plan              # plans at outage cost $2,000 and $50,000/MWh
sbatch --export=ALL,MACRO_FALLBACK=robust --array=0-<k> $ISONE_REPO/model/worker.sbatch $ISONE_WORK/tasks/tasks_voll_plan.txt
python $ISONE_REPO/model/make_voll.py oos
sbatch --export=ALL,MACRO_FALLBACK=robust --array=0-<k> $ISONE_REPO/model/worker.sbatch $ISONE_WORK/tasks/tasks_voll_oos.txt
python $ISONE_REPO/model/aggregate_regret.py $ISONE_WORK/tasks/tasks_voll_oos.txt
```

**5. Analysis, workbook and poster**

```
python $ISONE_REPO/analysis/analyze_climate_split.py    # scenario vs run vs year
python $ISONE_REPO/analysis/plot_analysis.py            # capacity, cost, binding minerals
python $ISONE_REPO/analysis/plot_mineral_weather.py
python $ISONE_REPO/analysis/analyze_regret.py           # expected and worst-year cost in other years
python $ISONE_REPO/analysis/analyze_mineral_oos.py
python $ISONE_REPO/analysis/analyze_minsoft.py
python $ISONE_REPO/analysis/analyze_voll.py
python $ISONE_REPO/analysis/analyze_extras.py           # detectable effect size, battery tie
python $ISONE_REPO/analysis/make_plot_data.py           # analysis/isone_plot_data.xlsx
bash $ISONE_REPO/poster/render.sh
```

Most figure scripts also write the numbers they plot to `analysis/cache/*_data.csv`. The poster figures and their numbers go to `poster/img/`.

## Runs accepted by hand

A few cases did not reach an optimal status with the default settings and were accepted as near-optimal. With the commands above the same cases may solve along a slightly different path. Results agree within the solver tolerance, but the split between the three equal-cost batteries can differ.

- `runs/ssp370/r5i1p1f1/2052/CO2cap50__nocap` and `CO2cap50__cap30` were re-solved with `model/run_one_robust.jl` (barrier without crossover) and accepted.
- The K5 multi-year plan of `CO2cap05__nocap` was accepted from its barrier solution after the crossover retry was stopped.
- Several plans at outage costs of $2,000 and $50,000/MWh were solved with `MACRO_FALLBACK=robust`. Two of the $2,000 plans were later re-solved with crossover, and their 20 fixed-plan runs were repeated.
- The multi-year plans ran with 16 solver threads on 32 cores.

## Notes

- The mineral cap for each mineral is US supply (2020 to 2024 mean, held flat) × New England share 3.95% × 30% or 10% for energy use × 25 years, simplified from Yao et al. See `params/mineral_caps/README.md`.
- The three battery chemistries (LFP, sodium-ion, NMC) have identical costs, so without a mineral cap the split between them is arbitrary.
- Costs are 25-year discounted totals, as reported by Macro.

## Run logs

`run_logs/` holds, for every reported run, the Macro log (`run.log`) and status (`run_status.json`), and a note (`near_optimal.txt`) where a run was accepted as near-optimal. Cluster paths are replaced by `$ISONE_WORK`. The folders mirror the work directory:

| Folder | Runs | Contents |
|---|---|---|
| `runs/` | 2,340 | single-year plans, `<ssp>/<member>/<year>/<co2>__<mineral cap>` |
| `saa/` | 6 | multi-year plans, `<cell>/K5` and `<cell>/K5tail` |
| `regret/` | 360 | fixed plans in other test years, strict CO2 limit, `<cell>/P_<plan>/T_<test year>` |
| `regret_soft/` | 360 | the same with a CO2 fee |
| `minsoft_v2/` | 60 | buying tonnes above the 10% cap at 1, 10 and 100 times market price |
| `voll/` | 662 | plans and fixed-plan runs at outage costs of $2,000 and $50,000/MWh |

`index.csv` has one row per run with its termination status, solve time and whether it was accepted as near-optimal. Rows with `attempt` other than `final` are earlier solves (`nonoptimal_results_NNN`) that ended LOCALLY_SOLVED and were then solved again. Every final run is OPTIMAL or accepted as near-optimal, and none failed. The SLURM worker logs are not included.
