#!/usr/bin/env python
"""Stochastic (sample-average) planning prototype: ONE capacity plan, operations in K climate-years.
Macro time data: NumberOfSubperiods=K, HoursPerSubperiod=8760, TotalHoursModeled=8760, identity map
-> each year's operating cost (and CO2) weighted 1/K: objective = investment + FOM + mean annual ops.
Training years: K climate-years stratified over the CO2cap05__nocap cost ranking, DISJOINT from the
10 test years in regret/years.json. Each year stays cyclic (hydro is not long-duration).
Run with MACRO_PER_YEAR_CO2=1 so the CO2 cap holds in every year (saa_fix_budget.jl); without it the cap
applies to the K-year mean emissions. Mineral budgets of the cell are kept.
Output: saa/<cell>/K<K>/ ; the plan is then evaluated out-of-sample via make_regret.py --saa.
Usage: make_saa.py K [--tail | --plustail]
  --tail    : K-1 stratum mid-points + the costliest training year            -> saa/<cell>/K<K>tail
  --plustail: the K stratum mid-points of plain K<K> + the costliest year (K+1 years) -> saa/<cell>/K<K>plustail
              (added 2026-12-03: isolates the effect of adding the extreme year, since K<K> and K<K>tail share no years)"""
import json, os, shutil, sys
import numpy as np, pandas as pd
ROOT = os.environ['ISONE_WORK']  # work directory, see config/paths.env.example
CLIM = os.path.join(os.environ['ISONE_CLIMATE'], '3hr', 'MRI-ESM2-0')
CELLS = ['CO2cap05__nocap', 'CO2cap05__cap10', 'CO2cap50__cap10']


def train_years(K, tail=False, plustail=False):
    s = pd.read_csv(f'{ROOT}/summary/case_summary.csv')
    d = s[(s.co2 == 'CO2cap05') & (s.mineral == 'nocap')].sort_values('objective').reset_index(drop=True)
    test = {tuple(x) for x in json.load(open(f'{ROOT}/regret/years.json'))}
    d = d[[(r.ssp, r.member, int(r.year)) not in test for r in d.itertuples()]].reset_index(drop=True)
    if plustail:
        idx = np.round((np.arange(K) + 0.5) / K * len(d) - 0.5).astype(int)
        assert idx[-1] < len(d) - 1
        idx = np.append(idx, len(d) - 1)
    elif tail:   # K-1 stratum mid-points + the costliest training year (tail scenario)
        idx = np.round((np.arange(K - 1) + 0.5) / (K - 1) * len(d) - 0.5).astype(int)
        idx = np.append(idx, len(d) - 1)
    else:
        idx = np.round((np.arange(K) + 0.5) / K * len(d) - 0.5).astype(int)     # stratum mid-points
    return [(r.ssp, r.member, int(r.year)) for r in d.iloc[idx].itertuples()]


def build(cell, K, tail=False, plustail=False):
    yrs = train_years(K, tail, plustail)
    d = f'{ROOT}/saa/{cell}/K{K}' + ('plustail' if plustail else ('tail' if tail else ''))
    os.makedirs(d, exist_ok=True)
    src = f'{ROOT}/runs/{yrs[0][0]}/{yrs[0][1]}/{yrs[0][2]}/{cell}'
    for sub in ('assets', 'settings', 'user_additions', 'system'):
        if os.path.exists(f'{d}/{sub}'):
            shutil.rmtree(f'{d}/{sub}')
        shutil.copytree(f'{src}/{sub}', f'{d}/{sub}', symlinks=True)
    for f in ('availability_1.csv', 'demand_1.csv', 'fuel_prices_1.csv'):
        os.remove(f'{d}/system/{f}')
    av = [pd.read_csv(f'{CLIM}/{s}/{m}/{y}/availability_1.csv') for s, m, y in yrs]
    assert all(list(a.columns) == list(av[0].columns) and len(a) == 8760 for a in av)
    av = pd.concat(av, ignore_index=True); av['Time_Index'] = np.arange(1, len(av) + 1)
    av.to_csv(f'{d}/system/availability_1.csv', index=False, float_format='%.6f')
    for f in ('demand_1.csv', 'fuel_prices_1.csv'):
        x = pd.read_csv(f'{ROOT}/template/system/{f}'); assert len(x) == 8760
        x = pd.concat([x] * len(yrs), ignore_index=True); x['Time_Index'] = np.arange(1, len(x) + 1)
        x.to_csv(f'{d}/system/{f}', index=False)
    td = json.load(open(f'{ROOT}/template/system/time_data_1.json'))
    td['NumberOfSubperiods'] = len(yrs)
    td['TotalHoursModeled'] = 8760
    json.dump(td, open(f'{d}/system/time_data_1.json', 'w'), indent=4)
    shutil.copy2(f'{src}/system_data.json', f'{d}/system_data.json')
    json.dump({'cell': cell, 'K': len(yrs), 'tail': tail, 'plustail': plustail, 'train_years': yrs}, open(f'{d}/saa_meta.json', 'w'), indent=2)
    return d


if __name__ == '__main__':
    K = int(sys.argv[1]); tail = '--tail' in sys.argv; plustail = '--plustail' in sys.argv
    tasks = [build(c, K, tail, plustail) for c in CELLS]
    sfx = 'plustail' if plustail else ('tail' if tail else '')
    os.makedirs(f'{ROOT}/tasks', exist_ok=True)
    open(f'{ROOT}/tasks/tasks_saa_K{K}{sfx}.txt', 'w').write('\n'.join(tasks) + '\n')
    print(tasks, train_years(K, tail, plustail))
