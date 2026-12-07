#!/usr/bin/env python
"""Collect out-of-sample results -> regret/regret_long.csv and per-cell decision metrics.
total_oos = dispatch objective (test year, plan capacity fixed) + plan Investment cost
pf        = perfect-foresight objective of the test year (original planning run)
regret    = total_oos - pf"""
import json, os, sys
import pandas as pd
ROOT = os.environ['ISONE_WORK']  # work directory, see config/paths.env.example
OUT = f'{ROOT}/regret'


def resdir(c):
    st = json.load(open(f'{c}/run_status.json'))
    r = os.path.join(st.get('output_path', ''), 'results')
    return r if os.path.exists(f'{r}/objective_value.csv') else f'{c}/results_001/results'


def one(d):
    m = json.load(open(f'{d}/regret_meta.json'))
    st = json.load(open(f'{d}/run_status.json'))
    r = resdir(d)
    obj = float(pd.read_csv(f'{r}/objective_value.csv').iloc[0, 0])
    cb = pd.read_csv(f'{r}/costs_by_type.csv'); cb = cb[cb.type == 'Total'].set_index('category').value
    pc = pd.read_csv(f'{m["plan_results"]}/costs_by_type.csv'); pc = pc[pc.type == 'Total'].set_index('category').value
    pf = float(pd.read_csv(f'{resdir(m["test_dir"])}/objective_value.csv').iloc[0, 0])
    nsd = pd.read_csv(f'{r}/non_served_demand.csv').value.sum()
    pnsd = pd.read_csv(f'{resdir(m["test_dir"])}/non_served_demand.csv').value.sum()
    try:
        cd = pd.read_csv(f'{r}/co2_cap_duals.csv')
        co2_price, co2_excess = float(cd.CO2_Shadow_Price.iloc[0]), float(pd.to_numeric(cd.CO2_Slack, errors='coerce').fillna(0).sum())
    except Exception:
        co2_price, co2_excess = float('nan'), float('nan')
    return dict(voll=m.get('voll', 10000), co2_price=co2_price, co2_excess_t=co2_excess, cell=m['cell'], co2=m.get('co2', 'hard'), plan=m['plan'] if isinstance(m['plan'], str) else '_'.join(map(str, [m['plan'][0], m['plan'][1][:2], m['plan'][2]])),
                test='_'.join(map(str, [m['test'][0], m['test'][1][:2], m['test'][2]])),
                status=st.get('termination_status'), near_optimal=os.path.exists(f'{d}/.near_optimal'), dispatch_obj=obj, dispatch_inv=cb.get('Investment', 0.0),
                plan_inv=pc['Investment'], total_oos=obj + pc['Investment'], pf=pf,
                regret=obj + pc['Investment'] - pf, nsd_MWh=nsd, pf_nsd_MWh=pnsd,
                nsd_cost=cb.get('NonServedDemand', 0.0), fuel=cb.get('Fuel', 0.0))


if __name__ == '__main__':
    lst = sys.argv[1] if len(sys.argv) > 1 else f'{ROOT}/tasks/tasks_regret.txt'
    rows, bad = [], []
    for d in open(lst).read().split():
        try:
            rows.append(one(d))
        except Exception as e:
            bad.append((d, repr(e)[:150]))
    df = pd.DataFrame(rows)
    name = os.path.basename(lst).replace('tasks_', '').replace('.txt', '')
    df.to_csv(f'{OUT}/{name}_long.csv', index=False)
    print('rows', len(df), 'missing/failed', len(bad)); [print(*b) for b in bad[:5]]
    diag = df[df.plan == df.test]
    if len(diag):
        print('diagonal check (total_oos vs pf, rel. diff):')
        print((diag.assign(rel=(diag.total_oos / diag.pf - 1))[['cell', 'plan', 'status', 'dispatch_inv', 'rel']]).to_string())
