#!/usr/bin/env python
"""Soft mineral constraint (procurement penalty) experiment.

Same budgets as the 10% mineral cap, but each budget gets Macro's native `penalty`:
excess tonnes above the limit are allowed at  m x reference price  (NPV $ per tonne, one-time,
same units as the hard-cap shadow prices). m in {1, 10, 100}. m=100 exceeds the Li and Ni hard-cap shadow prices (it reproduces the hard-cap
cost under 5% CO2) but NOT the Dy shadow price under 50% CO2 (1.6-3.6e8 $/t, VOLL-driven), where ~1 t of Dy excess remains.
Cells: CO2cap05 and CO2cap50; climate-years: the 10 OOS test years (regret/years.json).
Layout: minsoft/<co2>__cap10_m<m>/<ssp>_<mem>_<yr>/   -> tasks/tasks_minsoft_v2.txt

Reference prices: approximate 2024 market prices, USD per tonne of contained element
(order of magnitude only; Li from lithium carbonate ~11 k$/t x 1/0.188).
"""
import json, os, shutil, sys
ROOT = os.environ['ISONE_WORK']  # work directory, see config/paths.env.example
os.makedirs(f'{ROOT}/mineral_caps', exist_ok=True)
REF = {'Aluminum': 2400, 'Cobalt': 26000, 'Gallium': 600000, 'Graphite': 1000, 'Lithium': 60000,
       'Manganese': 2000, 'Nickel': 17000, 'Silicon': 2500, 'Tin': 30000, 'Titanium': 9000,
       'Neodymium': 70000, 'Praseodymium': 70000, 'Dysprosium': 300000}
# v2 (default since 2026-11-30): Van Roijen battery Li intensities (~0.68 t/MWh) are most consistent with
# lithium-carbonate-equivalent mass, so Li is priced as LCE (~11 k$/t); graphite at battery-anode grade (~6 k$/t).
# v1 (minsoft/, kept as a sensitivity): Li 60 k$/t (contained Li), graphite 1 k$/t (natural flake).
VERSION = 'v1' if '--v1' in sys.argv else 'v2'
if VERSION == 'v2':
    REF = dict(REF, Lithium=11000, Graphite=6000)
TREE = 'minsoft' if VERSION == 'v1' else 'minsoft_v2'
MULT = [1, 10, 100]
CO2 = ['CO2cap05', 'CO2cap50']

if __name__ == '__main__':
    yrs = json.load(open(f'{ROOT}/regret/years.json'))
    json.dump(REF, open(f'{ROOT}/mineral_caps/ref_prices_2024_{VERSION}.json', 'w'), indent=1)
    tasks = []
    for co2 in CO2:
        for m in MULT:
            for ssp, mem, yr in yrs:
                src = f'{ROOT}/runs/{ssp}/{mem}/{yr}/{co2}__cap10'
                d = f'{ROOT}/{TREE}/{co2}__cap10_m{m}/{ssp}_{mem[:2]}_{yr}'
                tasks.append(d)
                if os.path.exists(f'{d}/system_data.json'):
                    continue
                os.makedirs(d, exist_ok=True)
                for sub in ('system', 'assets', 'settings', 'user_additions'):
                    shutil.copytree(f'{src}/{sub}', f'{d}/{sub}', symlinks=True)
                sd = json.load(open(f'{src}/system_data.json'))
                for b in sd['case'][0]['constraints']['EmbodiedCommodityCapConstraint']['budgets'].values():
                    b['penalty'] = float(m * REF[b['commodity']])
                json.dump(sd, open(f'{d}/system_data.json', 'w'), indent=4)
                json.dump({'co2': co2, 'mult': m, 'year': [ssp, mem, yr], 'src': src, 'ref_prices': REF, 'version': VERSION},
                          open(f'{d}/minsoft_meta.json', 'w'), indent=1)
    os.makedirs(f'{ROOT}/tasks', exist_ok=True)
    open(f'{ROOT}/tasks/tasks_{TREE}.txt', 'w').write('\n'.join(tasks) + '\n')
    print(len(tasks), 'cases')
