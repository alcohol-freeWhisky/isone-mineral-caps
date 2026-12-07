#!/usr/bin/env python
"""Collect one summary row per case -> $ISONE_WORK/summary/case_summary.csv
(+ capacity_long.csv, minerals_long.csv). Reads only results_001 of each case."""
import glob, json, os
from multiprocessing import Pool
import pandas as pd

ROOT = os.environ['ISONE_WORK']  # work directory, see config/paths.env.example
OUT = f'{ROOT}/summary'
TECH = [('landbasedwind', 'onshore_wind_new'), ('utilitypv', 'utility_pv_new'),
        ('combined_cycle_hframe_moderate', 'ngcc_new'), ('hframe_95_ccs', 'ngcc_ccs_new'), ('naturalgas_combustion_turbine', 'ngct_new'),
        ('nuclear_nuclear__large', 'nuclear_new'), ('battery_storage_lfp', 'bess_lfp'),
        ('battery_storage_na_ion', 'bess_naion'), ('battery_storage_nmc', 'bess_nmc')]


def one(c):
    p = c.replace(ROOT + '/runs/', '').split('/')
    ssp, mem, year, case = p[0], p[1], int(p[2]), p[3]
    co2, mineral = case.split('__')
    st = json.load(open(f'{c}/run_status.json'))
    r = os.path.join(st.get('output_path', ''), 'results')
    if not os.path.exists(f'{r}/objective_value.csv'):
        r = f'{c}/results_001/results'
    row = dict(ssp=ssp, member=mem, year=year, co2=co2, mineral=mineral,
               status=st.get('termination_status'), near_optimal=os.path.exists(f'{c}/.near_optimal'),
               solve_s=st.get('elapsed_seconds'),
               objective=float(pd.read_csv(f'{r}/objective_value.csv').iloc[0, 0]))
    cap = pd.read_csv(f'{r}/capacity.csv')
    cap = cap[cap.variable == 'capacity']
    edge = cap[~cap.component_type.str.startswith('Storage')]
    stor = cap[cap.component_type.str.startswith('Storage')]
    caprows = []
    for key, name in TECH:
        e = edge[edge.resource_id.str.contains(key)].value.sum()
        row[f'{name}_MW'] = e
        if 'bess' in name:
            row[f'{name}_MWh'] = stor[stor.resource_id.str.contains(key)].value.sum()
    for _, x in edge.iterrows():
        caprows.append((ssp, mem, year, co2, mineral, x.resource_id, x.component_type, x.value))
    nsd = pd.read_csv(f'{r}/non_served_demand.csv')
    row['nsd_MWh'] = nsd['value'].sum()
    emb = pd.read_csv(f'{r}/embodied_commodities.csv').select_dtypes('number').sum()
    minrows = [(ssp, mem, year, co2, mineral, k, v) for k, v in emb.items() if v != 0]
    b = pd.read_csv(f'{r}/embodied_commodity_budgets.csv')
    if len(b):
        row['n_binding'] = int((b.usage >= 0.999 * b.limit).sum())
        row['binding'] = ';'.join(b.commodity[b.usage >= 0.999 * b.limit])
        row['max_violation_t'] = float((b.usage - b.limit).max())
    return row, caprows, minrows


def safe(c):
    try:
        return one(c)
    except Exception as e:
        return ({'case': c, 'error': repr(e)[:200]}, [], [])


if __name__ == '__main__':
    os.makedirs(OUT, exist_ok=True)
    cases = open(f'{ROOT}/tasks/tasks_all.txt').read().split()
    with Pool(16) as pool:
        res = pool.map(safe, cases, chunksize=10)
    bad = [r[0] for r in res if 'error' in r[0]]
    pd.DataFrame(bad).to_csv(f'{OUT}/errors.csv', index=False)
    print('errors', len(bad))
    res = [r for r in res if 'error' not in r[0]]
    pd.DataFrame([r[0] for r in res]).to_csv(f'{OUT}/case_summary.csv', index=False)
    pd.DataFrame([x for r in res for x in r[1]],
                 columns=['ssp', 'member', 'year', 'co2', 'mineral', 'resource_id', 'component_type', 'capacity_MW']
                 ).to_csv(f'{OUT}/capacity_long.csv', index=False)
    pd.DataFrame([x for r in res for x in r[2]],
                 columns=['ssp', 'member', 'year', 'co2', 'mineral', 'commodity', 'tonnes']
                 ).to_csv(f'{OUT}/minerals_long.csv', index=False)
    print('rows', len(res))
