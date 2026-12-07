#!/usr/bin/env python
"""Build MacroEnergy case directories for the ISO-NE climate x CO2 x mineral-cap matrix.

Layout: $ISONE_WORK/runs/<ssp>/<member>/<year>/<co2>__<mineral>/
  system_data.json   (nodes file per CO2 case; mineral budgets inline as system constraints)
  system/            small files copied from the template; availability_1.csv, demand_1.csv,
                     fuel_prices_1.csv symlinked (read-only data)
  assets/ settings/ user_additions/  copied from the template (small)

Template = params/template: the parameter files of the PowerGenome case pg_isone_6z_2050_ngcc
(assets_1_cms_bess with LFP / Na-ion / NMC batteries, three CO2 node files, five extra declared
commodities) plus its hourly demand_1.csv and fuel_prices_1.csv, copied from $ISONE_BASE_CASE/system.

Usage: make_cases.py [--test]   (--test builds only ssp245 r1 2050)
"""
import json, os, shutil, sys

ROOT = os.environ['ISONE_WORK']  # work directory, see config/paths.env.example
PARAMS = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'params')
BASE = os.environ['ISONE_BASE_CASE']  # PowerGenome case; only its hourly demand and fuel prices are read
CLIM = os.path.join(os.environ['ISONE_CLIMATE'], '3hr', 'MRI-ESM2-0')
COMBOS = [('ssp119', 'r1i1p1f1'), ('ssp126', 'r1i1p1f1'), ('ssp585', 'r1i1p1f1')] + \
         [('ssp245', f'r{k}i1p1f1') for k in range(1, 6)] + [('ssp370', f'r{k}i1p1f1') for k in range(1, 6)]
YEARS = list(range(2041, 2061))
CO2 = {'noCO2cap': 'nodes_no_co2_cap.json', 'CO2cap50': 'nodes_0.50_co2_cap.json',
       'CO2cap05': 'nodes_0.05_co2_cap.json'}
MINERAL = ['nocap', 'cap30', 'cap10']
LINKED = {'availability_1.csv', 'demand_1.csv', 'fuel_prices_1.csv'}

caps = json.load(open(f'{PARAMS}/mineral_caps/caps.json'))


def build_template():
    t = f'{ROOT}/template'
    if os.path.isdir(t):
        return t
    shutil.copytree(f'{PARAMS}/template', t)
    for f in ('demand_1.csv', 'fuel_prices_1.csv'):      # hourly inputs, not in the repository
        shutil.copy2(f'{BASE}/system/{f}', f'{t}/system/{f}')
    return t


def system_data(co2, mineral):
    sd = json.load(open(f'{PARAMS}/system_data.json'))
    case = sd['case'][0]
    case['assets']['path'] = 'assets'
    case['nodes']['path'] = f'system/{CO2[co2]}'
    if mineral != 'nocap':
        budgets = {f'cap_{m}': {'commodity': m, 'limit': float(v)} for m, v in caps[mineral].items()}
        case['constraints'] = {'EmbodiedCommodityCapConstraint': {'budgets': budgets}}
    return sd


def build_case(t, ssp, mem, year, co2, mineral):
    d = f'{ROOT}/runs/{ssp}/{mem}/{year}/{co2}__{mineral}'
    if os.path.exists(f'{d}/system_data.json'):
        return d
    os.makedirs(f'{d}/system', exist_ok=True)
    for sub in ('assets', 'settings', 'user_additions'):
        if not os.path.exists(f'{d}/{sub}'):
            shutil.copytree(f'{t}/{sub}', f'{d}/{sub}')
    for f in os.listdir(f'{t}/system'):
        if f in LINKED:
            continue
        shutil.copy2(f'{t}/system/{f}', f'{d}/system/{f}')
    av = f'{CLIM}/{ssp}/{mem}/{year}/availability_1.csv'
    assert os.path.exists(av), av
    for f, src in (('availability_1.csv', av), ('demand_1.csv', f'{t}/system/demand_1.csv'),
                   ('fuel_prices_1.csv', f'{t}/system/fuel_prices_1.csv')):
        if not os.path.lexists(f'{d}/system/{f}'):
            os.symlink(src, f'{d}/system/{f}')
    json.dump(system_data(co2, mineral), open(f'{d}/system_data.json', 'w'), indent=4)
    return d


if __name__ == '__main__':
    t = build_template()
    test = '--test' in sys.argv
    combos = [('ssp245', 'r1i1p1f1')] if test else COMBOS
    years = [2050] if test else YEARS
    tasks = []
    for ssp, mem in combos:
        for y in years:
            for co2 in CO2:
                for mi in MINERAL:
                    tasks.append(build_case(t, ssp, mem, y, co2, mi))
    name = 'tasks_test.txt' if test else 'tasks_all.txt'
    os.makedirs(f'{ROOT}/tasks', exist_ok=True)
    open(f'{ROOT}/tasks/{name}', 'w').write('\n'.join(tasks) + '\n')
    print(len(tasks), 'cases ->', name)
