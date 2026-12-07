#!/usr/bin/env python
"""Collect the soft-mineral (procurement penalty) runs -> analysis/cache/minsoft_long.csv
One row per (co2, mult, climate-year), with the hard-cap (cap10) and no-cap objectives of the same year."""
import glob, json, os, sys
import pandas as pd
ROOT = os.environ['ISONE_WORK']  # work directory, see config/paths.env.example


def resdir(c):
    st = json.load(open(f'{c}/run_status.json'))
    r = os.path.join(st.get('output_path', ''), 'results')
    return r if os.path.exists(f'{r}/objective_value.csv') else f'{c}/results_001/results'


def summ(r):
    cap = pd.read_csv(f'{r}/capacity.csv'); cap = cap[cap.variable == 'capacity']
    edge = cap[~cap.component_type.str.startswith('Storage')]; stor = cap[cap.component_type.str.startswith('Storage')]
    g = lambda k: edge[edge.resource_id.str.contains(k)].value.sum() / 1e3
    out = dict(obj_B=float(pd.read_csv(f'{r}/objective_value.csv').iloc[0, 0]) / 1e9,
               wind_GW=g('landbasedwind'), pv_GW=g('utilitypv'), ccs_GW=g('hframe_95_ccs'),
               ngcc_GW=g('combined_cycle_hframe_moderate'), nuc_GW=g('nuclear_nuclear__large'),
               lfp_GWh=stor[stor.resource_id.str.contains('lfp')].value.sum() / 1e3,
               naion_GWh=stor[stor.resource_id.str.contains('na_ion')].value.sum() / 1e3,
               nmc_GWh=stor[stor.resource_id.str.contains('nmc')].value.sum() / 1e3,
               nsd_GWh=pd.read_csv(f'{r}/non_served_demand.csv').value.sum() / 1e3)
    cb = pd.read_csv(f'{r}/costs_by_type.csv'); cb = cb[cb.type == 'Total'].set_index('category').value
    out['inv_B'] = cb.get('Investment', 0) / 1e9
    return out


rows = []
TREE = sys.argv[1] if len(sys.argv) > 1 else 'minsoft_v2'
for d in sorted(glob.glob(f'{ROOT}/{TREE}/*/*')):
    m = json.load(open(f'{d}/minsoft_meta.json'))
    row = dict(co2=m['co2'], mult=m['mult'], year='_'.join([m['year'][0], m['year'][1][:2], str(m['year'][2])]))
    if not os.path.exists(f'{d}/run_status.json'):
        row['status'] = 'pending'; rows.append(row); continue
    st = json.load(open(f'{d}/run_status.json'))
    row['status'] = st.get('termination_status'); row['near_optimal'] = os.path.exists(f'{d}/.near_optimal')
    try:
        r = resdir(d)
        row.update(summ(r))
        b = pd.read_csv(f'{r}/embodied_commodity_budgets.csv')
        row['penalty_B'] = b.penalty_cost.fillna(0).sum() / 1e9
        for x in b.itertuples():
            row[f'{x.commodity}_use_t'] = x.usage
            row[f'{x.commodity}_excess_t'] = max(x.usage - x.limit, 0.0)
        ss, mm, yy = m['year']
        for lab, cell in (('hard', 'cap10'), ('nocap', 'nocap')):
            h = f'{ROOT}/runs/{ss}/{mm}/{yy}/{m["co2"]}__{cell}'
            row[f'{lab}_obj_B'] = float(pd.read_csv(f'{resdir(h)}/objective_value.csv').iloc[0, 0]) / 1e9
    except Exception as e:
        row['error'] = repr(e)[:150]
    rows.append(row)
df = pd.DataFrame(rows)
df.to_csv(f'{ROOT}/analysis/cache/{TREE}_long.csv', index=False)
print(df.status.value_counts().to_string())
ok = df[df.status.isin(['OPTIMAL', 'LOCALLY_SOLVED'])]
if len(ok):
    ok = ok.assign(prem_vs_nocap_pct=100 * (ok.obj_B / ok.nocap_obj_B - 1), hard_prem_pct=100 * (ok.hard_obj_B / ok.nocap_obj_B - 1),
                   gap_to_hard_pct=100 * (ok.obj_B / ok.hard_obj_B - 1))
    cols = ['prem_vs_nocap_pct', 'hard_prem_pct', 'gap_to_hard_pct', 'penalty_B', 'Lithium_excess_t', 'Nickel_excess_t',
            'Dysprosium_excess_t', 'wind_GW', 'pv_GW', 'nuc_GW', 'ccs_GW', 'lfp_GWh', 'naion_GWh', 'nmc_GWh', 'nsd_GWh']
    print(ok.groupby(['co2', 'mult'])[cols].mean().round(2).T.to_string())
