#!/usr/bin/env python
"""Check every wind_solar_cf.csv / availability_1.csv against the delivery spec.
Writes $ISONE_CLIMATE/verify_report.csv and prints a summary; exit 1 on any failure."""
import glob, os, sys
import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT, CURVES, BASE_CASE, FUT_YEARS

base = pd.read_csv(f'{BASE_CASE}/system/availability_1.csv')
want = set(CURVES)
rows = []
tasks = pd.read_csv(f'{ROOT}/tasks_ok.tsv', sep='\t', header=None, names=['line', 'ssp', 'member'])
for _, t in tasks.iterrows():
    d0 = f'{ROOT}/{t.line}/MRI-ESM2-0/{t.ssp}/{t.member}'
    for y in FUT_YEARS:
        d = f'{d0}/{y}'
        err = []
        f = f'{d}/wind_solar_cf.csv'
        if not os.path.exists(f):
            rows.append((t.line, t.ssp, t.member, y, 'MISSING wind_solar_cf.csv')); continue
        raw = open(f, 'rb').read()
        try:
            raw.decode('utf-8')
        except UnicodeDecodeError:
            err.append('not utf-8')
        if not raw.startswith(b'Time_Index,zone,technology,capacity_factor\n'):
            err.append('header')
        L = pd.read_csv(f, dtype={'zone': str, 'technology': str})
        if len(L) != 122640: err.append(f'rows {len(L)}')
        if L.isna().any().any() or (L.capacity_factor.astype(str).str.lower() == 'nan').any(): err.append('NaN')
        if set(zip(L.zone, L.technology)) != want: err.append('curve set')
        if L.duplicated(['Time_Index', 'zone', 'technology']).any(): err.append('duplicates')
        if sorted(L.Time_Index.unique()) != list(range(1, 8761)): err.append('Time_Index')
        if L.groupby(['zone', 'technology']).size().ne(8760).any(): err.append('per-curve count')
        cf = L.capacity_factor
        if cf.min() < 0 or cf.max() > 1: err.append('range')
        dec = pd.Series(raw.decode().splitlines()[1:]).str.rsplit(',', n=1).str[1].str.split('.').str[1].str.len()
        if dec.min() < 6: err.append('decimals<6')
        a = f'{d}/availability_1.csv'
        if not os.path.exists(a):
            err.append('MISSING availability_1.csv')
        else:
            A = pd.read_csv(a)
            if list(A.columns) != list(base.columns) or len(A) != 8760: err.append('availability shape')
            elif A.isna().any().any() or A.iloc[:, 1:].min().min() < 0 or A.iloc[:, 1:].max().max() > 1: err.append('availability values')
            else:
                piv = L.pivot(index='Time_Index', columns=['zone', 'technology'], values='capacity_factor')
                for z in ['CT1', 'MA1', 'ME1', 'NH1', 'RI1', 'VT1']:
                    if np.abs(A[f'{z}_onshore_wind_turbine_1'].values - piv[(z, 'onshore_wind')].values).max() > 2e-6: err.append(f'avail {z} wind')
                    if np.abs(A[f'{z}_solar_photovoltaic_1'].values - piv[(z, 'utility_pv')].values).max() > 2e-6: err.append(f'avail {z} pv')
        rows.append((t.line, t.ssp, t.member, y, ';'.join(err) or 'OK'))
R = pd.DataFrame(rows, columns=['line', 'ssp', 'member', 'year', 'status'])
R.to_csv(f'{ROOT}/verify_report.csv', index=False)
print(R.groupby(['line', 'ssp']).status.apply(lambda s: f'{(s == "OK").sum()}/{len(s)}').to_string())
bad = R[R.status != 'OK']
print('FAIL rows:', len(bad)); print(bad.head(20).to_string())
sys.exit(1 if len(bad) else 0)
