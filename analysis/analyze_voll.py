#!/usr/bin/env python
"""VOLL sensitivity of the out-of-sample (fixed-capacity) results.

Plans for the 10 test years are re-optimised at VOLL = 2000 and 50000 USD/MWh (baseline 10000) and every plan is
dispatched on all 10 test years at the SAME VOLL (hard annual CO2 cap). Regret = OOS total cost - perfect-foresight
cost of the test year at that VOLL. Deterministic plans are scored on the 9 other years (diagonal dropped); expected values use the stratum
weights of analyze_regret.py (analysis/cache/figR_test_weights.csv), renormalised over those 9 years.
NOTE: under a hard annual CO2 cap with fixed capacity, shedding load is also the only way to stay under the cap, so
VOLL doubles as the implicit CO2 compliance price in the OOS runs.

Inputs : regret/voll_oos_long.csv (aggregate_regret.py tasks_voll_oos.txt), regret/regret_saa_long.csv (VOLL 10000)
Outputs: analysis/cache/voll_metrics.csv, voll_rank_stability.csv, voll_plan_mix.csv, voll_mineral_fragility.csv,
         analysis/figs/figVL1_regret_vs_voll.png (+ _data.csv), figVL2_rank_stability.png (+ _data.csv)
"""
import json, os
import numpy as np, pandas as pd, matplotlib
from scipy import stats
matplotlib.use('Agg')
import matplotlib.pyplot as plt
ROOT = os.environ['ISONE_WORK']  # work directory, see config/paths.env.example
CACHE, FIG = f'{ROOT}/analysis/cache', f'{ROOT}/analysis/figs'
plt.rcParams.update({'font.size': 12, 'axes.titlesize': 14, 'axes.labelsize': 12, 'axes.spines.top': False,
                     'axes.spines.right': False, 'axes.grid': True, 'grid.color': '#e6e6e6', 'axes.axisbelow': True,
                     'legend.frameon': False, 'savefig.dpi': 200, 'savefig.bbox': 'tight'})
CELLS = [('CO2cap05__nocap', '5% CO$_2$, no mineral cap'), ('CO2cap05__cap10', '5% CO$_2$, 10% mineral cap'),
         ('CO2cap50__cap10', '50% CO$_2$, 10% mineral cap')]
VOLLS = [2000, 10000, 50000]
COL = {2000: '#3b8bd9', 10000: '#8c8c8c', 50000: '#f47230'}

base = pd.read_csv(f'{ROOT}/regret/regret_saa_long.csv').assign(voll=10000)
base = base[~base.plan.str.startswith(('SAA', 'ROB'))]
v = pd.read_csv(f'{ROOT}/regret/voll_oos_long.csv')
d = pd.concat([base, v], ignore_index=True)
d = d[d.co2 == 'hard']
diag = d[d.plan == d.test]
print('diagonal |total_oos/pf-1| max by voll:', diag.assign(r=(diag.total_oos / diag.pf - 1).abs()).groupby('voll').r.max().to_dict())
d = d[d.plan != d.test].copy()
n_expect = 3 * 10 * 9
print('off-diagonal rows per VOLL (expect %d):' % n_expect, d.groupby('voll').size().to_dict())
# NSD part of regret: NPV cost per MWh shed is constant within a VOLL -> price the PF shedding with it
unit = d[d.nsd_MWh > 1].assign(u=lambda x: x.nsd_cost / x.nsd_MWh).groupby('voll').u.median()
d['nsd_regret'] = d.nsd_cost - d.pf_nsd_MWh * d.voll.map(unit)
# same test-year weights as analyze_regret.py (each test year = its stratum of the 260 climate-years),
# renormalised over the 9 off-diagonal test years of each plan
W = pd.read_csv(f'{CACHE}/figR_test_weights.csv', index_col=0).weight
d['w'] = d.test.map(W)
assert d.w.notna().all()
d['w'] = d.w / d.groupby(['voll', 'cell', 'plan']).w.transform('sum')
pfw = d.drop_duplicates(['voll', 'cell', 'test']).assign(x=lambda x: x.pf * x.test.map(W)).groupby(['voll', 'cell']).x.sum()
d['pf_mean'] = [pfw[(a, b)] for a, b in zip(d.voll, d.cell)]
for c in ['regret', 'total_oos', 'nsd_MWh', 'nsd_regret']:
    d[f'w_{c}'] = d.w * d[c]

g = d.groupby(['voll', 'cell', 'plan'])
m = pd.DataFrame(dict(n=g.size(), exp_regret_B=g.w_regret.sum() / 1e9, worst_regret_B=g.regret.max() / 1e9,
                      exp_cost_B=g.w_total_oos.sum() / 1e9, worst_cost_B=g.total_oos.max() / 1e9,
                      exp_regret_pct=100 * g.w_regret.sum() / g.pf_mean.first(),
                      worst_regret_pct=100 * g.regret.max() / g.pf_mean.first(),
                      nsd_GWh=g.w_nsd_MWh.sum() / 1e3, nsd_share_of_regret=g.w_nsd_regret.sum() / g.w_regret.sum(),
                      pf_mean_B=g.pf_mean.first() / 1e9, near_opt=g.near_optimal.sum())).reset_index()
m.to_csv(f'{CACHE}/voll_metrics.csv', index=False)
summ = m.groupby(['cell', 'voll']).agg(plans=('plan', 'size'), pf_mean_B=('pf_mean_B', 'first'),
                                        exp_regret_pct_median=('exp_regret_pct', 'median'),
                                        worst_regret_pct_median=('worst_regret_pct', 'median'),
                                        worst_regret_pct_max=('worst_regret_pct', 'max'),
                                        nsd_GWh_median=('nsd_GWh', 'median'), nsd_share_median=('nsd_share_of_regret', 'median'))
print(summ.round(2).to_string())

# ---- rank stability of plans (which training year is good) across VOLL ----
rows = []
for cell, _ in CELLS:
    p = m[m.cell == cell].pivot(index='plan', columns='voll')
    for met in ['exp_regret_B', 'worst_regret_B']:
        for a, b in [(10000, 2000), (10000, 50000), (2000, 50000)]:
            x = p[met][[a, b]].dropna()
            rho, pv = stats.spearmanr(x[a], x[b])
            rows.append(dict(cell=cell, metric=met, voll_a=a, voll_b=b, n=len(x), spearman=rho, p=pv,
                             best_a=x[a].idxmin(), best_b=x[b].idxmin(), worst_a=x[a].idxmax(), worst_b=x[b].idxmax()))
rk = pd.DataFrame(rows)
rk.to_csv(f'{CACHE}/voll_rank_stability.csv', index=False)
print(rk.round(3).to_string())

# ---- plan mix vs VOLL ----
yrs = {f'{s}_{mm[:2]}_{y}': (s, mm, y) for s, mm, y in json.load(open(f'{ROOT}/regret/years.json'))}


def resdir(c):
    st = json.load(open(f'{c}/run_status.json'))
    r = os.path.join(st.get('output_path', ''), 'results')
    return r if os.path.exists(f'{r}/objective_value.csv') else f'{c}/results_001/results'


def mix(r):
    c = pd.read_csv(f'{r}/capacity.csv'); c = c[c.variable == 'capacity']
    e, s = c[~c.component_type.str.startswith('Storage')], c[c.component_type.str.startswith('Storage')]
    gsum = lambda k: e[e.resource_id.str.contains(k)].value.sum() / 1e3
    return dict(wind_GW=gsum('landbasedwind'), pv_GW=gsum('utilitypv'), gas_cc_GW=gsum('combined_cycle_hframe_moderate'),
                ccs_GW=gsum('hframe_95_ccs'), nuc_GW=gsum('nuclear_nuclear__large'), bess_GWh=s.value.sum() / 1e3,
                pf_nsd_GWh=pd.read_csv(f'{r}/non_served_demand.csv').value.sum() / 1e3)


rows = []
for cell, _ in CELLS:
    for lab, (s, mm, y) in yrs.items():
        for V in VOLLS:
            c = f'{ROOT}/runs/{s}/{mm}/{y}/{cell}' if V == 10000 else f'{ROOT}/voll/v{V}/plan/{cell}/{lab}'
            try:
                rows.append(dict(cell=cell, plan=lab, voll=V, **mix(resdir(c))))
            except Exception as ex:
                print('mix fail', c, repr(ex)[:80])
pm = pd.DataFrame(rows)
pm.to_csv(f'{CACHE}/voll_plan_mix.csv', index=False)
print(pm.groupby(['cell', 'voll']).median(numeric_only=True).round(2).to_string())

# ---- mineral-cap fragility at each VOLL (5% CO2, paired by planning year) ----
rows = []
for V in VOLLS:
    q = m[(m.voll == V) & m.cell.isin(['CO2cap05__nocap', 'CO2cap05__cap10'])].pivot(index='plan', columns='cell')
    for met in ['exp_cost_B', 'worst_cost_B']:
        x = q[met].dropna()
        a, b = x['CO2cap05__nocap'], x['CO2cap05__cap10']
        rel = 100 * (b / a - 1)
        rows.append(dict(voll=V, metric=met, n=len(x), cap10_lower_in=int((b < a).sum()), median_diff_pct=rel.median(),
                         min_diff_pct=rel.min(), max_diff_pct=rel.max(), wilcoxon_p=stats.wilcoxon(a, b).pvalue))
mf = pd.DataFrame(rows)
mf.to_csv(f'{CACHE}/voll_mineral_fragility.csv', index=False)
print(mf.round(3).to_string())

# ---- figures ----
fig, axs = plt.subplots(2, 3, figsize=(15, 8.5), sharex=True)
fd = []
for j, (cell, title) in enumerate(CELLS):
    for i, (met, ylab) in enumerate([('exp_regret_pct', 'Expected regret (% of PF cost)'),
                                     ('nsd_GWh', 'Unserved energy out of sample\n(GWh per year, weighted mean)')]):
        ax = axs[i, j]
        p = m[m.cell == cell].pivot(index='plan', columns='voll', values=met)
        for plan, row in p.iterrows():
            ax.plot(VOLLS, row[VOLLS].values, color='#c8c8c8', lw=1, zorder=1)
        med = p[VOLLS].median()
        ax.plot(VOLLS, med.values, color='#191919', lw=2, marker='o', ms=8, zorder=3, label='Median of 10 plans')
        for V in VOLLS:
            ax.scatter([V] * len(p), p[V], s=40, color=COL[V], edgecolor='white', lw=1, zorder=2)
        fd.append(p.assign(cell=cell, metric=met).reset_index())
        ax.set_xscale('log'); ax.set_xticks(VOLLS); ax.set_xticklabels(['2k', '10k', '50k']); ax.minorticks_off()
        ax.set_yscale('log')
        if i == 0: ax.set_title(title, fontweight='normal')
        if j == 0: ax.set_ylabel(ylab)
        if i == 1: ax.set_xlabel('VOLL (USD/MWh), plan and dispatch')
axs[0, 0].legend(loc='upper left', fontsize=10)
fig.suptitle('Out-of-sample regret of single-year plans vs. value of lost load', fontsize=16, fontweight='bold')
fig.text(0.01, -0.02, 'Grey lines = the 10 single-year plans (each scored on the 9 other test years, hard annual CO$_2$ cap); '
         'regret relative to the perfect-foresight cost at the same VOLL. Log scales.', fontsize=10, color='#666666')
fig.tight_layout(); fig.savefig(f'{FIG}/figVL1_regret_vs_voll.png'); plt.close(fig)
pd.concat(fd).to_csv(f'{CACHE}/figVL1_regret_vs_voll_data.csv', index=False)

fig, axs = plt.subplots(1, 3, figsize=(15, 4.8))
fd = []
for ax, (cell, title) in zip(axs, CELLS):
    p = m[m.cell == cell].pivot(index='plan', columns='voll', values='exp_regret_B')
    lo, hi = p.min().min() * 0.8, p.max().max() * 1.25
    ax.plot([lo, hi], [lo, hi], color='#bbbbbb', lw=1, ls='--', zorder=1)
    for V in (2000, 50000):
        r_ = rk[(rk.cell == cell) & (rk.metric == 'exp_regret_B') & (rk.voll_a == 10000) & (rk.voll_b == V)].spearman.iloc[0]
        ax.scatter(p[10000], p[V], s=60, color=COL[V], edgecolor='white', lw=1.5, zorder=3,
                   label=f'VOLL {V // 1000}k (Spearman {r_:.2f})')
    fd.append(p.assign(cell=cell).reset_index())
    ax.set_xscale('log'); ax.set_yscale('log'); ax.set_xlim(lo, hi); ax.set_ylim(lo, hi)
    ax.set_title(title, fontweight='normal'); ax.set_xlabel('Expected regret at VOLL 10k (billion USD)')
    ax.legend(loc='upper left', fontsize=10)
axs[0].set_ylabel('Expected regret at other VOLL (billion USD)')
fig.suptitle('Do the same training years stay good or bad when VOLL changes?', fontsize=16, fontweight='bold')
fig.tight_layout(); fig.savefig(f'{FIG}/figVL2_rank_stability.png'); plt.close(fig)
pd.concat(fd).to_csv(f'{CACHE}/figVL2_rank_stability_data.csv', index=False)
