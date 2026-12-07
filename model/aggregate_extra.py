#!/usr/bin/env python
"""Extra per-case tables for analysis figures: cost by category, mineral budget duals,
CO2 shadow price, curtailment; plus annual mean CF per climate year."""
import json, os
from multiprocessing import Pool
import pandas as pd
ROOT = os.environ['ISONE_WORK']  # work directory, see config/paths.env.example
CLIM = os.path.join(os.environ['ISONE_CLIMATE'], '3hr', 'MRI-ESM2-0')
OUT = f'{ROOT}/analysis/cache'

def resdir(c):
    st = json.load(open(f'{c}/run_status.json'))
    r = os.path.join(st.get('output_path', ''), 'results')
    return r if os.path.exists(f'{r}/objective_value.csv') else f'{c}/results_001/results'

def one(c):
    p = c.replace(ROOT + '/runs/', '').split('/')
    key = dict(ssp=p[0], member=p[1], year=int(p[2]), co2=p[3].split('__')[0], mineral=p[3].split('__')[1])
    r = resdir(c)
    ct = pd.read_csv(f'{r}/costs_by_type.csv')
    cost = [dict(key, type=t, category=g, value=v) for t, g, v in ct.itertuples(index=False)]
    b = pd.read_csv(f'{r}/embodied_commodity_budgets.csv')
    duals = [dict(key, commodity=x.commodity, usage=x.usage, limit=x.limit, shadow_price=x.shadow_price)
             for x in b.itertuples()]
    row = dict(key)
    try:
        d = pd.read_csv(f'{r}/co2_cap_duals.csv'); row['co2_price'] = float(d.CO2_Shadow_Price.iloc[0])
    except Exception:
        row['co2_price'] = float('nan')
    cu = pd.read_csv(f'{r}/curtailment.csv', usecols=['value']); row['curtail_MWh'] = cu.value.sum()
    return cost, duals, row

def cf(a):
    ssp, mem, y = a
    d = pd.read_csv(f'{CLIM}/{ssp}/{mem}/{y}/wind_solar_cf.csv')
    m = d.groupby(['zone', 'technology']).capacity_factor.mean().reset_index()
    m['ssp'], m['member'], m['year'] = ssp, mem, y
    return m

if __name__ == '__main__':
    cases = open(f'{ROOT}/tasks/tasks_all.txt').read().split()
    with Pool(16) as pool:
        res = pool.map(one, cases, chunksize=10)
        combos = sorted({tuple(c.replace(ROOT + '/runs/', '').split('/')[:3]) for c in cases})
        cfs = pool.map(cf, combos)
    pd.DataFrame([x for r in res for x in r[0]]).to_csv(f'{OUT}/costs_by_type_long.csv', index=False)
    pd.DataFrame([x for r in res for x in r[1]]).to_csv(f'{OUT}/mineral_duals_long.csv', index=False)
    pd.DataFrame([r[2] for r in res]).to_csv(f'{OUT}/case_extra.csv', index=False)
    pd.concat(cfs).to_csv(f'{OUT}/annual_cf.csv', index=False)
    print('done', len(res), len(cfs))
