#!/usr/bin/env python
"""Split the climate uncertainty into two separate questions (deterministic baseline, 2340 runs):
  A. Scenario sensitivity : r1i1p1f1 of the 5 SSPs (ssp119/126/245/370/585), 20 years each.
  B. Internal variability : the 5 members of ssp245, and separately the 5 members of ssp370.
For each metric (cost, mineral-cap premium, unconstrained mineral demand, mineral shadow prices,
build-out, resource CF) and CO2 level, test whether the group means differ more than the
year-to-year noise would produce:
  S   = sd(group means) / (pooled within-group sd / sqrt(n))   (S^2 = one-way ANOVA F; ~1 if no effect)
  p_F = ANOVA p,  p_KW = Kruskal-Wallis p,  q = Benjamini-Hochberg over all tests of one grouping.
Outputs: analysis/figs/figV1_scenario.png, figV2_internal.png, figV3_signal_vs_noise.png,
         analysis/cache/figV_*.csv
"""
import os
import numpy as np, pandas as pd, matplotlib
from scipy import stats
matplotlib.use('Agg')
import matplotlib.pyplot as plt

ROOT = os.environ['ISONE_WORK']  # work directory, see config/paths.env.example
FIG, CACHE = f'{ROOT}/analysis/figs', f'{ROOT}/analysis/cache'
plt.rcParams.update({'font.size': 12, 'axes.titlesize': 14, 'axes.titleweight': 'normal',
                     'figure.titlesize': 17, 'figure.titleweight': 'bold',
                     'axes.labelsize': 12, 'axes.spines.top': False, 'axes.spines.right': False,
                     'axes.grid': True, 'grid.color': '#e6e6e6', 'axes.axisbelow': True,
                     'legend.frameon': False, 'savefig.dpi': 200, 'savefig.bbox': 'tight'})
SSPC = {'ssp119': '#00b894', 'ssp126': '#257de0', 'ssp245': '#6a4ce2', 'ssp370': '#f2a600', 'ssp585': '#f47230'}
CO2 = ['noCO2cap', 'CO2cap50', 'CO2cap05']
CO2L = {'noCO2cap': 'No CO$_2$ cap', 'CO2cap50': '50% CO$_2$', 'CO2cap05': '5% CO$_2$'}
K = ['ssp', 'member', 'year']

# ---------------- per (climate-year, CO2) metrics ----------------
s = pd.read_csv(f'{ROOT}/summary/case_summary.csv')
s['bess_MWh'] = s.bess_lfp_MWh + s.bess_naion_MWh + s.bess_nmc_MWh
w = s.pivot_table(index=K + ['co2'], columns='mineral', values='objective')
m = pd.DataFrame(index=w.index)
m['cost_B'] = w.nocap / 1e9
m['prem30_pct'] = 100 * (w.cap30 / w.nocap - 1)
m['prem10_pct'] = 100 * (w.cap10 / w.nocap - 1)
nc = s[s.mineral == 'nocap'].set_index(K + ['co2'])
c10 = s[s.mineral == 'cap10'].set_index(K + ['co2'])
m['wind_GW'] = nc.onshore_wind_new_MW / 1e3
m['pv_GW'] = nc.utility_pv_new_MW / 1e3
m['ccs_GW'] = nc.ngcc_ccs_new_MW / 1e3
m['bess_GWh'] = nc.bess_MWh / 1e3
m['bess_GWh_cap10'] = c10.bess_MWh / 1e3
m['nsd_GWh_cap10'] = c10.nsd_MWh / 1e3
mi = pd.read_csv(f'{ROOT}/summary/minerals_long.csv')
mi = mi[mi.mineral == 'nocap'].pivot_table(index=K + ['co2'], columns='commodity', values='tonnes').fillna(0)
for c in ['Lithium', 'Nickel', 'Cobalt', 'Graphite', 'Dysprosium', 'Neodymium']:
    m[f'{c}_t'] = mi[c]
du = pd.read_csv(f'{CACHE}/mineral_duals_long.csv')
du = du[du.mineral == 'cap10'].pivot_table(index=K + ['co2'], columns='commodity', values='shadow_price')
for c in ['Lithium', 'Nickel']:
    m[f'{c}_sp_cap10_k$'] = du[c].abs() / 1e3      # system NPV saved per extra tonne, k$/t
m = m.reset_index()
cf = pd.read_csv(f'{CACHE}/annual_cf.csv').groupby(K + ['technology']).capacity_factor.mean().unstack()
cf = cf.rename(columns={'onshore_wind': 'wind_CF', 'utility_pv': 'pv_CF'})[['wind_CF', 'pv_CF']].reset_index()
m = m.merge(cf, on=K, how='left')
m.to_csv(f'{CACHE}/figV_metrics_per_year.csv', index=False)

METRICS = [('wind_CF', 'Wind CF'), ('pv_CF', 'PV CF'), ('cost_B', 'System cost, 25-yr NPV (billion USD)'),
           ('prem30_pct', 'Cost of 30% mineral cap (%)'), ('prem10_pct', 'Cost of 10% mineral cap (%)'),
           ('Lithium_sp_cap10_k$', 'Li shadow price, 10% cap (NPV k USD/t)'),
           ('Nickel_sp_cap10_k$', 'Ni shadow price, 10% cap (NPV k USD/t)'),
           ('wind_GW', 'New wind (GW; Dy ∝ wind)'), ('pv_GW', 'New PV (GW)'), ('ccs_GW', 'New gas+CCS (GW)'),
           ('bess_GWh', 'Battery energy (GWh)'), ('bess_GWh_cap10', 'Battery energy, 10% cap (GWh)')]
# Unconstrained Li/Co/graphite/Ni tonnages are NOT tested: the three battery chemistries have identical
# costs in the model, so the chemistry split (and hence those tonnages) is arbitrary at equal cost.
# Dy = 1.89 kg per MW of new wind exactly, so Dy is represented by the new-wind row.
CLIMATE_ONLY = {'wind_CF', 'pv_CF'}

GROUPINGS = {
    'scenario': ('SSPs (r1 only)', m[m.member == 'r1i1p1f1'], 'ssp',
                 ['ssp119', 'ssp126', 'ssp245', 'ssp370', 'ssp585']),
    'internal245': ('ssp245 members', m[m.ssp == 'ssp245'], 'member', [f'r{k}i1p1f1' for k in range(1, 6)]),
    'internal370': ('ssp370 members', m[m.ssp == 'ssp370'], 'member', [f'r{k}i1p1f1' for k in range(1, 6)]),
}


def test(df, gcol, levels, col):
    g = [df[df[gcol] == l][col].dropna().values for l in levels]
    g = [x for x in g if len(x) > 1]
    if len(g) < 2 or np.nanstd(np.concatenate(g)) == 0:
        return dict(S=np.nan, p_F=np.nan, p_KW=np.nan, mean=np.nan, cv_year=np.nan, range_pct=np.nan)
    n = np.mean([len(x) for x in g])
    means = np.array([x.mean() for x in g])
    sw = np.sqrt(np.mean([x.var(ddof=1) for x in g]))
    mu = np.concatenate(g).mean()
    F, pF = stats.f_oneway(*g)
    try:
        pKW = stats.kruskal(*g).pvalue
    except ValueError:
        pKW = np.nan
    return dict(S=means.std(ddof=1) / (sw / np.sqrt(n)), p_F=pF, p_KW=pKW, mean=mu,
                cv_year=100 * sw / abs(mu) if mu else np.nan,
                range_pct=100 * (means.max() - means.min()) / abs(mu) if mu else np.nan)


def bh(p):
    p = np.asarray(p, float); q = np.full_like(p, np.nan); ok = ~np.isnan(p)
    pv = p[ok]; o = np.argsort(pv); r = pv[o] * len(pv) / (np.arange(len(pv)) + 1)
    r = np.minimum.accumulate(r[::-1])[::-1]; tmp = np.empty_like(pv); tmp[o] = np.minimum(r, 1); q[ok] = tmp
    return q


rows = []
for gk, (gl, df, gcol, lev) in GROUPINGS.items():
    for col, lab in METRICS:
        for co2 in (['all'] if col in CLIMATE_ONLY else CO2):
            d = df if co2 == 'all' else df[df.co2 == co2]
            if co2 == 'all':
                d = d.drop_duplicates(K)
            rows.append(dict(grouping=gk, metric=col, label=lab, co2=co2, **test(d, gcol, lev, col)))
st = pd.DataFrame(rows)
st['q_F'] = np.nan
for gk in GROUPINGS:
    i = st.grouping == gk
    st.loc[i, 'q_F'] = bh(st.loc[i, 'p_F'])
st.to_csv(f'{CACHE}/figV_tests.csv', index=False)


# ---- two sharper scenario tests ----
#  (i) trend across the SSPs ordered by forcing (r1 only, 100 years): OLS slope per SSP step
#  (ii) ssp245 vs ssp370 with all 5 members each (100 vs 100 years): the only pair where
#       the scenario effect can be separated from the member realization.
RANK = {'ssp119': 1, 'ssp126': 2, 'ssp245': 3, 'ssp370': 4, 'ssp585': 5}
ex = []
for col, lab in METRICS:
    for co2 in (['all'] if col in CLIMATE_ONLY else CO2):
        d = m if co2 == 'all' else m[m.co2 == co2]
        if co2 == 'all':
            d = d.drop_duplicates(K)
        r1 = d[d.member == 'r1i1p1f1'].dropna(subset=[col])
        lr = stats.linregress(r1.ssp.map(RANK), r1[col])
        # member-noise test: SSP r1 20-yr means vs the spread of 20-yr means among members of one SSP
        x = np.array([RANK[k] for k in sorted(RANK)]); ym = r1.groupby('ssp')[col].mean().reindex(sorted(RANK)).values
        mm = d[d.ssp.isin(['ssp245', 'ssp370'])].groupby(['ssp', 'member'])[col].mean()
        res = (mm - mm.groupby(level=0).transform('mean')).values
        sig_m = np.sqrt((res ** 2).sum() / (len(res) - 2))
        b = np.polyfit(x, ym, 1)[0]; se = sig_m / np.sqrt(((x - x.mean()) ** 2).sum())
        p_mem = 2 * stats.t.sf(abs(b / se), len(res) - 2) if se > 0 else np.nan
        a, b = d[d.ssp == 'ssp245'][col].dropna(), d[d.ssp == 'ssp370'][col].dropna()
        ma = d[d.ssp == 'ssp245'].groupby('member')[col].mean(); mb = d[d.ssp == 'ssp370'].groupby('member')[col].mean()
        mu = d[col].mean()
        ex.append(dict(metric=col, label=lab, co2=co2, mean=mu,
                       trend_pct_per_step=100 * lr.slope / mu if mu else np.nan, trend_abs_per_step=lr.slope,
                       p_trend_years=lr.pvalue, p_trend=p_mem,
                       d370_245_pct=100 * (b.mean() - a.mean()) / mu if mu else np.nan,
                       p_370v245_years=stats.ttest_ind(a, b, equal_var=False).pvalue,
                       p_370v245_members=stats.ttest_ind(ma, mb, equal_var=False).pvalue,
                       member_range_pct=100 * (pd.concat([ma, mb]).max() - pd.concat([ma, mb]).min()) / mu if mu else np.nan))
ex = pd.DataFrame(ex)
ex.to_csv(f'{CACHE}/figV_scenario_extra_tests.csv', index=False)

# group means for the cached figure data
gm = []
for gk, (gl, df, gcol, lev) in GROUPINGS.items():
    x = df.groupby(['co2', gcol])[[c for c, _ in METRICS]].agg(['mean', 'std', 'count'])
    x.columns = ['_'.join(c) for c in x.columns]
    x = x.reset_index().rename(columns={gcol: 'group'}); x.insert(0, 'grouping', gk); gm.append(x)
pd.concat(gm).to_csv(f'{CACHE}/figV_group_means.csv', index=False)

# ---------------- Fig V1 / V2: box plots ----------------
PANELS = [('wind_CF', None), ('pv_CF', None), ('cost_B', 'CO2cap05'), ('bess_GWh', 'CO2cap05'),
          ('prem30_pct', 'CO2cap05'), ('prem10_pct', 'CO2cap05'), ('Lithium_sp_cap10_k$', 'CO2cap05'),
          ('Nickel_sp_cap10_k$', 'CO2cap05')]
LAB = dict(METRICS)


def pstr(gk, col, co2):
    r = st[(st.grouping == gk) & (st.metric == col) & (st.co2 == (co2 or 'all'))].iloc[0]
    return f'S={r.S:.1f}, p={r.p_F:.2g}'


def boxfig(name, title, groups):
    """groups: list of (grouping key, dataframe, column, levels, labels, colors)"""
    fig, axs = plt.subplots(2, 4, figsize=(18, 8.4))
    out = []
    for ax, (col, co2) in zip(axs.flat, PANELS):
        pos, ticks, tl, ann = 0, [], [], []
        for gk, df, gcol, lev, labs, cols in groups:
            d = df if co2 is None else df[df.co2 == co2]
            if co2 is None:
                d = d.drop_duplicates(K)
            data = [d[d[gcol] == l][col].dropna().values for l in lev]
            p = np.arange(pos, pos + len(lev))
            bp = ax.boxplot(data, positions=p, widths=0.6, patch_artist=True, showfliers=False,
                            medianprops=dict(color='#191919', lw=1.5))
            for b, c in zip(bp['boxes'], cols):
                b.set(facecolor=c, alpha=0.55, edgecolor=c)
            for xi, dd, c in zip(p, data, cols):
                ax.scatter(xi + np.random.default_rng(1).uniform(-0.18, 0.18, len(dd)), dd, s=9, color=c, alpha=0.8, lw=0)
                out.append(dict(panel=col, co2=co2 or 'all', grouping=gk, group=lev[list(p).index(xi)],
                                n=len(dd), mean=dd.mean(), median=np.median(dd), sd=dd.std(ddof=1)))
            ticks += list(p); tl += labs
            ann.append(({'internal245': 'ssp245: ', 'internal370': 'ssp370: '}.get(gk, '')) + pstr(gk, col, co2))
            if gk == 'scenario':
                e = ex[(ex.metric == col) & (ex.co2 == (co2 or 'all'))].iloc[0]
                ann.append(f'trend {e.trend_pct_per_step:+.1f}% rel./step, p={e.p_trend:.2g} (vs member spread)')
            pos += len(lev) + 1
        ax.set_xticks(ticks); ax.set_xticklabels(tl, fontsize=10, rotation=0 if len(ticks) <= 5 else 45)
        ax.set_title(LAB[col] + ('' if co2 is None else f' ({CO2L[co2]})'), fontsize=12)
        ax.text(0.02, 0.98, '\n'.join(ann), transform=ax.transAxes, va='top', fontsize=9.5, color='#444444')
    fig.suptitle(title)
    fig.text(0.01, -0.02, 'Each dot = one climate-year (20 per box). S = spread of box means relative to what '
             'year-to-year noise alone would give (≈1 = no detectable difference); p = one-way ANOVA (raw). '
             'Trend p tests the SSP slope against the spread among members of ssp245/ssp370 (df=8).',
             fontsize=10, color='#666666')
    fig.tight_layout()
    pd.DataFrame(out).to_csv(f'{CACHE}/{name}_data.csv', index=False)
    fig.savefig(f'{FIG}/{name}.png'); plt.close(fig)


sc = GROUPINGS['scenario']
boxfig('figV1_scenario', 'Scenario sensitivity: five SSPs, member r1, 2041–2060',
       [('scenario', sc[1], 'ssp', sc[3], [l.replace('ssp', 'SSP') for l in sc[3]], [SSPC[l] for l in sc[3]])])
mem = [f'r{k}i1p1f1' for k in range(1, 6)]
boxfig('figV2_internal', 'Internal variability: five members of the same SSP, 2041–2060',
       [('internal245', GROUPINGS['internal245'][1], 'member', mem, [f'245 r{k}' for k in range(1, 6)], [SSPC['ssp245']] * 5),
        ('internal370', GROUPINGS['internal370'][1], 'member', mem, [f'370 r{k}' for k in range(1, 6)], [SSPC['ssp370']] * 5)])

# ---------------- Fig V3: signal vs noise summary ----------------
cols = [(gk, c) for gk in GROUPINGS for c in CO2]
HEAD = {'scenario': 'SSPs (r1)', 'internal245': 'ssp245 r1–r5', 'internal370': 'ssp370 r1–r5'}
mat = np.full((len(METRICS), len(cols)), np.nan); qm = mat.copy()
for i, (col, _) in enumerate(METRICS):
    for j, (gk, c) in enumerate(cols):
        r = st[(st.grouping == gk) & (st.metric == col) & (st.co2 == ('all' if col in CLIMATE_ONLY else c))]
        if len(r):
            mat[i, j], qm[i, j] = r.S.iloc[0], r.q_F.iloc[0]
fig, ax = plt.subplots(figsize=(13, 9.5))
im = ax.imshow(np.clip(mat, 0, 4), cmap='Purples', vmin=0, vmax=4, aspect='auto')
for i in range(mat.shape[0]):
    for j in range(mat.shape[1]):
        if np.isnan(mat[i, j]):
            continue
        star = '**' if qm[i, j] < 0.01 else ('*' if qm[i, j] < 0.05 else '')
        ax.text(j, i, f'{mat[i, j]:.1f}{star}', ha='center', va='center', fontsize=10,
                color='white' if mat[i, j] > 2.6 else '#191919')
ax.set_yticks(range(len(METRICS))); ax.set_yticklabels([l for _, l in METRICS], fontsize=11)
ax.set_xticks(range(len(cols))); ax.set_xticklabels([CO2L[c] for _, c in cols], fontsize=10, rotation=30, ha='right')
for k, gk in enumerate(GROUPINGS):
    ax.text(k * 3 + 1, -0.9, HEAD[gk], ha='center', fontsize=12, transform=ax.transData)
    if k:
        ax.axvline(k * 3 - 0.5, color='white', lw=4)
ax.grid(False)
ax.set_title('Do 20-year means differ more than year-to-year noise?', fontsize=16, fontweight='bold', pad=30)
cb = fig.colorbar(im, ax=ax, fraction=0.03); cb.set_label('S (≈1 = noise only)')
ax.text(0, -0.17, 'S = sd of the 5 group means / (within-group sd / √20). * q<0.05, ** q<0.01 '
        '(ANOVA, Benjamini–Hochberg over all metrics × CO$_2$ levels of one grouping). CF rows do not depend on CO$_2$ cap.',
        transform=ax.transAxes, fontsize=10, color='#666666')
pd.DataFrame(mat, index=[c for c, _ in METRICS], columns=[f'{g}|{c}' for g, c in cols]).to_csv(f'{CACHE}/figV3_signal_vs_noise_data.csv')
fig.savefig(f'{FIG}/figV3_signal_vs_noise.png'); plt.close(fig)

pd.set_option('display.width', 250); pd.set_option('display.max_rows', 300)
print(st.round(3).to_string())
print(ex.round(3).to_string())
