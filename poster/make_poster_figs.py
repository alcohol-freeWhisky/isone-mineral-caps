#!/usr/bin/env python
"""Poster figures for the 24 x 32 in poster. Each PNG is drawn at its placed size (W x H inches, 300 dpi) so the font
sizes are true print points. Inputs are existing caches only (no new model runs):
  analysis/cache/fig1_capacity_mix_data.csv, figV_metrics_per_year.csv, minsoft_summary.csv, figR_metrics.csv,
  figR5_mineral_oos_data.csv, and the per-run workbook analysis/isone_plot_data.xlsx
Outputs: poster/img/ (next to this script): r{1..4}_*.png and the plotted numbers in poster/img/r{1..4}_*_data.csv
"""
import os
import numpy as np, pandas as pd, matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib import font_manager as fm
from scipy.stats import spearmanr

ROOT = os.environ['ISONE_WORK']  # work directory, see config/paths.env.example
C, OUT = f'{ROOT}/analysis/cache', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'img')
os.makedirs(OUT, exist_ok=True)
FONTS = os.environ.get('POSTER_FONT_DIR', '')   # folder with Liberation Sans, if not installed system-wide
for f in ('LiberationSans-Regular.ttf', 'LiberationSans-Bold.ttf'):   # metric clone of Arial, the poster font
    if FONTS and os.path.exists(f'{FONTS}/{f}'):
        fm.fontManager.addfont(f'{FONTS}/{f}')
plt.rcParams.update({'font.family': 'Liberation Sans', 'font.size': 18, 'axes.titlesize': 19, 'axes.labelsize': 18,
                     'xtick.labelsize': 17, 'ytick.labelsize': 17, 'legend.fontsize': 17,
                     'axes.spines.top': False, 'axes.spines.right': False, 'axes.grid': True,
                     'grid.color': '#E3E6EA', 'axes.axisbelow': True, 'legend.frameon': False,
                     'axes.edgecolor': '#5B6670', 'xtick.color': '#33404A', 'ytick.color': '#33404A',
                     'axes.labelcolor': '#1F2A33', 'text.color': '#1F2A33', 'axes.titleweight': 'normal',
                     'mathtext.default': 'regular'})
INK, MUTED = '#1F2A33', '#5B6670'
NOCAP, CAP30, CAP10 = '#8C99A6', '#E3A16F', '#B8551F'
W, H = 10.3, 2.55


def save(fig, name, data):
    fig.savefig(f'{OUT}/{name}.png', dpi=300, facecolor='white')
    plt.close(fig)
    data.to_csv(f'{OUT}/{name}_data.csv', index=False)


# ---------- R1: new capacity under the 5% CO2 cap, mean of 260 climate-years ----------
f1 = pd.read_csv(f'{C}/fig1_capacity_mix_data.csv').set_index(['co2', 'mineral']).loc['CO2cap05']
rows = [('Onshore wind', 'onshore_wind_new_MW'), ('Solar PV', 'utility_pv_new_MW'),
        ('Gas with carbon capture', 'ngcc_ccs_new_MW'), ('Nuclear', 'nuclear_new_MW')]
caps = [('nocap', NOCAP, 'No mineral cap'), ('cap30', CAP30, '30% cap'), ('cap10', CAP10, '10% cap')]
fig, (a, b) = plt.subplots(1, 2, figsize=(W, H), gridspec_kw={'width_ratios': [2.5, 1.1]})
y = np.arange(len(rows))[::-1]; h = 0.27
d1 = []
for k, (mi, col, lab) in enumerate(caps):
    v = [f1.loc[mi, c] / 1e3 for _, c in rows]
    a.barh(y + (1 - k) * h, v, height=h, color=col, label=lab)
    bv = f1.loc[mi, 'bess_MWh'] / 1e3
    b.bar(k, bv, color=col, width=0.72)
    b.text(k, bv + 2, f'{bv:.0f}' if bv >= 10 else f'{bv:.1f}', ha='center', va='bottom', fontsize=17)
    d1 += [dict(mineral=mi, tech=t, value=x, unit='GW') for (t, _), x in zip(rows, v)]
    d1.append(dict(mineral=mi, tech='Battery energy', value=bv, unit='GWh'))
a.set_yticks(y); a.set_yticklabels([r for r, _ in rows]); a.set_xlabel('New capacity (GW)')
a.grid(axis='y', visible=False)
a.legend(loc='lower center', bbox_to_anchor=(0.40, 1.0), ncol=3, handlelength=1.0, columnspacing=1.0, borderaxespad=0.2)
b.set_xticks([0, 1, 2]); b.set_xticklabels(['None', '30%', '10%'], fontsize=16); b.set_xlabel('Mineral cap')
b.set_ylabel('Batteries (GWh)'); b.set_ylim(0, 84); b.grid(axis='x', visible=False)
fig.tight_layout(w_pad=2.0)
save(fig, 'r1_capacity', pd.DataFrame(d1))

# ---------- R2: cost of the cap by CO2 cap; cost when tonnes above the cap can be bought ----------
v = pd.read_csv(f'{C}/figV_metrics_per_year.csv')
m10 = v.groupby('co2').prem10_pct.mean(); m30 = v.groupby('co2').prem30_pct.mean()
s = pd.read_csv(f'{C}/minsoft_summary.csv')
fig, (a, b) = plt.subplots(1, 2, figsize=(W, H), gridspec_kw={'width_ratios': [1, 1.2]})
co2 = [('noCO2cap', 'None'), ('CO2cap50', '50%'), ('CO2cap05', '95%')]
x = np.arange(3); w = 0.36
a.bar(x - w / 2, [m30[c] for c, _ in co2], width=w, color=CAP30, label='30% mineral cap')
a.bar(x + w / 2, [m10[c] for c, _ in co2], width=w, color=CAP10, label='10% mineral cap')
for i, (c, _) in enumerate(co2):
    a.text(i + w / 2, m10[c] + 0.3, f'{m10[c]:.1f}%', ha='center', va='bottom', fontsize=17)
a.set_xticks(x); a.set_xticklabels([l for _, l in co2]); a.set_xlabel('CO$_2$ cut from uncapped emissions')
a.set_ylabel('Cost of\nthe cap (%)', linespacing=0.95); a.set_ylim(0, 20); a.set_yticks([0, 5, 10]); a.grid(axis='x', visible=False)
a.legend(loc='upper left', fontsize=15, handlelength=1.0, borderaxespad=0.1, labelspacing=0.3)
labs = ['Market\nprice', '10×', '100×', 'Not\nallowed']
d2 = [dict(panel='by CO2 cap, mean of 260 years', co2=c, case=f'{lim} cap', cost_pct=m[c])
      for c, _ in co2 for lim, m in (('30%', m30), ('10%', m10))]
for cc, col, ls, lab in [('CO2cap50', CAP10, '--', '50% CO$_2$ cut'), ('CO2cap05', CAP10, '-', '95% CO$_2$ cut')]:
    e = s[s.co2 == cc].set_index('mult')
    vals = [e.loc[1, 'prem_median'], e.loc[10, 'prem_median'], e.loc[100, 'prem_median'], e.loc[1, 'hard_prem_median']]
    b.plot(range(4), vals, marker='o', ms=9, lw=3, ls=ls, color=col, mfc=col if ls == '-' else 'white', mew=2.5, label=lab)
    d2 += [dict(panel='buying above the 10% cap, median of 10 test years', co2=cc, case=l.replace('\n', ' '), cost_pct=q)
           for l, q in zip(labs, vals)]
    if cc == 'CO2cap05':
        b.annotate(f'{vals[0]:.1f}%', (0, vals[0]), xytext=(-12, 4), textcoords='offset points', fontsize=17, ha='right')
        b.annotate(f'{vals[3]:.1f}%', (3, vals[3]), xytext=(-8, 8), textcoords='offset points', fontsize=17, ha='right')
b.set_xticks(range(4)); b.set_xticklabels(labs); b.set_xlim(-0.7, 3.35); b.set_ylim(0, 20); b.set_yticks([0, 5, 10]); b.set_yticklabels([])
b.set_xlabel('Price of tonnes above the 10% cap'); b.legend(loc='upper left', fontsize=15, handlelength=2.2, borderaxespad=0.1, labelspacing=0.3)
fig.tight_layout(w_pad=1.2)
save(fig, 'r2_co2_and_purchase', pd.DataFrame(d2))

# ---------- R3: weather. Cost of the 10% cap under the 5% CO2 cap, 260 climate-years ----------
e = v[v.co2 == 'CO2cap05'].copy(); e['mem'] = e.member.str[:2]
SSPN = {'ssp119': 'SSP\n1-1.9', 'ssp126': 'SSP\n1-2.6', 'ssp245': 'SSP\n2-4.5', 'ssp370': 'SSP\n3-7.0', 'ssp585': 'SSP\n5-8.5'}
groups = [(SSPN[k], e[(e.ssp == k) & (e.mem == 'r1')].prem10_pct.values) for k in SSPN]
groups += [(m[1], e[(e.ssp == 'ssp370') & (e.mem == m)].prem10_pct.values) for m in ['r1', 'r2', 'r3', 'r4', 'r5']]
fig, (a, b) = plt.subplots(1, 2, figsize=(W, H), gridspec_kw={'width_ratios': [2.6, 1]})
pos = [0, 1, 2, 3, 4, 6, 7, 8, 9, 10]
bp = a.boxplot([g for _, g in groups], positions=pos, widths=0.66, patch_artist=True, showfliers=False,
               medianprops=dict(color=INK, lw=2.2), whiskerprops=dict(color=MUTED, lw=1.6), capprops=dict(color=MUTED, lw=1.6))
for i, box in enumerate(bp['boxes']):
    box.set_facecolor(CAP10); box.set_alpha(0.85); box.set_edgecolor('none')
rng = np.random.default_rng(0)
for p, (_, g) in zip(pos, groups):
    a.scatter(p + rng.uniform(-0.17, 0.17, len(g)), g, s=12, color=INK, alpha=0.5, zorder=3)
a.set_xticks(pos); a.set_xticklabels([l if '\n' in l else f'Run\n{l}' for l, _ in groups], fontsize=14, linespacing=0.95)
a.set_ylim(3, 20); a.set_yticks([5, 10, 15]); a.set_ylabel('Cost of\nthe cap (%)', linespacing=0.95); a.axvline(5, color='#C9CED3', lw=1.3)
a.grid(axis='x', visible=False)
a.text(2, 19.8, 'Five scenarios, run 1', ha='center', va='top', fontsize=17)
a.text(8, 19.8, 'Five runs of SSP3-7.0', ha='center', va='top', fontsize=17)
b.scatter(e.wind_CF, e.prem10_pct, s=12, color=CAP10, alpha=0.6)
rho = spearmanr(e.wind_CF, e.prem10_pct)[0]
b.set_ylim(3, 20); b.set_yticks([5, 10, 15]); b.set_yticklabels([]); b.set_xlabel('Wind capacity factor')
b.set_title(f'Rank correlation {rho:.2f}', fontsize=18, pad=4)
fig.tight_layout(w_pad=1.2)
save(fig, 'r3_weather', e[['ssp', 'member', 'year', 'prem10_pct', 'wind_CF']].assign(spearman_rho=rho))

# ---------- R4: out of sample, 95% CO2 cut. Change from the 10% cap, paired plans (same planning year) ----------
o = pd.read_excel(f'{ROOT}/analysis/isone_plot_data.xlsx', sheet_name='oos_runs')
o = o[(o.co2_cap == '5%') & (o.plan_type == 'single-year') & (~o.plan_is_test_year)]
def agg(g):
    w = g.test_weight / g.test_weight.sum()
    return pd.Series(dict(exp=(g.oos_cost_B * w).sum(), worst=g.oos_cost_B.max()))
pp = o.groupby(['co2_rule', 'voll_usd_per_MWh', 'mineral_cap', 'plan']).apply(agg, include_groups=False).unstack('mineral_cap')
chg = pd.DataFrame({'exp': 100 * (pp[('exp', '10%')] / pp[('exp', 'none')] - 1),
                    'worst': 100 * (pp[('worst', '10%')] / pp[('worst', 'none')] - 1)}).reset_index()
k5 = pd.read_csv(f'{C}/figR5_mineral_oos_data.csv')
k5 = k5[(k5.plan == 'SAA_K5') & (k5.variant == 'hard')].iloc[0]
planned = 100 * (k5.pf_cap10 / k5.pf_nocap - 1)                  # weather known: perfect-foresight cost, same 10 test years
ty = pd.read_excel(f'{ROOT}/analysis/isone_plot_data.xlsx', sheet_name='test_years')
pc, pn = ty['perfect_foresight_cost_B_co2_5%_mineral_10%'], ty['perfect_foresight_cost_B_co2_5%_mineral_none']
plan_exp = 100 * ((ty.weight * pc).sum() / (ty.weight * pn).sum() - 1)      # weather known, weighted over the 10 test years
plan_worst = 100 * (pc.max() / pn.max() - 1)
assert abs(plan_exp - planned) < 1e-3, (plan_exp, planned)   # workbook values are rounded to 1e-5 B$
items = [('Weather known (planned)', None, None), ('CO$_2$ fee \\$2,500/t', 'overshoot fee 2,500 USD/t', 10000),
         ('CO$_2$ limit, outage \\$2,000/MWh', 'strict cap', 2000), ('CO$_2$ limit, outage \\$10,000/MWh', 'strict cap', 10000),
         ('CO$_2$ limit, outage \\$50,000/MWh', 'strict cap', 50000)]
fig, axs = plt.subplots(1, 2, figsize=(W, H), sharey=True, gridspec_kw={'width_ratios': [1, 1]})
yy = np.arange(len(items))[::-1]
d4 = []
clean = lambda l: l.replace('$_2$', '2').replace('\\', '')
for ax, col, title in [(axs[0], 'exp', 'Expected cost'), (axs[1], 'worst', 'Worst-year cost')]:
    for yi, (lab, rule, voll) in zip(yy, items):
        if rule is None:
            med = plan_exp if col == 'exp' else plan_worst; lo = hi = np.nan; nlow = np.nan; n = np.nan
            ax.barh(yi, med, color='white', edgecolor=CAP10, linewidth=2.2, height=0.6)
        else:
            v = chg[(chg.co2_rule == rule) & (chg.voll_usd_per_MWh == voll)][col]
            med, lo, hi, nlow, n = v.median(), v.min(), v.max(), int((v < 0).sum()), len(v)
            ax.barh(yi, med, color=CAP10, height=0.6)
            ax.plot([lo, hi], [yi, yi], color=INK, lw=1.6)
            for xx in (lo, hi):
                ax.plot([xx, xx], [yi - 0.14, yi + 0.14], color=INK, lw=1.6)
        ax.text(25, yi, f"{med:+.0f}%".replace('-', '\u2212'), va='center', ha='left', fontsize=15)
        d4.append(dict(panel=title, case=clean(lab), median_pct=med, min_pct=lo, max_pct=hi, plans_lower_with_cap=nlow, n=n))
    ax.axvline(0, color=INK, lw=1.2); ax.axhline(yy[0] - 0.5, color='#C9CED3', lw=1.2)
    ax.set_xlim(-72, 40); ax.set_xticks([-60, -40, -20, 0, 20])
    ax.set_title(title, fontsize=18, pad=4); ax.grid(axis='y', visible=False)
    ax.set_xlabel('Change with the 10% cap (%)')
axs[0].set_yticks(yy); axs[0].set_yticklabels([l for l, _, _ in items], fontsize=15)
axs[0].set_ylim(-0.6, len(items) - 0.4)
fig.tight_layout(w_pad=1.0)
save(fig, 'r4_out_of_sample', pd.DataFrame(d4))

for n in ['r1_capacity', 'r2_co2_and_purchase', 'r4_out_of_sample']:
    print('==', n); print(pd.read_csv(f'{OUT}/{n}_data.csv').round(2).to_string(index=False))
print('== r3: rho', round(rho, 3), 'range', round(e.prem10_pct.min(), 1), round(e.prem10_pct.max(), 1))
