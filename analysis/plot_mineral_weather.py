#!/usr/bin/env python
"""Weather effect under mineral constraints, from EXISTING results only (no new runs).

Inputs : analysis/cache/figV_metrics_per_year.csv (per climate-year metrics from analyze_climate_split.py)
         summary/case_summary.csv (2340 single-year plans)
Outputs: analysis/figs/figW1_mineral_weather.png + analysis/cache/figW1_mineral_weather_data.csv
         analysis/cache/figW_capped_plan_spread.csv (capped-plan build: year-to-year vs SSP vs member spread)
"""
import os
import numpy as np, pandas as pd, matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from scipy.stats import spearmanr
ROOT = os.environ['ISONE_WORK']  # work directory, see config/paths.env.example
CACHE, FIG = f'{ROOT}/analysis/cache', f'{ROOT}/analysis/figs'
plt.rcParams.update({'font.size': 12, 'axes.titlesize': 13, 'axes.labelsize': 12, 'axes.spines.top': False,
                     'axes.spines.right': False, 'axes.grid': True, 'grid.color': '#e6e6e6', 'axes.axisbelow': True,
                     'legend.frameon': False, 'savefig.dpi': 200, 'savefig.bbox': 'tight'})
SSPC = {'ssp119': '#1fb58f', 'ssp126': '#3b8bd9', 'ssp245': '#7b5ce5', 'ssp370': '#f2b134', 'ssp585': '#f47230'}
d = pd.read_csv(f'{CACHE}/figV_metrics_per_year.csv')
d['mem'] = d.member.str[:2]

# ---- capped-plan build spread (cap10) ----
s = pd.read_csv(f'{ROOT}/summary/case_summary.csv')
s['bess_GWh'] = (s.bess_lfp_MWh + s.bess_naion_MWh + s.bess_nmc_MWh) / 1e3
for c, n in [('onshore_wind_new_MW', 'wind_GW'), ('utility_pv_new_MW', 'pv_GW'), ('nuclear_new_MW', 'nuclear_GW'),
             ('ngcc_ccs_new_MW', 'ccs_GW'), ('ngcc_new_MW', 'ngcc_GW')]:
    s[n] = s[c] / 1e3
s['cost_B'] = s.objective / 1e9
s['mem'] = s.member.str[:2]
rows = []
for co2 in ['CO2cap05', 'CO2cap50']:
    e = s[(s.co2 == co2) & (s.mineral == 'cap10')].copy()
    e['run'] = e.ssp + '_' + e.mem
    for v in ['cost_B', 'bess_GWh', 'wind_GW', 'pv_GW', 'nuclear_GW', 'ccs_GW', 'ngcc_GW']:
        x = e[v]; tot = x.var(ddof=0)
        r1 = e[e.mem == 'r1'].groupby('ssp')[v].mean(); m370 = e[e.ssp == 'ssp370'].groupby('mem')[v].mean()
        rows.append(dict(co2=co2, var=v, mean=x.mean(), p05=x.quantile(.05), p95=x.quantile(.95),
                         within_run_share=(e.groupby('run')[v].var(ddof=0).mean() / tot) if tot > 0 else np.nan,
                         ssp_r1_min=r1.min(), ssp_r1_max=r1.max(), ssp370_mem_min=m370.min(), ssp370_mem_max=m370.max()))
sp = pd.DataFrame(rows); sp.to_csv(f'{CACHE}/figW_capped_plan_spread.csv', index=False)
print(sp.round(2).to_string())

# ---- figure: cost of the 10% cap by SSP / member, and vs wind CF ----
groups = [('ssp', s_, 'r1') for s_ in SSPC] + [('245', 'ssp245', m) for m in ['r1', 'r2', 'r3', 'r4', 'r5']] + \
         [('370', 'ssp370', m) for m in ['r1', 'r2', 'r3', 'r4', 'r5']]
pos = list(range(5)) + [x + 6 for x in range(5)] + [x + 12 for x in range(5)]
fig, axs = plt.subplots(2, 2, figsize=(15, 8.6), gridspec_kw={'width_ratios': [2.3, 1]})
fd = []
for i, (co2, title) in enumerate([('CO2cap05', '5% CO$_2$ cap'), ('CO2cap50', '50% CO$_2$ cap')]):
    e = d[d.co2 == co2]
    ax = axs[i][0]
    vals = [e[(e.ssp == ss) & (e.mem == mm)].prem10_pct.values for _, ss, mm in groups]
    bp = ax.boxplot(vals, positions=pos, widths=0.6, patch_artist=True, showfliers=False,
                    medianprops=dict(color='#191919', lw=1.5), whiskerprops=dict(color='#666666'), capprops=dict(color='#666666'))
    for b, (_, ss, _) in zip(bp['boxes'], groups):
        b.set_facecolor(SSPC[ss]); b.set_alpha(0.7); b.set_edgecolor('none')
    for p, v in zip(pos, vals):
        ax.scatter(np.full(len(v), p) + np.random.default_rng(0).uniform(-0.18, 0.18, len(v)), v, s=8, color='#4a4a4a', alpha=0.5, zorder=3)
    ax.set_xticks(pos); ax.set_xticklabels([ss[3:] if k == 'ssp' else mm for k, ss, mm in groups])
    for x in (5, 11): ax.axvline(x, color='#cccccc', lw=1)
    yl = ax.get_ylim()
    for x, t in [(2, 'Five SSPs (r1)'), (8, 'ssp245, members r1–r5'), (14, 'ssp370, members r1–r5')]:
        ax.text(x, yl[1], t, ha='center', va='bottom', fontsize=11, color='#444444')
    ax.set_ylabel(f'Cost of 10% mineral cap (%)\n{title}')
    ax.grid(axis='x', visible=False)
    ax2 = axs[i][1]
    for ss, col in SSPC.items():
        f = e[e.ssp == ss]; ax2.scatter(f.wind_CF, f.prem10_pct, s=14, color=col, alpha=0.7, label=ss.upper())
    rho = spearmanr(e.wind_CF, e.prem10_pct)[0]
    ax2.text(0.03, 0.95, f'Spearman ρ = {rho:.2f}', transform=ax2.transAxes, va='top', fontsize=11)
    ax2.set_xlabel('Annual wind capacity factor' if i == 1 else '')
    fd.append(e[['ssp', 'member', 'year', 'co2', 'prem10_pct', 'wind_CF']])
axs[0][1].legend(loc='lower right', fontsize=9, markerscale=1.5)
axs[0][1].set_title('Against annual wind capacity factor', fontweight='normal')
fig.suptitle('Cost of the 10% mineral cap by scenario, ensemble member and wind capacity factor', fontsize=16, fontweight='bold')
fig.text(0.01, -0.03, 'Cost of 10% cap = system cost increase over the no-mineral-cap plan of the same climate-year. Each dot = one climate-year '
         '(20 per box, 260 per scatter).', fontsize=10, color='#666666')
fig.tight_layout(); fig.savefig(f'{FIG}/figW1_mineral_weather.png'); plt.close(fig)
pd.concat(fd).to_csv(f'{CACHE}/figW1_mineral_weather_data.csv', index=False)
