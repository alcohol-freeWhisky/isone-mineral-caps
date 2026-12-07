#!/usr/bin/env python
"""Out-of-sample cost of the 10% mineral cap (5% CO2 cap): each planning year solved with and without the cap,
capacity fixed and dispatched in the other test years (SAA plans on all 10).

Input : analysis/cache/figR_metrics.csv (from analyze_regret.py; stratum-weighted expectations)
Output: analysis/cache/figR5_mineral_oos_data.csv, analysis/figs/figR5_mineral_oos.png
"""
import os
import numpy as np, pandas as pd, matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
ROOT = os.environ['ISONE_WORK']  # work directory, see config/paths.env.example
CACHE, FIG = f'{ROOT}/analysis/cache', f'{ROOT}/analysis/figs'
plt.rcParams.update({'font.size': 12, 'axes.titlesize': 14, 'axes.labelsize': 12, 'axes.spines.top': False,
                     'axes.spines.right': False, 'axes.grid': True, 'grid.color': '#e6e6e6', 'axes.axisbelow': True,
                     'legend.frameon': False, 'savefig.dpi': 200, 'savefig.bbox': 'tight'})
m = pd.read_csv(f'{CACHE}/figR_metrics.csv')
m = m[m.cell.isin(['CO2cap05__nocap', 'CO2cap05__cap10'])]
rows = []
for v in ['hard', 'soft']:
    w = m[m.variant == v].pivot_table(index='plan', columns='cell', values=['exp_cost', 'worst_cost', 'exp_pf'])
    for p in w.index:
        rows.append(dict(variant=v, plan=p, cost_nocap=w.loc[p, ('exp_cost', 'CO2cap05__nocap')],
                         cost_cap10=w.loc[p, ('exp_cost', 'CO2cap05__cap10')],
                         worst_nocap=w.loc[p, ('worst_cost', 'CO2cap05__nocap')],
                         worst_cap10=w.loc[p, ('worst_cost', 'CO2cap05__cap10')],
                         pf_nocap=w.loc[p, ('exp_pf', 'CO2cap05__nocap')], pf_cap10=w.loc[p, ('exp_pf', 'CO2cap05__cap10')]))
d = pd.DataFrame(rows)
d['cap_cost_pct'] = 100 * (d.cost_cap10 / d.cost_nocap - 1)
d.to_csv(f'{CACHE}/figR5_mineral_oos_data.csv', index=False)

def lab(p):
    if p == 'SAA_K5': return 'Multi-year plan (5 years)'
    if p == 'SAA_K5tail': return 'Multi-year plan (4 years + costliest)'
    s, r, y = p.split('_'); return f'{s} {r} {y}'

order = d[d.variant == 'hard'].sort_values('cost_nocap', ascending=False).plan.tolist()
order = [p for p in order if not p.startswith('SAA')] + ['SAA_K5tail', 'SAA_K5']
fig, axs = plt.subplots(1, 2, figsize=(14, 6.2), sharey=True, gridspec_kw={'width_ratios': [1.5, 1]})
for ax, (v, title) in zip(axs, [('hard', 'Hard annual CO$_2$ cap'), ('soft', 'Soft CO$_2$ cap (2,500 USD/t)')]):
    e = d[d.variant == v].set_index('plan').loc[order]
    y = np.arange(len(order))
    ax.hlines(y, e.cost_nocap, e.cost_cap10, color='#b0b0b0', lw=2, zorder=1)
    ax.scatter(e.cost_nocap, y, s=60, color='#4a4a4a', label='No mineral cap', zorder=3)
    ax.scatter(e.cost_cap10, y, s=60, color='#f47230', label='10% mineral cap', zorder=3)
    ax.axvline(e.loc['SAA_K5', 'pf_nocap'], color='#4a4a4a', ls='--', lw=1)
    ax.axvline(e.loc['SAA_K5', 'pf_cap10'], color='#f47230', ls='--', lw=1)
    ax.axhline(len(order) - 2.5, color='#cccccc', lw=0.8)
    ax.set_title(title, fontweight='normal')
axs[0].set_yticks(np.arange(len(order))); axs[0].set_yticklabels([lab(p) for p in order])
axs[0].set_ylabel('Plan built for')
axs[0].legend(loc='upper right', fontsize=11)
fig.supxlabel('Expected out-of-sample cost (billion USD, 25-yr NPV)', fontsize=12, y=0.04)
fig.suptitle('Expected out-of-sample cost with and without the 10% mineral cap (5% CO$_2$ cap)', fontsize=16, fontweight='bold')
fig.text(0.01, -0.03, 'Dashed lines = expected perfect-foresight cost (no cap 168.4, 10% cap 185.9; +10.4%). Single-year plans scored on the 9 other '
         'test years, multi-year plans on all 10; stratum-weighted.\nHard cap: shortfall shed at 10,000 USD/MWh.', fontsize=10, color='#666666')
fig.tight_layout(); fig.savefig(f'{FIG}/figR5_mineral_oos.png'); plt.close(fig)
print(d.round(2).to_string())
