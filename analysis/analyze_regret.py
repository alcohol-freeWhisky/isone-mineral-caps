#!/usr/bin/env python
"""Out-of-sample analysis: fragility of deterministic plans, value of stochastic (SAA) and robust plans.
Inputs: regret/regret_saa_long.csv (strict CO2 limit), regret/regret_soft_saa_long.csv (CO2 fee), from aggregate_regret.py.
Test-year weights: each of the 10 test years stands for the stratum of the 260 climate-years whose
CO2cap05__nocap cost rank is nearest to it (so min/max years get small weight).
A deterministic plan P is scored on the 9 test years T != P (weights renormalised); SAA plans
(trained on disjoint years) on all 10 and also on the same 9 for paired comparisons.
Costs are 25-yr discounted B$ (as all Macro objectives here)."""
import json, os, numpy as np, pandas as pd, matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
ROOT = os.environ['ISONE_WORK']  # work directory, see config/paths.env.example
FIG, CACHE = f'{ROOT}/analysis/figs', f'{ROOT}/analysis/cache'
plt.rcParams.update({'font.size': 12, 'axes.titlesize': 14, 'axes.titleweight': 'bold', 'axes.labelsize': 13,
                     'axes.spines.top': False, 'axes.spines.right': False, 'axes.grid': True, 'grid.color': '#e6e6e6',
                     'axes.axisbelow': True, 'legend.frameon': False, 'savefig.dpi': 200, 'savefig.bbox': 'tight'})
CELLS = ['CO2cap05__nocap', 'CO2cap05__cap10', 'CO2cap50__cap10']
CL = {'CO2cap05__nocap': '5% CO$_2$, no mineral cap', 'CO2cap05__cap10': '5% CO$_2$, mineral cap 10%',
      'CO2cap50__cap10': '50% CO$_2$, mineral cap 10%'}

yrs = [f'{s}_{m[:2]}_{y}' for s, m, y in json.load(open(f'{ROOT}/regret/years.json'))]
s = pd.read_csv(f'{ROOT}/summary/case_summary.csv')
d = s[(s.co2 == 'CO2cap05') & (s.mineral == 'nocap')].sort_values('objective').reset_index(drop=True)
idx = np.round(np.linspace(0, len(d) - 1, len(yrs))).astype(int)
near = np.abs(np.arange(len(d))[:, None] - idx[None, :]).argmin(1)
W = pd.Series(np.bincount(near, minlength=len(yrs)) / len(d), index=yrs)


ORDER = {}   # cell -> test years sorted by that cell's perfect-foresight cost (P1/T1 = cheapest)


def set_order(df):
    for cell, g in df.groupby('cell'):
        ORDER[cell] = list(g.groupby('test').pf.first().reindex(yrs).sort_values().index)


def yname(p):
    s, m, y = p.split('_')
    return f"{s[3:]}{m}-{y}"          # e.g. 245r1-2044


def plabel(p, cell):
    if p in yrs:
        return f'P{ORDER[cell].index(p) + 1} {yname(p)}'
    return (p.replace('SAA_K5plustail', 'SAA K5+extreme').replace('SAA_K5tail', 'SAA+tail').replace('SAA_K5', 'SAA')
             .replace('ROB_K5tail', 'Robust+tail').replace('ROB_K5', 'Robust'))


def metrics(df):
    rows = []
    for cell, g in df.groupby('cell'):
        pf = g.groupby('test').pf.first().reindex(yrs) / 1e9
        for plan, h in g.groupby('plan'):
            h = h.set_index('test').reindex(yrs)
            oos = h.total_oos / 1e9
            mask = pd.Series(True, index=yrs)
            if plan in yrs:
                mask[plan] = False
            mask &= oos.notna()
            w = W[mask] / W[mask].sum()
            wm = lambda x: (x[mask] * w).sum()
            rows.append(dict(cell=cell, plan=plan, label=plabel(plan, cell), kind='SAA' if plan.startswith('SAA') else ('robust' if plan.startswith('ROB') else 'deterministic'),
                             n_test=int(mask.sum()), exp_cost=wm(oos), worst_cost=oos[mask].max(),
                             exp_regret=wm(oos - pf), worst_regret=(oos - pf)[mask].max(),
                             exp_nsd_GWh=wm(h.nsd_MWh / 1e3), worst_nsd_GWh=(h.nsd_MWh / 1e3)[mask].max(),
                             exp_co2_excess_kt=wm(h.co2_excess_t / 1e3), worst_co2_excess_kt=(h.co2_excess_t / 1e3)[mask].max(),
                             plan_inv=h.plan_inv.dropna().iloc[0] / 1e9, exp_pf=wm(pf)))
    return pd.DataFrame(rows)


def heat(df, var, title, fname):
    fig, axs = plt.subplots(1, len(CELLS), figsize=(6 * len(CELLS), 5.6))
    for ax, cell in zip(axs, CELLS):
        g = df[df.cell == cell]
        oy = ORDER[cell]
        plans = oy + sorted(p for p in g.plan.unique() if p.startswith('SAA')) + sorted(p for p in g.plan.unique() if p.startswith('ROB'))
        M = g.pivot_table(index='plan', columns='test', values='regret').reindex(index=plans, columns=oy) / 1e9
        im = ax.imshow(np.log10(1 + M.clip(lower=0).values), cmap='Oranges', vmin=0, vmax=3)
        for i in range(M.shape[0]):
            for j in range(M.shape[1]):
                v = M.values[i, j]
                if v == v:
                    ax.text(j, i, f'{max(v, 0):.0f}', ha='center', va='center', fontsize=7,
                            color='white' if np.log10(1 + max(v, 0)) > 1.8 else '#191919')
                else:
                    ax.text(j, i, '…', ha='center', va='center', fontsize=8, color='#999999')
        ax.set_xticks(range(len(oy))); ax.set_xticklabels([f'T{k+1}' for k in range(len(oy))], fontsize=9)
        ax.set_yticks(range(len(plans))); ax.set_yticklabels([plabel(p, cell) for p in plans], fontsize=9)
        ax.set_xlabel('Test year (cheap → expensive)'); ax.set_title(CL[cell], fontsize=12); ax.grid(False)
    axs[0].set_ylabel('Plan built for climate-year')
    cb = fig.colorbar(im, ax=axs, shrink=0.8); cb.set_label('Regret (B$, log scale)')
    cb.set_ticks(np.log10(1 + np.array([0, 1, 10, 100, 1000]))); cb.set_ticklabels(['0', '1', '10', '100', '1000'])
    fig.suptitle(title, fontsize=15, fontweight='bold')
    fig.savefig(f'{FIG}/{fname}.png'); plt.close(fig)


def tradeoff(ms, fname):
    from matplotlib.ticker import FuncFormatter
    fig, axs = plt.subplots(2, len(CELLS), figsize=(6 * len(CELLS), 10))
    fmt = FuncFormatter(lambda v, _: f'{v:g}')
    for r, (var, col, lab) in enumerate([('hard', '#f47230', 'Hard annual CO$_2$ cap'), ('soft', '#257de0', 'Soft CO$_2$ cap (\\$2500/t)')]):
        for ax, cell in zip(axs[r], CELLS):
            m = ms[(ms.cell == cell) & (ms.variant == var)]
            det, saa, rob = m[m.kind == 'deterministic'], m[m.kind == 'SAA'], m[m.kind == 'robust']
            for x in rob.itertuples():
                ax.scatter(max(x.exp_regret, 0.3), max(x.worst_regret, 0.3), marker='D', s=110,
                           color='#f2a600' if 'tail' in x.plan else '#ee7fac', edgecolor='#191919', zorder=3)
                ax.annotate(x.label, (max(x.exp_regret, 0.3), max(x.worst_regret, 0.3)), xytext=(6, -14 if 'tail' in x.plan else 6),
                            textcoords='offset points', fontsize=10, fontweight='bold')
            ax.scatter(det.exp_regret.clip(lower=0.3), det.worst_regret.clip(lower=0.3), s=45, color=col, alpha=0.8)
            for x in det.itertuples():
                ax.annotate(x.label.split(' ')[0], (max(x.exp_regret, 0.3), max(x.worst_regret, 0.3)), xytext=(4, 3),
                            textcoords='offset points', fontsize=9, color='#444444')
            for x in saa.itertuples():      # identified by the legend (text labels collided with plan labels)
                ax.scatter(max(x.exp_regret, 0.3), max(x.worst_regret, 0.3), marker='*', s=300,
                           color='#6a4ce2' if 'tail' in x.plan else '#00b894', edgecolor='#191919', zorder=3,
                           label='SAA, 4 years + costliest year' if 'tail' in x.plan else 'SAA, 5 stratified years')
            ax.set_xscale('log'); ax.set_yscale('log')
            from matplotlib.ticker import LogLocator
            for a_ in (ax.xaxis, ax.yaxis):
                a_.set_major_locator(LogLocator(base=10, subs=(1.0, 2.0, 5.0)))
                a_.set_major_formatter(fmt); a_.set_minor_formatter(FuncFormatter(lambda v, _: ''))
            ax.set_title(f'{CL[cell]}', fontsize=12)
            ax.set_xlabel('Expected regret (B$)')
        axs[r][0].set_ylabel(f'{lab}\nWorst-case regret (B$)')
    axs[0][0].legend(loc='lower right', fontsize=10, frameon=True, framealpha=0.9, edgecolor='none')
    fig.text(0.5, -0.01, 'P1…P10 = single-year plan built for the test year ranked cheap→expensive in that cell; regret = OOS cost − perfect-foresight cost of the test year; '
             'single-year plans scored on the 9 other years, SAA (stars) on all 10.', ha='center', fontsize=10, color='#666666')
    fig.suptitle('Expected vs. worst-case regret of each plan', fontsize=16, fontweight='bold')
    fig.tight_layout()
    fig.savefig(f'{FIG}/{fname}.png'); plt.close(fig)


def plan_mix(ms, fname):
    """What the robust plans buy: new capacity of selected plans + their investment cost."""
    import glob
    s = pd.read_csv(f'{ROOT}/summary/case_summary.csv')
    s['bess_MWh'] = s.bess_lfp_MWh + s.bess_naion_MWh + s.bess_nmc_MWh
    tech = [('onshore_wind_new_MW', 'landbasedwind', 'Wind'), ('utility_pv_new_MW', 'utilitypv', 'PV'),
            ('ngcc_new_MW', 'hframe_moderate', 'NGCC'), ('ngcc_ccs_new_MW', 'hframe_95_ccs', 'NGCC+CCS'),
            ('nuclear_new_MW', 'nuclear_nuclear__large', 'Nuclear')]
    rows = []
    for cell in CELLS:
        co2, mi = cell.split('__')
        for k in (0, 4, 9):
            sp, mb, yr = ORDER[cell][k].split('_'); yr = int(yr)
            x = s[(s.co2 == co2) & (s.mineral == mi) & (s.ssp == sp) & (s.member.str[:2] == mb) & (s.year == yr)].iloc[0]
            rows.append(dict(cell=cell, plan=f'P{k + 1}', **{lab: x[c] / 1e3 for c, _, lab in tech}, Battery_GWh=x.bess_MWh / 1e3))
        for kd in sorted(glob.glob(f'{ROOT}/saa/{cell}/K5*')) + sorted(glob.glob(f'{ROOT}/robust/{cell}/K5*')):
            if not os.path.exists(f'{kd}/run_status.json'):
                continue
            st = json.load(open(f'{kd}/run_status.json'))
            if not (('"OPTIMAL"' in json.dumps(st)) or os.path.exists(f'{kd}/.near_optimal')):
                continue
            c = pd.read_csv(st['output_path'] + '/results/capacity.csv'); c = c[c.variable == 'new_capacity']
            e = c[~c.component_type.str.startswith('Storage')]
            rows.append(dict(cell=cell, plan=plabel(('ROB_' if '/robust/' in kd else 'SAA_') + os.path.basename(kd), cell),
                             **{lab: e[e.resource_id.str.contains(key)].value.sum() / 1e3 for _, key, lab in tech},
                             Battery_GWh=c[c.component_type.str.startswith('Storage') & c.resource_id.str.contains('battery_storage')].value.sum() / 1e3))
    pm = pd.DataFrame(rows)
    inv = ms.pivot_table(index=['cell', 'label'], columns='variant', values='exp_regret').add_prefix('exp_regret_').reset_index().rename(columns={'label': 'plan'})
    inv = inv.merge(ms[ms.variant == 'hard'][['cell', 'label', 'plan_inv']].rename(columns={'label': 'plan'}), on=['cell', 'plan'])
    pm = pm.merge(inv, on=['cell', 'plan'], how='left')
    pm.to_csv(f'{CACHE}/figR3_plan_mix.csv', index=False)
    cols = ['#257de0', '#f47230', '#00b894', '#f2a600', '#008a17']
    fig, axs = plt.subplots(2, len(CELLS), figsize=(6 * len(CELLS), 8), sharey='row', gridspec_kw={'height_ratios': [2.2, 1]})
    for c_, cell in enumerate(CELLS):
        ax = axs[0][c_]; g = pm[pm.cell == cell].reset_index(drop=True)
        bot = np.zeros(len(g))
        for k, (_, _, lab) in enumerate(tech):
            ax.bar(range(len(g)), g[lab], bottom=bot, color=cols[k], width=0.75, edgecolor='white', linewidth=1.5, label=lab); bot += g[lab].values
        for i, x in g.iterrows():
            if x.plan_inv == x.plan_inv:
                ax.text(i, bot[i] + 0.5, f'inv {x.plan_inv:.0f}\nregret {x.exp_regret_hard:.0f} / {x.exp_regret_soft:.0f}', ha='center', fontsize=9)
        ax.set_xticks(range(len(g))); ax.set_xticklabels(g.plan); ax.set_title(CL[cell], fontsize=12); ax.set_ylim(0, 48)
        axb = axs[1][c_]
        axb.bar(range(len(g)), g.Battery_GWh, color='#6a4ce2', width=0.75)
        axb.set_xticks(range(len(g))); axb.set_xticklabels(g.plan)
    axs[0][0].set_ylabel('New capacity (GW)'); axs[1][0].set_ylabel('New battery (GWh)')
    h, l = axs[0][0].get_legend_handles_labels(); fig.legend(h, l, ncol=5, loc='lower center', bbox_to_anchor=(0.5, -0.03))
    fig.suptitle('What each plan builds (inv = investment; expected regret hard / soft CO$_2$ cap; B\\$)', fontsize=14, fontweight='bold')
    fig.tight_layout(); fig.savefig(f'{FIG}/{fname}.png'); plt.close(fig)


def wind_vs_regret(ms, fname):
    """Which climate-year to plan for: wind resource of the planning year vs the plan's OOS regret."""
    from scipy.stats import spearmanr
    cf = pd.read_csv(f'{CACHE}/annual_cf.csv')
    cf = cf[cf.technology.isin(['onshore_wind', 'offshore_wind'])].groupby(['ssp', 'member', 'year']).capacity_factor.mean()
    wcf = {f'{s}_{m[:2]}_{y}': v * 100 for (s, m, y), v in cf.items()}
    d = ms[ms.kind == 'deterministic'].copy(); d['wind_cf'] = d.plan.map(wcf)
    fig, axs = plt.subplots(1, len(CELLS), figsize=(6 * len(CELLS), 4.8))
    rows = []
    for ax, cell in zip(axs, CELLS):
        for var, col, mk, lab in [('hard', '#f47230', 'o', 'Hard annual CO$_2$ cap'), ('soft', '#257de0', 's', 'Soft CO$_2$ cap')]:
            g = d[(d.cell == cell) & (d.variant == var)]
            ax.scatter(g.wind_cf, g.exp_regret.clip(lower=0.3), color=col, marker=mk, s=45, label=lab)
            rho, pv = spearmanr(g.wind_cf, g.exp_regret)
            g2 = g[g.wind_cf < g.wind_cf.max()]
            rho2, pv2 = spearmanr(g2.wind_cf, g2.exp_regret)
            rows.append(dict(cell=cell, variant=var, spearman_rho=rho, p=pv, rho_wo_windiest=rho2, p_wo_windiest=pv2))
            ax.text(0.02, 0.95 - 0.07 * (var == 'soft'), f'{var}: ρ = {rho:.2f} (p = {pv:.2f}); without windiest: {rho2:.2f} (p = {pv2:.2f})', transform=ax.transAxes, fontsize=9, color=col)
        ax.set_yscale('log'); ax.set_xlabel('Mean wind CF of the planning year (%)'); ax.set_title(CL[cell], fontsize=12)
    axs[0].set_ylabel('Expected regret of the plan (B$)'); axs[0].legend(loc='lower right', fontsize=9)
    fig.suptitle('Wind resource of the planning year vs. plan fragility (n = 10 plans per cell)', fontsize=15, fontweight='bold')
    fig.tight_layout(); fig.savefig(f'{FIG}/{fname}.png'); plt.close(fig)
    pd.DataFrame(rows).to_csv(f'{CACHE}/figR4_wind_vs_regret.csv', index=False)
    d[['cell', 'variant', 'plan', 'label', 'wind_cf', 'exp_regret', 'worst_regret']].to_csv(f'{CACHE}/figR4_data.csv', index=False)


if __name__ == '__main__':
    parts = []
    for var, f in [('hard', 'regret_saa_long.csv'), ('soft', 'regret_soft_saa_long.csv')]:
        try:
            df = pd.read_csv(f'{ROOT}/regret/{f}')
        except FileNotFoundError:
            continue
        fr = f'{ROOT}/regret/' + f.replace('_saa_long', '_robust_long')       # min-max plans, if aggregated
        if os.path.exists(fr):
            df = pd.concat([df, pd.read_csv(fr)], ignore_index=True)
        df = df[(df.status == 'OPTIMAL') | df.near_optimal]
        set_order(df)
        heat(df, 'regret', f'Regret of fixed plans, {"hard annual" if var == "hard" else "soft"} CO$_2$ cap', f'figR1_regret_{var}')
        m = metrics(df); m['variant'] = var; parts.append(m)
    ms = pd.concat(parts)
    ms.to_csv(f'{CACHE}/figR_metrics.csv', index=False)
    tradeoff(ms, 'figR2_expected_vs_worst')
    plan_mix(ms, 'figR3_plan_mix')
    # figR4 (wind CF of planning year vs regret) archived 2026-12-04: not significant once the windiest year is dropped
    W.rename('weight').to_csv(f'{CACHE}/figR_test_weights.csv')
    pd.set_option('display.width', 250)
    print(ms.round(2).to_string())
