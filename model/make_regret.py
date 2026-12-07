#!/usr/bin/env python
"""Out-of-sample (fixed-capacity) experiment: plan built under climate-year P, operated under test year T.

For each policy cell and each (plan P, test T) pair, build
  regret/<cell>/P_<ssp>_<mem>_<yr>/T_<ssp>_<mem>_<yr>/
as a copy of the TEST case inputs (test-year availability, same CO2 node file), with every asset's
existing capacity set to the PLAN's optimal final capacity and all can_expand/can_retire = false.
Mineral budgets are dropped (no new capacity -> they cannot bind).
Total out-of-sample cost = dispatch objective + plan's Investment cost (costs_by_type Total/Investment).
The P == T diagonal must reproduce the original planning objective (validation).

Two evaluation variants of the CO2 cap in the test year:
  hard (regret/):      annual cap enforced exactly -> shortfalls show up as load shedding at VOLL
  soft (regret_soft/): excess emissions allowed at a backstop price CO2_BACKSTOP $/t, set above all planning shadow prices so that it only binds in stress years (Macro
                       price_unmet_policy); load shedding then reflects capacity adequacy only
Plans: the 10 deterministic plans, plus SAA plans from saa/<cell>/K*/ when present (--saa).

Usage: make_regret.py [--pilot] [--soft] [--saa]
"""
import json, os, shutil, sys
import numpy as np, pandas as pd
ROOT = os.environ['ISONE_WORK']  # work directory, see config/paths.env.example
OUT = f'{ROOT}/regret'
CELLS = ['CO2cap05__nocap', 'CO2cap05__cap10', 'CO2cap50__cap10']
N = 10
CO2_BACKSTOP = 2500.0  # $/t (annual); above every planning CO2 shadow price (max 2170) -> soft diagonal == PF


def resdir(c):
    st = json.load(open(f'{c}/run_status.json'))
    r = os.path.join(st.get('output_path', ''), 'results')
    return r if os.path.exists(f'{r}/objective_value.csv') else f'{c}/results_001/results'


def pick_years():
    """10 climate-years spanning the cost distribution of CO2cap05__nocap: evenly spaced ranks incl. min & max."""
    s = pd.read_csv(f'{ROOT}/summary/case_summary.csv')
    d = s[(s.co2 == 'CO2cap05') & (s.mineral == 'nocap')].sort_values('objective').reset_index(drop=True)
    idx = np.round(np.linspace(0, len(d) - 1, N)).astype(int)
    return [(r.ssp, r.member, int(r.year)) for r in d.iloc[idx].itertuples()]


def case_dir(cell, ssp, mem, yr):
    return f'{ROOT}/runs/{ssp}/{mem}/{yr}/{cell}'


def fix_assets(asset_dir, plan_res):
    cap = pd.read_csv(f'{plan_res}/capacity.csv')
    cap = cap[cap.variable == 'capacity']
    used = set()
    for f in sorted(os.listdir(asset_dir)):
        if not f.endswith('.csv'):
            continue
        p = f'{asset_dir}/{f}'
        a = pd.read_csv(p)
        for col in a.columns:
            if col.endswith('can_expand') or col.endswith('can_retire'):
                a[col] = False
        if f == 'powerlines.csv':
            a['can_expand'] = False
            a['can_retire'] = False
        for i, rid in enumerate(a['id']):
            rows = cap[cap.resource_id == rid]
            assert len(rows), f'{f}:{rid} not in plan capacity.csv'
            for r in rows.itertuples():
                v = max(float(r.value), 0.0)
                v = 0.0 if v < 1e-6 else v
                cid = r.component_id
                if r.component_type.startswith('Storage'):
                    col = 'storage_existing_capacity'
                elif cid.endswith('_inflow_edge'):
                    continue                      # HydroRes inflow edge copies the discharge edge
                elif cid.endswith('_discharge_edge'):
                    col = 'discharge_existing_capacity'
                else:
                    col = 'existing_capacity'
                assert col in a.columns, f'{f}:{rid}:{cid} -> {col} missing'
                a.loc[i, col] = v
                used.add(cid)
        a.to_csv(p, index=False)
    missing = set(cap.component_id) - used - {c for c in cap.component_id if c.endswith('_inflow_edge')}
    assert not missing, f'plan components not mapped: {sorted(missing)[:5]}'


def build(cell, plan_label, plan_res, test, soft):
    T = case_dir(cell, *test)
    out = OUT + ('_soft' if soft else '')
    d = f'{out}/{cell}/P_{plan_label}/T_{test[0]}_{test[1][:2]}_{test[2]}'
    if os.path.exists(f'{d}/system_data.json'):
        return d
    os.makedirs(d, exist_ok=True)
    for sub in ('system', 'assets', 'settings', 'user_additions'):
        if os.path.exists(f'{d}/{sub}'):
            shutil.rmtree(f'{d}/{sub}')
        shutil.copytree(f'{T}/{sub}', f'{d}/{sub}', symlinks=True)   # availability/demand/fuel stay links to data
    fix_assets(f'{d}/assets', plan_res)
    sd = json.load(open(f'{T}/system_data.json'))
    sd['case'][0].pop('constraints', None)
    if soft:
        nf = f"{d}/{sd['case'][0]['nodes']['path']}"
        nd = json.load(open(nf))
        for n in nd['nodes']:
            if n['type'] == 'CO2':
                for inst in n['instance_data']:
                    if inst.get('constraints', {}).get('CO2CapConstraint'):
                        inst['price_unmet_policy'] = {'CO2CapConstraint': CO2_BACKSTOP}
        json.dump(nd, open(nf, 'w'), indent=1)
    json.dump(sd, open(f'{d}/system_data.json', 'w'), indent=4)
    json.dump({'cell': cell, 'plan': plan_label, 'test': test, 'test_dir': T, 'plan_results': plan_res,
               'co2': 'soft' if soft else 'hard', 'co2_backstop': CO2_BACKSTOP if soft else None},
              open(f'{d}/regret_meta.json', 'w'), indent=2)
    return d


def robust_plans(cell):
    import glob
    out = []
    for k in sorted(glob.glob(f'{ROOT}/robust/{cell}/K*')):
        if os.path.exists(f'{k}/.near_optimal') or (os.path.exists(f'{k}/run_status.json') and '"OPTIMAL"' in open(f'{k}/run_status.json').read()):
            out.append((f'ROB_{os.path.basename(k)}', resdir(k)))
    return out


def plans(cell, yrs, saa):
    ps = [(f'{s}_{m[:2]}_{y}', resdir(case_dir(cell, s, m, y))) for s, m, y in yrs]
    if saa:
        import glob
        for k in sorted(glob.glob(f'{ROOT}/saa/{cell}/K*')):
            if os.path.exists(f'{k}/.near_optimal') or (os.path.exists(f'{k}/run_status.json') and '"OPTIMAL"' in open(f'{k}/run_status.json').read()):
                ps.append((f'SAA_{os.path.basename(k)}', resdir(k)))
    return ps


if __name__ == '__main__':
    yrs = [tuple(x) for x in json.load(open(f'{OUT}/years.json'))] if os.path.exists(f'{OUT}/years.json') else pick_years()
    json.dump(yrs, open(f'{OUT}/years.json', 'w'), indent=1)
    pilot, soft, saa = '--pilot' in sys.argv, '--soft' in sys.argv, '--saa' in sys.argv
    cells = CELLS[:1] if pilot else CELLS
    ys = yrs[:1] + yrs[-1:] if pilot else yrs
    if '--robust' in sys.argv:          # only the min-max plans (robust/<cell>/K*)
        tasks = [build(c, lab, res, t, soft) for c in cells for lab, res in robust_plans(c) for t in ys]
        name = 'tasks_regret' + ('_soft' if soft else '') + '_robust.txt'
    else:
        tasks = [build(c, lab, res, t, soft) for c in cells for lab, res in plans(c, ys, saa) for t in ys]
        name = 'tasks_regret' + ('_soft' if soft else '') + ('_pilot' if pilot else '') + ('_saa' if saa else '') + '.txt'
    os.makedirs(f'{ROOT}/tasks', exist_ok=True)
    open(f'{ROOT}/tasks/{name}', 'w').write('\n'.join(tasks) + '\n')
    print(len(tasks), 'cases ->', name)
