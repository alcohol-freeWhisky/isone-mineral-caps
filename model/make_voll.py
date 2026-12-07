#!/usr/bin/env python
"""VOLL sensitivity of the hard-CO2-cap out-of-sample experiment.

For V in VOLLS ($/MWh; baseline is 10000):
  stage plan: voll/v<V>/plan/<cell>/<ssp>_<mem>_<yr>/   = runs/ case with price_nsd = V   (30 per V)
  stage oos : voll/v<V>/oos/<cell>/P_<plan>/T_<test>/    = fixed plan capacity, test year, price_nsd = V,
              hard annual CO2 cap, mineral budgets dropped (same as regret/)            (300 per V)
Usage: make_voll.py plan | oos      -> tasks/tasks_voll_plan.txt | tasks_voll_oos.txt
"""
import json, os, shutil, sys
sys.path.insert(0, os.path.dirname(__file__))
from make_regret import fix_assets, resdir, CELLS
ROOT = os.environ['ISONE_WORK']  # work directory, see config/paths.env.example
VOLLS = [2000, 50000]


def set_voll(d, V):
    sd = json.load(open(f'{d}/system_data.json'))
    nf = f"{d}/{sd['case'][0]['nodes']['path']}"
    nd = json.load(open(nf))
    k = 0
    for n in nd['nodes']:
        if n['type'] == 'Electricity' and 'price_nsd' in n.get('global_data', {}):
            n['global_data']['price_nsd'] = [float(V)]
            k += 1

    assert k == 1
    for n in nd['nodes']:
        for inst in n.get('instance_data', []):
            assert 'price_nsd' not in inst
    json.dump(nd, open(nf, 'w'), indent=1)


def copy_case(src, d):
    os.makedirs(d, exist_ok=True)
    for sub in ('system', 'assets', 'settings', 'user_additions'):
        if os.path.exists(f'{d}/{sub}'):
            shutil.rmtree(f'{d}/{sub}')
        shutil.copytree(f'{src}/{sub}', f'{d}/{sub}', symlinks=True)
    shutil.copy2(f'{src}/system_data.json', f'{d}/system_data.json')


def lab(y):
    return f'{y[0]}_{y[1][:2]}_{y[2]}'


if __name__ == '__main__':
    stage = sys.argv[1]
    yrs = json.load(open(f'{ROOT}/regret/years.json'))
    tasks = []
    for V in VOLLS:
        for cell in CELLS:
            for p in yrs:
                pd_ = f'{ROOT}/voll/v{V}/plan/{cell}/{lab(p)}'
                if stage == 'plan':
                    tasks.append(pd_)
                    if not os.path.exists(f'{pd_}/system_data.json'):
                        copy_case(f'{ROOT}/runs/{p[0]}/{p[1]}/{p[2]}/{cell}', pd_)
                        set_voll(pd_, V)
                    continue
                pres = resdir(pd_)
                for t in yrs:
                    d = f'{ROOT}/voll/v{V}/oos/{cell}/P_{lab(p)}/T_{lab(t)}'
                    tasks.append(d)
                    if os.path.exists(f'{d}/system_data.json'):
                        continue
                    copy_case(f'{ROOT}/runs/{t[0]}/{t[1]}/{t[2]}/{cell}', d)
                    fix_assets(f'{d}/assets', pres)
                    sd = json.load(open(f'{d}/system_data.json'))
                    sd['case'][0].pop('constraints', None)
                    json.dump(sd, open(f'{d}/system_data.json', 'w'), indent=4)
                    set_voll(d, V)
                    json.dump({'voll': V, 'cell': cell, 'plan': lab(p), 'test': t, 'plan_results': pres,
                               'test_dir': f'{ROOT}/voll/v{V}/plan/{cell}/{lab(t)}', 'co2': 'hard'},
                              open(f'{d}/regret_meta.json', 'w'), indent=2)
    os.makedirs(f'{ROOT}/tasks', exist_ok=True)
    out = f'{ROOT}/tasks/tasks_voll_{stage}.txt'
    open(out, 'w').write('\n'.join(tasks) + '\n')
    print(len(tasks), 'cases ->', out)
