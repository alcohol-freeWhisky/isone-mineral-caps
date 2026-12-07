#!/usr/bin/env python
"""Three cheap add-on analyses (no new model runs).
 (a) Minimum detectable effect (MDE, alpha=0.05 two-sided, power 0.8) for the scenario comparisons,
     using the member-to-member spread of 20-yr means (ssp245 + ssp370, df=8) as the noise.
 (b) Battery-chemistry tie: the cost-equivalent range of Li / Co / graphite / Ni demand under no mineral cap.
Outputs: analysis/cache/extras_mde.csv, extras_chemistry_range.csv
"""
import os
import numpy as np, pandas as pd, matplotlib
from scipy import stats
matplotlib.use('Agg')
import matplotlib.pyplot as plt
ROOT = os.environ['ISONE_WORK']  # work directory, see config/paths.env.example
PARAMS = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'params')
CACHE, FIG = f'{ROOT}/analysis/cache', f'{ROOT}/analysis/figs'
plt.rcParams.update({'font.size': 12, 'axes.titlesize': 14, 'axes.titleweight': 'bold', 'axes.labelsize': 12,
                     'axes.spines.top': False, 'axes.spines.right': False, 'axes.grid': True,
                     'grid.color': '#e6e6e6', 'axes.axisbelow': True, 'legend.frameon': False,
                     'savefig.dpi': 200, 'savefig.bbox': 'tight'})
K = ['ssp', 'member', 'year']

# ---------------- (a) MDE ----------------
m = pd.read_csv(f'{CACHE}/figV_metrics_per_year.csv')
rows = []
tcrit = stats.t.ppf(0.975, 8) + stats.t.ppf(0.8, 8)
for col, lab in [('wind_CF', 'Wind CF'), ('pv_CF', 'PV CF'), ('cost_B', 'System cost'),
                 ('prem10_pct', 'Cost of 10% mineral cap'), ('prem30_pct', 'Cost of 30% mineral cap'),
                 ('bess_GWh', 'Battery energy'), ('wind_GW', 'New wind'), ('pv_GW', 'New PV'),
                 ('Lithium_sp_cap10_k$', 'Li shadow price (10% cap)')]:
    for co2 in (['all'] if col.endswith('CF') else ['noCO2cap', 'CO2cap50', 'CO2cap05']):
        d = m.drop_duplicates(K) if co2 == 'all' else m[m.co2 == co2]
        mm = d[d.ssp.isin(['ssp245', 'ssp370'])].groupby(['ssp', 'member'])[col].mean()
        res = (mm - mm.groupby(level=0).transform('mean')).values
        sig_m = np.sqrt((res ** 2).sum() / 8)                      # sd of a 20-yr member mean
        sw = d.groupby(K[:2])[col].std().mean()                   # year-to-year sd within a run
        mu = d[col].mean()
        rows.append(dict(metric=col, label=lab, co2=co2, mean=mu,
                         interannual_cv_pct=100 * sw / abs(mu),
                         member_sd_of_20yr_mean_pct=100 * sig_m / abs(mu),
                         # ssp245 vs ssp370, 5 members each
                         mde_245v370_pct=100 * tcrit * sig_m * np.sqrt(2 / 5) / abs(mu),
                         # total change ssp119 -> ssp585 (4 steps) detectable with one member per SSP
                         mde_trend_119to585_pct=100 * tcrit * 4 * sig_m / np.sqrt(10) / abs(mu),
                         # two single members (r1 vs r1) of two SSPs
                         mde_single_pair_pct=100 * tcrit * sig_m * np.sqrt(2) / abs(mu)))
mde = pd.DataFrame(rows)
mde.to_csv(f'{CACHE}/extras_mde.csv', index=False)
print(mde.round(2).to_string())

# ---------------- (b) chemistry tie ----------------
# battery mineral content (t per MWh) from the asset parameters; the same in every zone
st = pd.read_csv(f'{PARAMS}/template/assets/electricity_stor.csv')
inten = {}
for key, lab in [('lfp', 'BESS_LFP'), ('na_ion', 'BESS_Na-ion'), ('nmc', 'BESS_NMC')]:
    v = st[st.id.str.contains(f'battery_storage_{key}_')].filter(like='storage--embodied_commodities--').fillna(0.0)
    assert len(v) == 6 and (v.nunique() == 1).all(), key
    inten[lab] = v.iloc[0].rename(lambda c: c.split('--')[-1])
inten = pd.DataFrame(inten).T
s = pd.read_csv(f'{ROOT}/summary/case_summary.csv')
s = s[s.mineral == 'nocap']
s['bess_MWh'] = s.bess_lfp_MWh + s.bess_naion_MWh + s.bess_nmc_MWh
mi = pd.read_csv(f'{ROOT}/summary/minerals_long.csv')
mi = mi[mi.mineral == 'nocap'].pivot_table(index=K + ['co2'], columns='commodity', values='tonnes').fillna(0)
s = s.set_index(K + ['co2'])
out = []
for c in ['Lithium', 'Cobalt', 'Graphite', 'Nickel', 'Manganese']:
    per = inten[c]                                             # t per MWh of storage energy
    bat_rep = (s.bess_lfp_MWh * per['BESS_LFP'] + s.bess_naion_MWh * per['BESS_Na-ion'] + s.bess_nmc_MWh * per['BESS_NMC'])
    other = mi[c].reindex(s.index) - bat_rep                    # non-battery part (wind, CCS, ...)
    lo = other + s.bess_MWh * per.min(); hi = other + s.bess_MWh * per.max()
    for co2 in ['noCO2cap', 'CO2cap50', 'CO2cap05']:
        i = s.index.get_level_values('co2') == co2
        out.append(dict(commodity=c, co2=co2, reported_t=mi[c].reindex(s.index)[i].mean(), min_t=lo[i].mean(),
                        max_t=hi[i].mean(), battery_share_of_reported=(bat_rep[i] / mi[c].reindex(s.index)[i]).mean(),
                        min_chem=per.idxmin(), max_chem=per.idxmax(), max_resid_t=float(np.abs(other[i][other[i] < 0]).max()) if (other[i] < 0).any() else 0.0))
chem = pd.DataFrame(out)
chem.to_csv(f'{CACHE}/extras_chemistry_range.csv', index=False)
print(chem.round(1).to_string())

