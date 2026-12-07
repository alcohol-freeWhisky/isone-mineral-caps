#!/usr/bin/env python
"""Soft mineral constraint: how much of the hard 10% mineral cap's cost survives when excess tonnes can be bought?

Inputs : analysis/cache/minsoft_v2_long.csv (prices:
         Li 11k as LCE, graphite 6k) from aggregate_minsoft.py; hard cap10 budgets of the same 10 test years
         (runs/<ssp>/<mem>/<yr>/<co2>__cap10, limit + shadow price, NPV USD/t).
Outputs: analysis/cache/minsoft_summary.csv, minsoft_hard_duals.csv, minsoft_excess_pct.csv
         analysis/figs/figM1_soft_minerals.png (+ _data.csv), figM2_soft_excess.png (+ _data.csv)
"""
import json, os
import numpy as np, pandas as pd, matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
ROOT = os.environ['ISONE_WORK']  # work directory, see config/paths.env.example
CACHE, FIG = f'{ROOT}/analysis/cache', f'{ROOT}/analysis/figs'
plt.rcParams.update({'font.size': 12, 'axes.titlesize': 14, 'axes.labelsize': 12, 'axes.spines.top': False,
                     'axes.spines.right': False, 'axes.grid': True, 'grid.color': '#e6e6e6', 'axes.axisbelow': True,
                     'legend.frameon': False, 'savefig.dpi': 200, 'savefig.bbox': 'tight'})
CO2 = [('CO2cap05', '5% CO$_2$ cap'), ('CO2cap50', '50% CO$_2$ cap')]
REF2 = json.load(open(f'{ROOT}/mineral_caps/ref_prices_2024_v2.json'))


def resdir(c):
    st = json.load(open(f'{c}/run_status.json'))
    r = os.path.join(st.get('output_path', ''), 'results')
    return r if os.path.exists(f'{r}/objective_value.csv') else f'{c}/results_001/results'


frames = []
for ver, f in [('v2', 'minsoft_v2_long.csv')]:     # v1 price set archived 2026-12-04 (v2 - v1 <= 0.094 pp)
    d = pd.read_csv(f'{CACHE}/{f}').assign(version=ver)
    assert d.status.isin(['OPTIMAL']).all(), d.status.value_counts()
    frames.append(d)
d = pd.concat(frames, ignore_index=True)
d['prem_pct'] = 100 * (d.obj_B / d.nocap_obj_B - 1)
d['hard_prem_pct'] = 100 * (d.hard_obj_B / d.nocap_obj_B - 1)
d['share_of_hard'] = d.prem_pct / d.hard_prem_pct

q = lambda p: (lambda x: x.quantile(p))
summ = d.groupby(['version', 'co2', 'mult']).agg(n=('year', 'size'), prem_median=('prem_pct', 'median'),
                                                 prem_p05=('prem_pct', q(0.05)), prem_p95=('prem_pct', q(0.95)),
                                                 hard_prem_median=('hard_prem_pct', 'median'),
                                                 share_of_hard_median=('share_of_hard', 'median'),
                                                 penalty_B_median=('penalty_B', 'median'), nsd_GWh_median=('nsd_GWh', 'median'),
                                                 wind_GW=('wind_GW', 'median'), pv_GW=('pv_GW', 'median'), nuc_GW=('nuc_GW', 'median'),
                                                 lfp_GWh=('lfp_GWh', 'median'), naion_GWh=('naion_GWh', 'median'),
                                                 nmc_GWh=('nmc_GWh', 'median')).reset_index()
summ.to_csv(f'{CACHE}/minsoft_summary.csv', index=False)
print(summ.round(2).to_string())

# hard-cap limits and shadow prices for the same years
yrs = json.load(open(f'{ROOT}/regret/years.json'))
rows = []
for co2, _ in CO2:
    for s, mm, y in yrs:
        b = pd.read_csv(f'{resdir(f"{ROOT}/runs/{s}/{mm}/{y}/{co2}__cap10")}/embodied_commodity_budgets.csv')
        for x in b.itertuples():
            rows.append(dict(co2=co2, year='_'.join([s, mm[:2], str(y)]), commodity=x.commodity, limit_t=x.limit,
                             hard_usage_t=x.usage, shadow_price=x.shadow_price))
hb = pd.DataFrame(rows)
hd = hb.groupby(['co2', 'commodity']).agg(binding_years=('shadow_price', lambda x: int((x > 1).sum())),
                                          shadow_median=('shadow_price', 'median'), shadow_max=('shadow_price', 'max')).reset_index()
hd['ref_price_v2'] = hd.commodity.map(REF2)
hd['median_shadow_over_ref'] = hd.shadow_median / hd.ref_price_v2
hd['max_shadow_over_ref'] = hd.shadow_max / hd.ref_price_v2
hd.to_csv(f'{CACHE}/minsoft_hard_duals.csv', index=False)
print(hd[hd.binding_years > 0].round(1).to_string())

# excess as % of the cap (v2)
v2 = d[d.version == 'v2']
lim = hb.pivot_table(index=['co2', 'year'], columns='commodity', values='limit_t')
rows = []
for x in v2.itertuples():
    for c in lim.columns:
        e = getattr(x, f'{c}_excess_t')
        rows.append(dict(co2=x.co2, mult=x.mult, year=x.year, commodity=c, excess_t=e,
                         excess_pct_of_cap=100 * e / lim.loc[(x.co2, x.year), c]))
ex = pd.DataFrame(rows)
exs = ex.groupby(['co2', 'mult', 'commodity']).agg(excess_t_median=('excess_t', 'median'),
                                                   excess_pct_median=('excess_pct_of_cap', 'median')).reset_index()
exs.to_csv(f'{CACHE}/minsoft_excess_pct.csv', index=False)
print(exs[exs.excess_t_median > 0.01].round(1).to_string())

# ---- figure 1: premium vs penalty multiple ----
X = {1: 1, 10: 2, 100: 3, 'hard': 4}
fig, axs = plt.subplots(1, 2, figsize=(13, 5), sharey=False)
fd = []
for ax, (co2, title) in zip(axs, CO2):
    for ver, col, ls, lab in [('v2', '#f47230', '-', 'Median of 10 test years')]:
        e = d[(d.co2 == co2) & (d.version == ver)]
        med = [e[e.mult == m].prem_pct.median() for m in (1, 10, 100)] + [e.hard_prem_pct.median()]
        ax.plot(list(X.values()), med, color=col, ls=ls, lw=2, marker='o', ms=8, label=lab, zorder=3)
        if ver == 'v2':
            for m in (1, 10, 100):
                ax.scatter(np.full(len(e[e.mult == m]), X[m]) + 0.08, e[e.mult == m].prem_pct, s=22, color=col, alpha=0.45, zorder=2)
            ax.scatter(np.full(len(e[e.mult == 1]), 4) + 0.08, e[e.mult == 1].hard_prem_pct, s=22, color='#191919', alpha=0.45, zorder=2)
        fd.append(e[['co2', 'version', 'mult', 'year', 'prem_pct', 'hard_prem_pct']])
    ax.set_xticks(list(X.values())); ax.set_xticklabels(['1x', '10x', '100x', 'Hard cap'])
    ax.set_xlabel('Price paid for tonnes above the 10% cap (multiple of market price)')
    ax.set_title(title, fontweight='normal'); ax.set_ylim(bottom=0)
axs[0].set_ylabel('Cost increase vs. no mineral cap (%)')
axs[0].legend(loc='upper left', fontsize=10)
fig.suptitle('Cost of the 10% mineral cap when tonnes above the cap can be purchased', fontsize=16, fontweight='bold')
fig.text(0.01, -0.03, 'Line = median of the 10 test years; dots = individual years. Market prices: Li as carbonate 11k, graphite 6k USD/t. '
         'Hard cap = same 10% budgets with no purchase option.', fontsize=10, color='#666666')
fig.tight_layout(); fig.savefig(f'{FIG}/figM1_soft_minerals.png'); plt.close(fig)
pd.concat(fd).to_csv(f'{CACHE}/figM1_soft_minerals_data.csv', index=False)

# ---- figure 2: which minerals are bought above the cap ----
show = ['Nickel', 'Lithium', 'Manganese', 'Silicon', 'Neodymium', 'Dysprosium', 'Titanium']
fig, axs = plt.subplots(1, 2, figsize=(13, 4.8), sharey=True)
fd = []
for ax, (co2, title) in zip(axs, CO2):
    e = exs[(exs.co2 == co2) & exs.commodity.isin(show)].pivot(index='commodity', columns='mult', values='excess_pct_median').reindex(show)
    xx = np.arange(len(show)); w = 0.38
    for k, (m, col) in enumerate([(1, '#f47230'), (10, '#3b8bd9')]):
        ax.bar(xx + (k - 0.5) * w, e[m], width=w - 0.04, color=col, label=f'{m}x market price')
    fd.append(e.assign(co2=co2).reset_index())
    ax.set_xticks(xx); ax.set_xticklabels(show, rotation=30, ha='right')
    ax.set_title(title, fontweight='normal')
axs[0].set_ylabel('Tonnes bought above the cap\n(% of the cap, median year)')
axs[0].legend(loc='upper right', fontsize=10)
fig.suptitle('Which minerals are bought above the 10% cap', fontsize=16, fontweight='bold')
fig.tight_layout(); fig.savefig(f'{FIG}/figM2_soft_excess.png'); plt.close(fig)
pd.concat(fd).to_csv(f'{CACHE}/figM2_soft_excess_data.csv', index=False)
