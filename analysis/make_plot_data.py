#!/usr/bin/env python
"""One plot-ready workbook for co-authors: one row per model run (no hourly results, no figures).
Inputs are the existing per-run aggregates (summary/, analysis/cache/, regret/, including the VOLL table regret/voll_oos_long.csv) plus the
asset input files (mineral content) and the 6 multi-year (SAA) plan capacity files.
Output: analysis/isone_plot_data.xlsx"""
import glob, json, os
import numpy as np
import pandas as pd

ROOT = os.environ['ISONE_WORK']  # work directory, see config/paths.env.example
PARAMS = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'params')
C = f'{ROOT}/analysis/cache'
OUT = f'{ROOT}/analysis/isone_plot_data.xlsx'

CO2L = {'noCO2cap': 'none', 'CO2cap50': '50%', 'CO2cap05': '5%'}
MINL = {'nocap': 'none', 'cap30': '30%', 'cap10': '10%'}
TECH = [('landbasedwind', 'wind'), ('utilitypv', 'solar_pv'), ('combined_cycle_hframe_moderate', 'gas_cc'),
        ('hframe_95_ccs', 'gas_cc_ccs'), ('naturalgas_combustion_turbine', 'gas_ct'), ('nuclear_nuclear__large', 'nuclear'),
        ('battery_storage_lfp', 'battery_lfp'), ('battery_storage_na_ion', 'battery_naion'), ('battery_storage_nmc', 'battery_nmc')]
KEYS = ['weather_year', 'ssp', 'member', 'year', 'co2_cap', 'mineral_cap']


def wy(ssp, mem, year):
    return f'{ssp}_{str(mem)[:2]}_{int(year)}'


def keyed(d):
    d = d.copy()
    d.insert(0, 'weather_year', [wy(*t) for t in zip(d.ssp, d.member, d.year)])
    d['member'] = d.member.str[:2]
    d['co2_cap'] = d.co2.map(CO2L); d['mineral_cap'] = d.mineral.map(MINL)
    return d.drop(columns=['co2', 'mineral'])


def cell_split(cell):
    c, m = cell.split('__')
    return CO2L[c], MINL[m]


sheets, notes = {}, {}

# ---------------- plans: one row per single-year plan (2,340) ----------------
s = keyed(pd.read_csv(f'{ROOT}/summary/case_summary.csv'))
p = s[KEYS].copy()
p['solve_status'] = np.where(s.near_optimal, 'near-optimal', s.status)
p['system_cost_B'] = s.objective / 1e9
ref = p[p.mineral_cap == 'none'].set_index(['weather_year', 'co2_cap']).system_cost_B
p['cost_increase_vs_no_mineral_cap_pct'] = 100 * (p.system_cost_B / ref.reindex(pd.MultiIndex.from_frame(p[['weather_year', 'co2_cap']])).values - 1)
ct = keyed(pd.read_csv(f'{C}/costs_by_type_long.csv'))
ct = ct[(ct.type != 'Total') & (ct.category != 'Total')]   # the file also holds Total rows
cat = ct.pivot_table(index='weather_year co2_cap mineral_cap'.split(), columns='category', values='value', aggfunc='sum') / 1e9
cat.columns = [f'cost_{c}_B' for c in cat.columns]
p = p.merge(cat.fillna(0).reset_index(), on=['weather_year', 'co2_cap', 'mineral_cap'], how='left')
for t in ['onshore_wind_new', 'utility_pv_new', 'ngcc_new', 'ngcc_ccs_new', 'ngct_new', 'nuclear_new']:
    nm = dict(onshore_wind_new='wind', utility_pv_new='solar_pv', ngcc_new='gas_cc', ngcc_ccs_new='gas_cc_ccs', ngct_new='gas_ct', nuclear_new='nuclear')[t]
    p[f'new_{nm}_GW'] = s[f'{t}_MW'].values / 1e3
for ch in ['lfp', 'naion', 'nmc']:
    p[f'battery_{ch}_GW'] = s[f'bess_{ch}_MW'].values / 1e3
    p[f'battery_{ch}_GWh'] = s[f'bess_{ch}_MWh'].values / 1e3
p['battery_total_GW'] = p[[f'battery_{c}_GW' for c in ['lfp', 'naion', 'nmc']]].sum(1)
p['battery_total_GWh'] = p[[f'battery_{c}_GWh' for c in ['lfp', 'naion', 'nmc']]].sum(1)
p['unserved_energy_GWh'] = s.nsd_MWh.values / 1e3
ex = keyed(pd.read_csv(f'{C}/case_extra.csv'))
p = p.merge(ex[['weather_year', 'co2_cap', 'mineral_cap', 'co2_price', 'curtail_MWh']], on=['weather_year', 'co2_cap', 'mineral_cap'], how='left')
p['curtailment_GWh'] = p.pop('curtail_MWh') / 1e3
p = p.rename(columns={'co2_price': 'co2_shadow_price_usd_per_t'})
capped = (p.mineral_cap != 'none').values
p['n_binding_minerals'] = np.where(capped, s.n_binding.fillna(0).values, np.nan)
p['binding_minerals'] = np.where(capped, s.binding.fillna('none').str.replace(';', ', ').values, '')
cf = pd.read_csv(f'{C}/annual_cf.csv')
cf['weather_year'] = [wy(*t) for t in zip(cf.ssp, cf.member, cf.year)]
cfs = cf.groupby(['weather_year', 'technology']).capacity_factor.mean().unstack().rename(columns={'onshore_wind': 'wind_cf', 'utility_pv': 'solar_pv_cf', 'offshore_wind': 'offshore_wind_cf'})
p = p.merge(cfs.reset_index(), on='weather_year', how='left')
sheets['plans'] = p
notes['plans'] = ('One row per single-year plan: 260 weather-years x 3 CO2 caps x 3 mineral caps = 2,340. '
                  'Cost = 25-year discounted system cost, billion USD; cost_* columns are its parts. New capacity is built on top of the existing fleet. '
                  'wind_cf / solar_pv_cf = mean annual capacity factor of the 6 zones in that weather-year.')

# per-zone new capacity and transmission
cl = keyed(pd.read_csv(f'{ROOT}/summary/capacity_long.csv'))
cl['zone'] = cl.resource_id.str.split('_').str[0]
rows = []
for key, nm in TECH:
    q = cl[cl.resource_id.str.contains(key) & ~cl.component_type.str.startswith('Bidirectional')]
    g = q.groupby(['weather_year', 'co2_cap', 'mineral_cap', 'zone']).capacity_MW.sum().rename(f'{nm}_MW' if 'battery' in nm else f'new_{nm}_MW')
    rows.append(g)
z = pd.concat(rows, axis=1).fillna(0).reset_index()
z = p[KEYS].merge(z, on=['weather_year', 'co2_cap', 'mineral_cap'], how='left')
sheets['plan_capacity_by_zone'] = z
notes['plan_capacity_by_zone'] = 'New capacity per zone (MW) for each of the 2,340 plans. Battery power (MW) only; battery energy by zone is not in the summary.'
tl = cl[cl.component_type.str.startswith('Bidirectional')].pivot_table(index=['weather_year', 'co2_cap', 'mineral_cap'], columns='resource_id', values='capacity_MW', aggfunc='sum')
tl.columns = [f'{c}_MW' for c in tl.columns]
sheets['plan_transmission'] = p[KEYS].merge(tl.reset_index(), on=['weather_year', 'co2_cap', 'mineral_cap'], how='left')
notes['plan_transmission'] = 'Capacity of the 7 inter-zone lines (MW, existing + new) in each plan.'

# cost by technology type
cbt = ct.pivot_table(index=KEYS + ['type'], columns='category', values='value', aggfunc='sum') / 1e9
grid = p[KEYS].merge(pd.DataFrame({'type': sorted(ct.type.unique())}), how='cross')
cbt = grid.merge(cbt.reset_index(), on=KEYS + ['type'], how='left').fillna(0).set_index(KEYS + ['type'])
cbt.columns = [f'cost_{c}_B' for c in cbt.columns]
sheets['plan_cost_by_tech'] = cbt.reset_index()
notes['plan_cost_by_tech'] = 'Each plan\'s system cost split by technology type and cost category (billion USD, 25-year discounted).'

# minerals used, wide
ml = keyed(pd.read_csv(f'{ROOT}/summary/minerals_long.csv'))
mw = ml.pivot_table(index=['weather_year', 'co2_cap', 'mineral_cap'], columns='commodity', values='tonnes', aggfunc='sum').fillna(0)
mw.columns = [f'{c}_t' for c in mw.columns]
sheets['plan_mineral_use'] = p[KEYS].merge(mw.reset_index(), on=['weather_year', 'co2_cap', 'mineral_cap'], how='left')
notes['plan_mineral_use'] = 'Tonnes of each material embodied in the new capacity of each plan (lithium as carbonate equivalent). 13 of these are capped.'

# per-mineral cap use and shadow price for capped plans
prices = json.load(open(f'{ROOT}/mineral_caps/ref_prices_2024_v2.json'))
du = keyed(pd.read_csv(f'{C}/mineral_duals_long.csv'))
du = du.rename(columns={'commodity': 'mineral', 'usage': 'used_t', 'limit': 'cap_t', 'shadow_price': 'shadow_price_usd_per_t'})
du['binding'] = du.used_t >= 0.999 * du.cap_t
du['market_price_usd_per_t'] = du.mineral.map(prices)
du['shadow_price_over_market_price'] = du.shadow_price_usd_per_t / du.market_price_usd_per_t
sheets['plan_mineral_caps'] = du[KEYS + ['mineral', 'used_t', 'cap_t', 'binding', 'shadow_price_usd_per_t', 'market_price_usd_per_t', 'shadow_price_over_market_price']]
notes['plan_mineral_caps'] = ('For the 1,560 plans with a mineral cap: tonnes used vs cap for each of the 13 capped minerals, and the shadow price '
                              '(25-year system cost saved per extra tonne, USD/t). binding = use >= 99.9% of cap.')

# weather: capacity factor by zone
cz = cf.pivot_table(index=['weather_year', 'ssp', 'member', 'year', 'zone'], columns='technology', values='capacity_factor').reset_index()
cz['member'] = cz.member.str[:2]
sheets['weather_cf_by_zone'] = cz.rename(columns={'onshore_wind': 'wind_cf', 'utility_pv': 'solar_pv_cf', 'offshore_wind': 'offshore_wind_cf'})
notes['weather_cf_by_zone'] = 'Annual mean capacity factor of new wind and solar PV in each zone and weather-year (input to the model).'

# ---------------- buy-extra-tonnes runs (soft mineral cap, 60) ----------------
ms = pd.read_csv(f'{C}/minsoft_v2_long.csv')
b = pd.DataFrame({'co2_cap': ms.co2.map(CO2L), 'mineral_cap': '10%', 'weather_year': ms.year,
                  'price_multiplier': ms.mult, 'solve_status': np.where(ms.near_optimal, 'near-optimal', ms.status),
                  'system_cost_B': ms.obj_B, 'cost_no_mineral_cap_B': ms.nocap_obj_B, 'cost_hard_10pct_cap_B': ms.hard_obj_B})
b['cost_increase_vs_no_mineral_cap_pct'] = 100 * (b.system_cost_B / b.cost_no_mineral_cap_B - 1)
b['hard_cap_cost_increase_pct'] = 100 * (b.cost_hard_10pct_cap_B / b.cost_no_mineral_cap_B - 1)
b['purchase_cost_B'] = ms.penalty_B
b['system_cost_excl_purchase_B'] = b.system_cost_B - b.purchase_cost_B
for a, nm in [('wind_GW', 'new_wind_GW'), ('pv_GW', 'new_solar_pv_GW'), ('ngcc_GW', 'new_gas_cc_GW'), ('ccs_GW', 'new_gas_cc_ccs_GW'),
              ('nuc_GW', 'new_nuclear_GW'), ('lfp_GWh', 'battery_lfp_GWh'), ('naion_GWh', 'battery_naion_GWh'), ('nmc_GWh', 'battery_nmc_GWh'),
              ('nsd_GWh', 'unserved_energy_GWh')]:
    b[nm] = ms[a]
for m in sorted(prices):
    b[f'{m}_used_t'] = ms[f'{m}_use_t']; b[f'{m}_above_cap_t'] = ms[f'{m}_excess_t']
sheets['buy_extra_tonnes_runs'] = b
notes['buy_extra_tonnes_runs'] = ('60 runs where tonnes above the 10% cap can be bought: 2 CO2 caps x 10 test weather-years x 3 prices '
                                  '(1, 10, 100 times the market price). system_cost_B includes the purchase of tonnes above the cap (purchase_cost_B). '
                                  'Cost increase is against the uncapped plan of the same weather-year.')

# ---------------- out-of-sample runs (1,320) ----------------
W = pd.read_csv(f'{C}/figR_test_weights.csv', index_col=0).weight
hard = pd.read_csv(f'{ROOT}/regret/regret_saa_long.csv'); hard['voll'] = 10000
soft = pd.read_csv(f'{ROOT}/regret/regret_soft_saa_long.csv'); soft['voll'] = 10000
vo = pd.read_csv(f'{ROOT}/regret/voll_oos_long.csv')
o = pd.concat([hard, soft, vo], ignore_index=True)
TY = list(W.index)
ptype = lambda x: 'single-year' if x in TY else ('multi-year, 4 years + costliest' if 'tail' in x else 'multi-year, 5 years')
oo = pd.DataFrame({'co2_rule': o.co2.map({'hard': 'strict cap', 'soft': 'overshoot fee 2,500 USD/t'}),
                   'voll_usd_per_MWh': o.voll})
oo['co2_cap'], oo['mineral_cap'] = zip(*o.cell.map(cell_split))
oo['plan'] = o.plan; oo['plan_type'] = o.plan.map(ptype)
oo['test_weather_year'] = o.test; oo['test_weight'] = o.test.map(W)
oo['plan_is_test_year'] = o.plan == o.test
oo['solve_status'] = np.where(o.near_optimal.astype(str) == 'True', 'near-optimal', o.status)
oo['oos_cost_B'] = o.total_oos / 1e9; oo['perfect_foresight_cost_B'] = o.pf / 1e9; oo['regret_B'] = o.regret / 1e9
oo['regret_pct'] = 100 * o.regret / o.pf
oo['plan_investment_B'] = o.plan_inv / 1e9; oo['fuel_B'] = o.fuel / 1e9; oo['unserved_energy_cost_B'] = o.nsd_cost / 1e9
oo['unserved_energy_GWh'] = o.nsd_MWh / 1e3; oo['co2_above_cap_kt'] = o.co2_excess_t / 1e3
oo['co2_shadow_price_usd_per_t'] = o.co2_price
sheets['oos_runs'] = oo
notes['oos_runs'] = ('Fixed plans run in other weather-years (capacity fixed, operations re-optimized). One row per (plan, test year). '
                     'regret = oos cost - cost of the plan built for that test year with perfect foresight. 10 test years; weight = share of the 260 '
                     'weather-years each test year represents. Single-year plans are usually scored on the 9 test years other than their own '
                     '(plan_is_test_year = TRUE rows have regret ~ 0). VOLL 2,000 and 50,000 runs: single-year plans re-optimized at that VOLL, strict CO2 rule.')

# test years
pf = oo[(oo.voll_usd_per_MWh == 10000) & (oo.co2_rule == 'strict cap')].groupby(['test_weather_year', 'co2_cap', 'mineral_cap']).perfect_foresight_cost_B.first().unstack([1, 2])
pf.columns = [f'perfect_foresight_cost_B_co2_{a}_mineral_{m}' for a, m in pf.columns]
ty = pd.DataFrame({'test_weather_year': TY, 'weight': W.values}).merge(pf.reset_index(), on='test_weather_year')
ty['cost_rank_of_10'] = ty['perfect_foresight_cost_B_co2_5%_mineral_none'].rank().astype(int)
sheets['test_years'] = ty.sort_values('cost_rank_of_10')
notes['test_years'] = 'The 10 test weather-years: evenly spaced ranks of system cost (5% CO2 cap, no mineral cap) among the 260; weight used in expected values.'

# plans built for the out-of-sample experiment: multi-year (SAA) and VOLL variants
def resdir(c):
    st = json.load(open(f'{c}/run_status.json'))
    r = os.path.join(st.get('output_path', '') or '', 'results')
    return r if os.path.exists(f'{r}/objective_value.csv') else f'{c}/results_001/results'


def new_capacity(r, nyears=1):
    cap = pd.read_csv(f'{r}/capacity.csv'); cap = cap[cap.variable == 'capacity']
    e, st = cap[~cap.component_type.str.startswith('Storage')], cap[cap.component_type.str.startswith('Storage')]
    out = {}
    for key, nm in TECH:
        out[f'{nm}_GW' if 'battery' in nm else f'new_{nm}_GW'] = e[e.resource_id.str.contains(key)].value.sum() / 1e3
        if 'battery' in nm:
            out[f'{nm}_GWh'] = st[st.resource_id.str.contains(key)].value.sum() / 1e3
    out['battery_total_GW'] = sum(out[f'battery_{c}_GW'] for c in ['lfp', 'naion', 'nmc'])
    out['battery_total_GWh'] = sum(out[f'battery_{c}_GWh'] for c in ['lfp', 'naion', 'nmc'])
    out['unserved_energy_GWh_per_year'] = pd.read_csv(f'{r}/non_served_demand.csv').value.sum() / 1e3 / nyears
    return out


rows = []
for d in sorted(glob.glob(f'{ROOT}/saa/*/K5*')):
    cell, k = d.split('/')[-2:]
    meta = json.load(open(f'{d}/saa_meta.json'))
    co2, mi = cell_split(cell)
    rows.append(dict(plan=f'SAA_{k}', plan_type=ptype(f'SAA_{k}'), co2_cap=co2, mineral_cap=mi, voll_usd_per_MWh=10000,
                     training_weather_years=', '.join(wy(*t) for t in meta['train_years']), **new_capacity(resdir(d), len(meta['train_years']))))
for vl in [2000, 50000]:
    for d in sorted(glob.glob(f'{ROOT}/voll/v{vl}/plan/*/*')):
        cell, plan = d.split('/')[-2:]
        co2, mi = cell_split(cell)
        rows.append(dict(plan=plan, plan_type='single-year', co2_cap=co2, mineral_cap=mi, voll_usd_per_MWh=vl, **new_capacity(resdir(d))))
sheets['oos_plans_extra'] = pd.DataFrame(rows)
notes['oos_plans_extra'] = ('Capacity of plans used only in the out-of-sample runs: 6 multi-year (SAA) plans and the single-year plans re-optimized at '
                            'VOLL 2,000 and 50,000 USD/MWh (the 10,000 versions are in the plans sheet). unserved_energy_GWh_per_year = unserved energy in the planning year(s); for multi-year plans the mean over the training years.')

# ---------------- inputs: caps and mineral content ----------------
cp = pd.read_csv(f'{PARAMS}/mineral_caps/caps_table.csv')
cp['market_price_usd_per_t'] = cp.mineral.map(prices)
sheets['mineral_caps'] = cp.rename(columns={'US_supply_t_per_yr_2020_24_mean': 'us_supply_t_per_yr_2020_24', 'cap30_t': 'cap_30pct_t', 'cap10_t': 'cap_10pct_t'})
notes['mineral_caps'] = 'Cap = US supply (2020-24 mean, USGS MCS 2025) x New England share 3.95% x 30% or 10% x 25 years. Lithium as carbonate equivalent.'
rows = []
keys = '|'.join(k for k, _ in TECH)
for f, basis, pre in [('vre', 'per MW', ''), ('naturalgas_power', 'per MW', ''), ('uranium_power', 'per MW', ''), ('electricity_stor', 'per MWh', 'storage--')]:
    d = pd.read_csv(f'{ROOT}/template/assets/{f}.csv')
    d = d[d.id.str.contains(keys)]
    for c in [c for c in d.columns if c.startswith(pre + 'embodied_commodities--')]:
        for rid, val in zip(d.id, d[c].fillna(0).astype(float)):
            if val != 0:
                tech = next(nm for k, nm in TECH if k in rid)
                rows.append(dict(technology=tech, resource_id=rid, zone=rid.split('_')[0], basis=basis, mineral=c.split('--')[-1],
                                 tonnes_per_unit=val, capped=c.split('--')[-1] in prices))
sheets['mineral_content'] = pd.DataFrame(rows)
notes['mineral_content'] = 'Tonnes of each material per MW of new capacity (per MWh of energy for batteries), as input to the model, for each new-build resource.'

# ---------------- write ----------------
for k, d in sheets.items():
    for c in d.columns:
        if d[c].dtype == float and not (c.endswith(('_t', 'usd_per_t', 'tonnes_per_unit', 'over_market_price')) or k in ('mineral_content', 'mineral_caps')):
            d[c] = d[c].round(2 if c.endswith('_MW') else 5)
        if d[c].dtype == float and k != 'mineral_content':
            d.loc[d[c].abs() < 1e-6, c] = 0.0

readme = [['ISO-NE 2050 capacity planning under critical-mineral caps: plot-ready data (one row per model run)'], [''],
          ['Units: costs in billion USD (25-year discounted system cost); capacity in GW or MW as named; energy in GWh; minerals in tonnes; percentages in %.'],
          ['Caps: co2_cap = annual CO2 limit as share of the uncapped 39.2 Mt (none, 50% = 19.6 Mt, 5% = 2.0 Mt); mineral_cap = none, 30% or 10% of the New England share of US supply.'],
          ['Weather-year id: <SSP>_<member>_<year>, e.g. ssp245_r1_2044 (MRI-ESM2-0, 13 runs x 2041-2060 = 260 weather-years). Demand, hydro and fuel prices are the same in every weather-year.'],
          ['Battery chemistries (LFP, sodium-ion, NMC) have equal costs in the model, so without a mineral cap the split among them is arbitrary; use the total.'],
          ['2 of the 2,340 plans are near-optimal (solve_status column); all others optimal. Hourly results are not included.'],
          ['Capacity factors: wind_cf / solar_pv_cf = mean of 6 zones; offshore_wind_cf = mean of MA1 and RI1 (offshore wind is not a new-build option). '
           'binding_minerals / n_binding_minerals are blank for plans without a mineral cap. Shadow prices below ~1 USD/t are solver noise; use the binding column.'], [''],
          ['Sheet', 'Rows', 'What it contains']]
for k, d in sheets.items():
    readme.append([k, len(d), notes[k]])
readme += [[''], ['Poster figures can be rebuilt from:'],
           ['Q1 capacity', '', 'plans: co2_cap = 5%, mean over weather-years by mineral_cap (new_*_GW, battery_*_GWh)'],
           ['Q2 left', '', 'plans: mean of cost_increase_vs_no_mineral_cap_pct by co2_cap and mineral_cap'],
           ['Q2 right', '', 'buy_extra_tonnes_runs: median of cost_increase_vs_no_mineral_cap_pct by co2_cap and price_multiplier; hard_cap_cost_increase_pct for "not allowed"'],
           ['Q3', '', 'plans: co2_cap = 5%, mineral_cap = 10%, cost_increase_vs_no_mineral_cap_pct by ssp / member, and against wind_cf'],
           ['Q4', '', 'oos_runs: voll_usd_per_MWh = 10,000, co2_cap = 5%, plan_type = single-year, plan_is_test_year = FALSE; for each co2_rule and mineral_cap (none, 10%): '
                  'weighted mean of regret_B per plan (test_weight renormalised over its 9 test years), then median over the 10 plans']]
with pd.ExcelWriter(OUT, engine='openpyxl') as xw:
    pd.DataFrame(readme).to_excel(xw, sheet_name='README', index=False, header=False)
    for k, d in sheets.items():
        d.to_excel(xw, sheet_name=k, index=False)
    from openpyxl.styles import Font
    for k, ws in xw.sheets.items():
        if k == 'README':
            ws['A1'].font = Font(bold=True, size=13)
            hdr = next(r[0].row for r in ws.iter_rows(min_col=1, max_col=1) if r[0].value == 'Sheet')
            for c in ws[hdr]: c.font = Font(bold=True)
            ws.column_dimensions['A'].width = 24; ws.column_dimensions['B'].width = 8; ws.column_dimensions['C'].width = 150
            continue
        for c in ws[1]: c.font = Font(bold=True)
        ws.freeze_panes = 'B2'; ws.auto_filter.ref = ws.dimensions
        for col in ws.iter_cols(min_row=1, max_row=1):
            ws.column_dimensions[col[0].column_letter].width = max(10, min(40, len(str(col[0].value)) + 2))
for k, d in sheets.items():
    print(f'{k:24s} {d.shape}')
print('wrote', OUT)
