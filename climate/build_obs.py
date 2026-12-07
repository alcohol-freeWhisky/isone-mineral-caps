#!/usr/bin/env python
"""Historical reference for the bias correction (2007-2013, UTC hourly).

WTK 4 km (100/200 m wind) and NSRDB (GHI, clear-sky GHI, air temperature)
-> zone/technology series for ISO-NE:
  * onshore wind: windiest 20 % of land 4 km cells in each state, site power
    curve, zone mean of site CF; zone-mean 100 m speed
  * offshore wind (MA1, RI1): all 4 km cells in the wind energy area box,
    150 m hub speed by power law from 100/200 m
  * utility PV: all NSRDB land sites in each state, zone-mean GHI / T, PV model
Outputs in obs_reference/: obs_hourly_2007_2013.parquet, sites.parquet,
wind_curves.json, obs_summary.csv.
"""
import glob, json, os, sys, time
from multiprocessing import Pool
import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from scipy.spatial import cKDTree

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *  # noqa

os.makedirs(OBS_DIR, exist_ok=True)
SCR = f'{OBS_DIR}/_tmp'
os.makedirs(SCR, exist_ok=True)
T0 = time.time()


def log(*a):
    print(f'[{time.time() - T0:7.0f}s]', *a, flush=True)


def year_hours(y):
    return pd.date_range(f'{y}-01-01 00:00', f'{y}-12-31 23:00', freq='h', tz='UTC')


# ------------------------------------------------------------ site selection
wmeta = pd.read_parquet(f'{WTK4}/wtk_isone4km_meta.parquet')
assert wmeta.site_id.is_unique
SID2ROW = np.full(wmeta.site_id.max() + 1, -1, int)
SID2ROW[wmeta.site_id.values] = np.arange(len(wmeta))
nmeta = pd.read_parquet(f'{NSRDB}/nsrdb_isone_2007_meta.parquet')
nmeta['state'] = nmeta.state.apply(lambda s: s.decode('utf8') if isinstance(s, bytes) else str(s))
nmeta['zone'] = nmeta.state.map(STATE)
for y in OBS_YEARS[1:]:
    m = pd.read_parquet(f'{NSRDB}/nsrdb_isone_{y}_meta.parquet', columns=['site_id'])
    assert (m.site_id.values == nmeta.site_id.values).all(), y

coslat = np.cos(np.deg2rad(44.0))
tree = cKDTree(np.c_[nmeta.latitude.values, nmeta.longitude.values * coslat])
d, j = tree.query(np.c_[wmeta.latitude.values, wmeta.longitude.values * coslat])
wmeta['zone_land'] = np.where(d < 0.04, nmeta.zone.values[j], None)
wmeta['offshore_zone'] = None
for z, (la0, la1, lo0, lo1) in OFFSHORE_BOX.items():
    s = (wmeta.latitude.between(la0, la1) & wmeta.longitude.between(lo0, lo1)
         & wmeta.zone_land.isna())
    wmeta.loc[s, 'offshore_zone'] = z
cand = np.where(wmeta.zone_land.notna() | wmeta.offshore_zone.notna())[0]
log('WTK candidate cells', len(cand), 'offshore', wmeta.offshore_zone.notna().sum())


def wtk_year(y):
    """ws100 (and ws200 for offshore) for candidate cells, one year."""
    nt = len(year_hours(y))
    out = {}
    for var in ['100m', '200m']:
        u = np.full((nt, len(wmeta)), np.nan, np.float32)
        v = np.full((nt, len(wmeta)), np.nan, np.float32)
        for comp, arr in (('u', u), ('v', v)):
            fs = sorted(glob.glob(f'{WTK4}/wtk_isone4km_{y}_{comp}_{var}_part_*.parquet'))
            assert fs, (y, comp, var)
            for f in fs:
                t = pq.read_table(f).to_pandas()
                sid = SID2ROW[t.site_id.values]
                assert (sid >= 0).all()
                ti = ((t.timestamp.values - np.datetime64(f'{y}-01-01T00:00'))
                      // np.timedelta64(1, 'h')).astype(int)
                arr[ti, sid] = t[f'{comp}_{var}'].values
        ws = np.sqrt(u ** 2 + v ** 2)
        out[var] = ws
    np.save(f'{SCR}/ws100_{y}.npy', out['100m'])
    off = np.where(wmeta.offshore_zone.notna())[0]
    np.save(f'{SCR}/ws200off_{y}.npy', out['200m'][:, off])
    return y, int(np.isnan(out['100m'][:, cand]).sum())


def nsrdb_year(y):
    """Zone-mean hourly GHI (hourly mean from :00 instants), clear-sky GHI, T."""
    hrs = year_hours(y)
    nt = len(hrs)
    zs = {z: np.where(nmeta.zone.values == z)[0] for z in ZONES}
    pos = {sid: i for i, sid in enumerate(nmeta.site_id.values)}
    acc = {z: np.zeros((3, nt)) for z in ZONES}
    cnt = {z: np.zeros(nt) for z in ZONES}
    keep = set(nmeta.site_id.values[nmeta.zone.notna().values])
    for f in sorted(glob.glob(f'{NSRDB}/nsrdb_isone_{y}_part_*.parquet')):
        t = pq.read_table(f, columns=['site_id', 'timestamp', 'ghi', 'clearsky_ghi', 'air_temperature']).to_pandas()
        t = t[t.site_id.isin(keep)]
        if t.empty:
            continue
        ti = ((t.timestamp.values - np.datetime64(f'{y}-01-01T00:00')) // np.timedelta64(1, 'h')).astype(int)
        zz = nmeta.zone.values[[pos[s] for s in t.site_id.values]]
        for z in ZONES:
            s = zz == z
            if s.any():
                for k, c in enumerate(['ghi', 'clearsky_ghi', 'air_temperature']):
                    np.add.at(acc[z][k], ti[s], t[c].values[s])
                np.add.at(cnt[z], ti[s], 1)
    res = {}
    for z in ZONES:
        assert cnt[z].min() == cnt[z].max() == len(zs[z]), (y, z, cnt[z].min(), cnt[z].max(), len(zs[z]))
        g, cs, ta = acc[z] / cnt[z]
        res[z] = (g, cs, ta)
    return y, res


if __name__ == '__main__':
    with Pool(7) as p:
        for y, nn in p.imap_unordered(wtk_year, OBS_YEARS):
            log('WTK', y, 'NaN in candidates:', nn)
    with Pool(7) as p:
        nsr = dict(p.map(nsrdb_year, OBS_YEARS))
    log('NSRDB done')

    hrs = pd.DatetimeIndex(np.concatenate([year_hours(y) for y in OBS_YEARS]))
    ws100 = np.concatenate([np.load(f'{SCR}/ws100_{y}.npy', mmap_mode='r')[:, cand] for y in OBS_YEARS])
    off = np.where(wmeta.offshore_zone.notna())[0]
    ws200 = np.concatenate([np.load(f'{SCR}/ws200off_{y}.npy') for y in OBS_YEARS])
    mean_ws = pd.Series(np.nanmean(ws100, axis=0), index=cand)

    rows, obs = [], {'time_utc': hrs.tz_convert(None)}
    curves = {}
    for z in ZONES:
        land = cand[wmeta.zone_land.values[cand] == z]
        thr = mean_ws[land].quantile(1 - ONSHORE_TOP_FRAC)
        sel = land[mean_ws[land].values >= thr]
        ci = np.searchsorted(cand, sel)
        ws = ws100[:, ci]
        assert not np.isnan(ws).any(), z
        key = f'{z}_onshore_wind'
        obs[f'U_{key}'] = ws.mean(1)
        obs[f'CF_{key}'] = turbine_cf(ws).mean(1)
        for s in sel:
            rows.append((key, int(wmeta.site_id.iat[s]), wmeta.latitude.iat[s], wmeta.longitude.iat[s], mean_ws[s]))
    for z in OFFSHORE_BOX:
        sel = np.where(wmeta.offshore_zone.values == z)[0]
        oi = np.searchsorted(off, sel)
        ci = np.searchsorted(cand, sel)
        hub = hub_offshore(ws100[:, ci], ws200[:, oi])
        assert not np.isnan(hub).any(), z
        key = f'{z}_offshore_wind'
        obs[f'U_{key}'] = hub.mean(1)
        obs[f'CF_{key}'] = turbine_cf(hub, offshore=True).mean(1)
        for s in sel:
            rows.append((key, int(wmeta.site_id.iat[s]), wmeta.latitude.iat[s], wmeta.longitude.iat[s], mean_ws[s]))
    for key in WIND_KEYS:
        x, yv = empirical_curve(obs[f'U_{key}'], obs[f'CF_{key}'])
        curves[key] = {'u': x.tolist(), 'cf': yv.tolist()}

    tmid = hrs.tz_convert(None) + pd.Timedelta(minutes=30)
    for z in ZONES:
        g = np.concatenate([nsr[y][z][0] for y in OBS_YEARS])
        cs = np.concatenate([nsr[y][z][1] for y in OBS_YEARS])
        ta = np.concatenate([nsr[y][z][2] for y in OBS_YEARS])
        # hourly mean over [t, t+1) from instants at t and t+1
        gm = 0.5 * (g + np.r_[g[1:], g[-1]])
        csm = 0.5 * (cs + np.r_[cs[1:], cs[-1]])
        tam = 0.5 * (ta + np.r_[ta[1:], ta[-1]])
        sz = nmeta[nmeta.zone == z]
        lat, lon = sz.latitude.mean(), sz.longitude.mean()
        key = f'{z}_utility_pv'
        obs[f'GHI_{key}'], obs[f'CS_{key}'], obs[f'T_{key}'] = gm, csm, tam
        obs[f'CF_{key}'] = pv_cf(tmid, lat, lon, gm, tam)
        for _, r in sz.iterrows():
            rows.append((key, int(r.site_id), r.latitude, r.longitude, np.nan))
        curves[key] = {'lat': float(lat), 'lon': float(lon)}

    df = pd.DataFrame(obs)
    df.to_parquet(f'{OBS_DIR}/obs_hourly_2007_2013.parquet')
    pd.DataFrame(rows, columns=['key', 'site_id', 'lat', 'lon', 'mean_ws100']).to_parquet(f'{OBS_DIR}/sites.parquet')
    json.dump(curves, open(f'{OBS_DIR}/wind_curves.json', 'w'), indent=1)

    base = pd.read_csv(f'{BASE_CASE}/system/availability_1.csv')
    bcol = {f'{z}_onshore_wind': f'{z}_onshore_wind_turbine_1' for z in ZONES}
    bcol.update({f'{z}_utility_pv': f'{z}_solar_photovoltaic_1' for z in ZONES})
    bcol.update({f'{z}_offshore_wind': f'{z}_offshore_wind_turbine_1' for z in OFFSHORE_BOX})
    summ = pd.DataFrame([(k, (df[f'CF_{k}']).mean(), base[bcol[k]].mean(),
                          len([r for r in rows if r[0] == k])) for k in bcol],
                        columns=['curve', 'obs_cf_2007_2013', 'baseline_model_cf', 'n_sites'])
    summ.to_csv(f'{OBS_DIR}/obs_summary.csv', index=False)
    log('\n' + summ.to_string())
    for f in glob.glob(f'{SCR}/*.npy'):
        os.remove(f)
    os.rmdir(SCR)
    log('done')
