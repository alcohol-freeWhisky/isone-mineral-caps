#!/usr/bin/env python
"""Analysis figures for the ISO-NE climate x mineral x CO2 deterministic baseline.
Inputs: summary/case_summary.csv, analysis/cache/*.csv. Every figure also writes the
numbers it plots to analysis/cache/fig*_data.csv."""
import os
import numpy as np, pandas as pd, matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
ROOT = os.environ['ISONE_WORK']  # work directory, see config/paths.env.example
FIG, CACHE = f'{ROOT}/analysis/figs', f'{ROOT}/analysis/cache'
plt.rcParams.update({'font.size': 12, 'axes.titlesize': 16, 'axes.titleweight': 'bold',
                     'axes.labelsize': 13, 'axes.spines.top': False, 'axes.spines.right': False,
                     'axes.grid': True, 'grid.color': '#e6e6e6', 'axes.axisbelow': True,
                     'legend.frameon': False, 'savefig.dpi': 200, 'savefig.bbox': 'tight'})
CAT = ['#257de0', '#f47230', '#00b894', '#f2a600', '#ee7fac', '#008a17', '#6a4ce2', '#8c8c8c']
CO2 = ['noCO2cap', 'CO2cap50', 'CO2cap05']; CO2L = {'noCO2cap': 'No CO$_2$ cap', 'CO2cap50': '50% CO$_2$ cap', 'CO2cap05': '5% CO$_2$ cap'}
MIN = ['nocap', 'cap30', 'cap10']; MINL = {'nocap': 'No mineral cap', 'cap30': 'Cap 30%', 'cap10': 'Cap 10%'}
MINC = {'nocap': '#8c8c8c', 'cap30': '#257de0', 'cap10': '#f47230'}
SSPC = {'ssp119': '#00b894', 'ssp126': '#257de0', 'ssp245': '#6a4ce2', 'ssp370': '#f2a600', 'ssp585': '#f47230'}

s = pd.read_csv(f'{ROOT}/summary/case_summary.csv')
s['bess_MW'] = s.bess_lfp_MW + s.bess_naion_MW + s.bess_nmc_MW
s['bess_MWh'] = s.bess_lfp_MWh + s.bess_naion_MWh + s.bess_nmc_MWh
s['obj_B'] = s.objective / 1e9
s['clim'] = s.ssp + ' ' + s.member.str[:2]
ext = pd.read_csv(f'{CACHE}/case_extra.csv')
rng = np.random.default_rng(0)
K = ['ssp', 'member', 'year', 'co2', 'mineral']
s = s.merge(ext, on=K)

def save(fig, name, data):
    data.to_csv(f'{CACHE}/{name}_data.csv', index=False)
    fig.savefig(f'{FIG}/{name}.png'); plt.close(fig)

# ---- Fig 1: least-cost new-build mix (mean over 260 climate-years) ----
tech = [('onshore_wind_new_MW', 'Onshore wind'), ('utility_pv_new_MW', 'Utility PV'),
        ('ngcc_new_MW', 'NGCC'), ('ngcc_ccs_new_MW', 'NGCC + CCS'), ('ngct_new_MW', 'Gas CT'),
        ('nuclear_new_MW', 'Nuclear'), ('bess_MW', 'Battery (power)')]
m = s.groupby(['co2', 'mineral'])[[t for t, _ in tech] + ['bess_MWh']].mean().reset_index()
fig, axs = plt.subplots(1, 2, figsize=(14, 5.2), gridspec_kw={'width_ratios': [3, 1.4]})
x, labels = [], []
for i, c in enumerate(CO2):
    for j, mi in enumerate(MIN):
        x.append(i * 3.6 + j); labels.append(MINL[mi].replace('No mineral cap', 'No cap'))
order = [(c, mi) for c in CO2 for mi in MIN]
mm = m.set_index(['co2', 'mineral']).loc[order]
bot = np.zeros(len(order))
for k, (t, lab) in enumerate(tech):
    v = mm[t].values / 1e3
    axs[0].bar(x, v, bottom=bot, color=CAT[k], width=0.85, edgecolor='white', linewidth=1.5, label=lab)
    bot += v
axs[0].set_xticks(x); axs[0].set_xticklabels([l.replace('Cap ', '') for l in labels], fontsize=11)
for i, c in enumerate(CO2):
    axs[0].text(i * 3.6 + 1, -0.17, CO2L[c], transform=axs[0].get_xaxis_transform(), ha='center', fontsize=13)
axs[0].set_ylabel('New capacity (GW)'); axs[0].set_title('Least-cost new capacity')
axs[0].legend(ncol=4, loc='upper left', fontsize=11)
axs[0].set_ylim(0, bot.max() * 1.25)
axs[1].bar(x, mm.bess_MWh.values / 1e3, color=CAT[6], width=0.85)
axs[1].set_xticks(x); axs[1].set_xticklabels(['N', '30', '10'] * 3)
for i, c in enumerate(CO2):
    axs[1].text(i * 3.6 + 1, -0.12, CO2L[c].replace(' cap', ''), transform=axs[1].get_xaxis_transform(), ha='center', fontsize=11)
axs[1].set_ylabel('Battery energy (GWh)'); axs[1].set_title('Battery energy')
save(fig, 'fig1_capacity_mix', mm.reset_index())

# ---- Fig 2: cost decomposition ----
ct = pd.read_csv(f'{CACHE}/costs_by_type_long.csv')
tot = ct[ct.type == 'Total']
tot = tot[tot.category != 'Total']
cm = tot.groupby(['co2', 'mineral', 'category']).value.sum().unstack() / 260 / 1e9
cm = cm.loc[order]
cats = [c for c in ['Investment', 'FixedOM', 'Fuel', 'VariableOM', 'Startup', 'NonServedDemand'] if c in cm.columns]
catl = {'Investment': 'Investment', 'FixedOM': 'Fixed O&M', 'Fuel': 'Fuel', 'VariableOM': 'Variable O&M',
        'Startup': 'Start-up', 'NonServedDemand': 'Unserved energy penalty'}
fig, ax = plt.subplots(figsize=(11, 5.2))
bot = np.zeros(len(order))
for k, c in enumerate(cats):
    v = cm[c].values
    ax.bar(x, v, bottom=bot, color=CAT[k], width=0.85, edgecolor='white', linewidth=1.5, label=catl[c]); bot += v
for n, (xi, b) in enumerate(zip(x, bot)):
    base = bot[n - n % 3]
    ax.text(xi, b + 2, f'{b:.0f}' + ('' if n % 3 == 0 else f'\n+{100*(b/base-1):.1f}%'), ha='center', fontsize=10)
ax.set_xticks(x); ax.set_xticklabels(labels, fontsize=11)
for i, c in enumerate(CO2):
    ax.text(i * 3.6 + 1, -0.17, CO2L[c], transform=ax.get_xaxis_transform(), ha='center', fontsize=13)
ax.set_ylabel('Total system cost (B$)'); ax.set_title('System cost by component')
ax.text(0, -0.27, '% = increase vs. no mineral cap under the same CO$_2$ cap. Caps = 30% / 10% of New England\'s share of US supply.', transform=ax.transAxes, fontsize=10, color='#666666')
ax.legend(ncol=3, loc='upper left', fontsize=11); ax.set_ylim(0, bot.max() * 1.22)
save(fig, 'fig2_cost_breakdown', cm.reset_index())

# ---- Fig 4: spread of optimal decisions across climate-years ----
dec = [('onshore_wind_new_MW', 'Onshore wind (GW)', 1e3), ('utility_pv_new_MW', 'Utility PV (GW)', 1e3),
       ('bess_MWh', 'Battery energy (GWh)', 1e3), ('ngcc_ccs_new_MW', 'NGCC + CCS (GW)', 1e3),
       ('nuclear_new_MW', 'Nuclear (GW)', 1e3), ('obj_B', 'System cost (B$)', 1)]
fig, axs = plt.subplots(2, 3, figsize=(15, 8.5))
rows = []
for ax, (col, lab, sc) in zip(axs.flat, dec):
    for i, c in enumerate(CO2):
        for j, mi in enumerate(MIN):
            v = s[(s.co2 == c) & (s.mineral == mi)][col].values / sc; xx = i * 3.6 + j
            ax.boxplot(v, positions=[xx], widths=0.7, showfliers=False, medianprops=dict(color='#191919'),
                       boxprops=dict(color=MINC[mi]), whiskerprops=dict(color=MINC[mi]), capprops=dict(color=MINC[mi]))
            ax.scatter(xx + rng.uniform(-0.25, 0.25, len(v)), v, s=5, color=MINC[mi], alpha=0.3, linewidths=0)
            rows.append(dict(var=col, co2=c, mineral=mi, p05=np.percentile(v, 5), p50=np.median(v),
                             p95=np.percentile(v, 95), cv=np.std(v) / np.mean(v) if np.mean(v) > 1e-6 else np.nan))
    ax.set_xticks([i * 3.6 + 1 for i in range(3)]); ax.set_xticklabels(['No CO$_2$ cap', '50%', '5%'])
    ax.set_title(lab, fontsize=14)
for mi in MIN:
    axs[0, 0].scatter([], [], color=MINC[mi], label=MINL[mi])
axs[0, 0].legend(loc='upper left', fontsize=10)
fig.suptitle('How much the optimal plan changes across 260 climate-years', fontsize=16, fontweight='bold')
fig.tight_layout()
save(fig, 'fig4_decision_spread', pd.DataFrame(rows))

# ---- (an earlier Fig 5 is replaced by figV1-V3 in analyze_climate_split.py) ----
if False:
    # ---- Fig 5: climate-scenario means vs year-to-year spread; mechanism ----
    combos = [('ssp119', 'r1'), ('ssp126', 'r1'), ('ssp245', 'r1'), ('ssp245', 'r2'), ('ssp245', 'r3'), ('ssp245', 'r4'),
              ('ssp245', 'r5'), ('ssp370', 'r1'), ('ssp370', 'r2'), ('ssp370', 'r3'), ('ssp370', 'r4'), ('ssp370', 'r5'), ('ssp585', 'r1')]
    rows = []
    fig, axs = plt.subplots(1, 2, figsize=(16, 5.4), gridspec_kw={'width_ratios': [1.4, 1]})
    ax = axs[0]
    for c in CO2:
        base = s[(s.co2 == c) & (s.mineral == 'nocap')].obj_B.mean()
        for k, (sp, mb) in enumerate(combos):
            d = s[(s.co2 == c) & (s.mineral == 'nocap') & (s.ssp == sp) & (s.member.str[:2] == mb)].obj_B
            m_, ci = d.mean() - base, 1.96 * d.std() / np.sqrt(len(d))
            rows.append(dict(co2=c, ssp=sp, member=mb, mean_minus_cell_mean=m_, ci95=ci, year_sd=d.std(), n=len(d)))
            xx = CO2.index(c) * 15 + k
            ax.errorbar(xx, m_, yerr=ci, fmt='o', color=SSPC[sp], ms=6, capsize=3, lw=1.5)
        sd = s[(s.co2 == c) & (s.mineral == 'nocap')].obj_B.std()
        ax.fill_between([CO2.index(c) * 15 - 0.6, CO2.index(c) * 15 + 12.6], -sd, sd, color='#e6e6e6', zorder=0)
    ax.axhline(0, color='#666666', lw=0.8)
    ax.set_xticks([i * 15 + 6 for i in range(3)]); ax.set_xticklabels([CO2L[c] for c in CO2]); ax.grid(axis='x')
    for sp in SSPC:
        ax.errorbar([], [], fmt='o', color=SSPC[sp], label=sp.upper())
    ax.fill_between([], [], color='#e6e6e6', label='±1 SD across years')
    ax.legend(ncol=3, fontsize=10, loc='upper left')
    ax.set_ylabel('Cost minus scenario mean (B$)')
    ax.set_title('Climate-model runs (20-yr mean ± 95% CI), no mineral cap')
    cf = pd.read_csv(f'{CACHE}/annual_cf.csv')
    w = cf[cf.technology == 'onshore_wind'].groupby(['ssp', 'member', 'year']).capacity_factor.mean().rename('wind_cf').reset_index()
    s2 = s.merge(w, on=['ssp', 'member', 'year'])
    ax = axs[1]; rr = []
    for mi in MIN:
        d = s2[(s2.co2 == 'CO2cap05') & (s2.mineral == mi)]
        ax.scatter(d.wind_cf * 100, d.obj_B, s=10, color=MINC[mi], alpha=0.5, linewidths=0, label=MINL[mi])
    for c in CO2:
        for mi in MIN:
            d = s2[(s2.co2 == c) & (s2.mineral == mi)]
            rr.append(dict(co2=c, mineral=mi, slope_B_per_pctCF=np.polyfit(d.wind_cf * 100, d.obj_B, 1)[0],
                           r=np.corrcoef(d.wind_cf, d.obj_B)[0, 1]))
    ax.set_xlabel('Zone-mean onshore wind CF (%)'); ax.set_ylabel('System cost (B$)')
    for mi in MIN:
        d = s2[(s2.co2 == 'CO2cap05') & (s2.mineral == mi)]; b_ = np.polyfit(d.wind_cf * 100, d.obj_B, 1)
        xs = np.array([d.wind_cf.min(), d.wind_cf.max()]) * 100; ax.plot(xs, np.polyval(b_, xs), color=MINC[mi], lw=2)
    ax.set_title('5% CO$_2$ cap: cost vs. wind resource'); ax.legend(fontsize=10)
    fig.tight_layout()
    save(fig, 'fig5_climate_variance', pd.DataFrame(rows))
    pd.DataFrame(rr).to_csv(f'{CACHE}/fig5_windcf_slopes.csv', index=False)

# ---- Fig 7: mineral shadow prices (binding minerals) ----
du = pd.read_csv(f'{CACHE}/mineral_duals_long.csv')
du = du[du.mineral != 'nocap']
du['binding'] = du.usage >= 0.999 * du.limit
bf = du.groupby(['co2', 'mineral', 'commodity']).agg(freq=('binding', 'mean')).reset_index()
bp = du[du.binding].groupby(['co2', 'mineral', 'commodity']).shadow_price.median().rename('price').reset_index()
bf = bf.merge(bp, how='left', on=['co2', 'mineral', 'commodity'])
mins = bf.groupby('commodity').freq.max(); mins = mins[mins > 0].sort_values(ascending=False).index.tolist()
cols = [(c, mi) for c in CO2 for mi in ['cap30', 'cap10']]
F = bf.pivot_table(index='commodity', columns=['co2', 'mineral'], values='freq').reindex(index=mins, columns=cols)
P = bf.pivot_table(index='commodity', columns=['co2', 'mineral'], values='price').reindex(index=mins, columns=cols)
fig, ax = plt.subplots(figsize=(10, 0.7 * len(mins) + 2))
im = ax.imshow(F.values * 100, cmap='Blues', vmin=0, vmax=100, aspect='auto')
for i in range(len(mins)):
    for j in range(len(cols)):
        f = F.values[i, j] * 100; p = P.values[i, j]
        txt = f'{f:.0f}%' + ((f'\n${p/1e6:.1f}M/t' if p > 1e6 else ('\n≈$0' if p < 500 else f'\n${p/1e3:,.0f}k/t')) if f > 0 and p == p else '')
        ax.text(j, i, txt, ha='center', va='center', fontsize=10, color='white' if f > 60 else '#191919')
ax.set_xticks(range(len(cols))); ax.set_xticklabels([f"{CO2L[c].replace(' cap','')}\n{MINL[mi]}" for c, mi in cols], fontsize=10)
ax.set_yticks(range(len(mins))); ax.set_yticklabels(mins); ax.grid(False)
ax.set_title('Share of climate-years with a binding mineral cap, and median shadow price')
ax.text(0, -0.28, 'Shadow price = 25-yr system cost saved per extra tonne (median over binding years). Dysprosium values reflect load shedding priced at VOLL;\nnickel under the 5% CO$_2$ cap reflects replacing batteries with nuclear and CCS (no load is shed).', transform=ax.transAxes, fontsize=10, color='#666666')
fig.colorbar(im, ax=ax, label='Share of climate-years binding (%)', shrink=0.8)
save(fig, 'fig3_binding_minerals', bf)

print('figures written')
