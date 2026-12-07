#!/usr/bin/env python
"""MRI-ESM2-0 (CMIP6) -> ISO-NE hourly wind/solar CF, 2041-2060.

Usage: build_gcm.py LINE SSP MEMBER        LINE = 3hr | daily
       build_gcm.py --list                  print the task table (all combos found on disk)

LINE = 3hr   wind and air temperature from 3-hourly instantaneous uas/vas/tas;
             solar from daily-mean rsds (MRI-ESM2-0 has no 3-hourly rsds on disk).
LINE = daily wind from daily-mean sfcWind, solar from daily-mean rsds,
             temperature from daily-mean tas.

Steps (all per zone/technology, see README for the full description):
 1. read raw global files, crop, area-weight onto the zone's sites (bilinear
    weights of every site, averaged = fixed linear combination of grid cells)
 2. bias-correct against WTK/NSRDB 2007-2013 with QDM per calendar month,
    calibrated on the SAME member's CMIP6 historical run 2007-2013
 3. rebuild hours (3hr: linear in time; daily: analog day from 2007-2013 obs,
    rescaled to the corrected daily mean)
 4. CF: wind -> obs-derived zone-aggregate power curve; PV -> PV model
 5. model year = fixed UTC-05:00, Feb 29 removed after the shift, 8760 h
"""
import glob, json, os, re, sys, time
import numpy as np
import pandas as pd
import netCDF4 as nc

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *  # noqa

GCM = os.environ['ISONE_CMIP6']                       # holds MRI_ESN2_0_3hr/ and MRI_ESM2_0_daily/
H3 = f'{GCM}/MRI_ESN2_0_3hr'
DAY = f'{GCM}/MRI_ESM2_0_daily'
CMIP6_ALT = os.environ['ISONE_CMIP6_ALT']             # second CMIP6 location, <exp>_<member>/surface and /pressure_levels
MODEL = 'MRI-ESM2-0'
HIST_WIN = ('2006-12-31', '2014-01-02')
FUT_WIN = ('2040-12-31', '2061-01-02')
LAT_BOX, LON_BOX = (38.0, 50.0), (283.0, 296.5)
T0 = time.time()


def log(*a):
    print(f'[{time.time() - T0:7.0f}s]', *a, flush=True)


def span(f):
    m = re.search(r'_(\d{8})\d{0,4}-(\d{8})\d{0,4}\.nc$', f)
    return int(m.group(1)), int(m.group(2))      # YYYYMMDD ints (years > 2262 exist)


def pick(files, win):
    w0, w1 = int(win[0].replace('-', '')), int(win[1].replace('-', ''))
    fs = sorted(f for f in files if span(f)[0] <= w1 and span(f)[1] >= w0)
    if not fs:
        return []
    # require cover of the whole window
    if min(span(f)[0] for f in fs) > w0 or max(span(f)[1] for f in fs) < w1:
        return []
    return fs


def files_3hr(exp, mem, v, win):
    for vd in sorted(glob.glob(f'{H3}/{exp}/{mem}/3hr/{v}/gn/v*'), reverse=True):
        fs = pick(glob.glob(f'{vd}/*.nc'), win)
        if fs:
            return fs
    return []


def files_day(exp, mem, v, win):
    for loc in [DAY, f'{CMIP6_ALT}/{exp}_{mem}/surface']:
        fs = pick(glob.glob(f'{loc}/{v}_day_{MODEL}_{exp}_{mem}_gn_*.nc'), win)
        if fs:
            return fs
    return []


def files_plev(exp, mem, v, win):
    for loc in [f'{DAY}/plev/{exp}_{mem}', f'{CMIP6_ALT}/{exp}_{mem}/pressure_levels']:
        fs = pick(glob.glob(f'{loc}/{v}_day_{MODEL}_{exp}_{mem}_gn_*.nc'), win)
        if fs:
            return fs
    return []


def zone_from(files, v, win, keys, sites, lev=None, files_v=None):
    """Zone series for keys from raw files; if files_v given, v is wind speed from (ua|uas, va|vas)."""
    if files_v is not None:
        t, la, lo, u = read_var(files, v[0], win, lev)
        _, _, _, w = read_var(files_v, v[1], win, lev)
        a = np.sqrt(u ** 2 + w ** 2)
    else:
        t, la, lo, a = read_var(files, v, win, lev)
    return t, {k: zone_series(a, site_weights(la, lo, sites[sites.key == k].lat.values,
                                               sites[sites.key == k].lon.values)) for k in keys}


def daily_mean(t, x):
    s = pd.Series(x, index=t)
    return s.groupby(s.index.floor('D')).mean()


ROUGH_SSPS = {'ssp370'}          # SSPs whose 10 m wind carries the land-use roughness artifact
ROUGH_REF = ('ssp245', 'r1i1p1f1')  # reference SSP for the 10 m / 850 hPa ratio


def _ratio_by_year(line, exp, mem, sites, keys):
    """Annual R = mean 10 m speed / mean 850 hPa speed per key, 2041-2060, 5-yr running mean."""
    win = FUT_WIN
    tp, p = zone_from(files_plev(exp, mem, 'ua', win), ('ua', 'va'), win, keys, sites,
                      lev=85000.0, files_v=files_plev(exp, mem, 'va', win))
    if line == '3hr':
        ts, s = zone_from(files_3hr(exp, mem, 'uas', win), ('uas', 'vas'), win, keys, sites,
                          files_v=files_3hr(exp, mem, 'vas', win))
    else:
        ts, s = zone_from(files_day(exp, mem, 'sfcWind', win), 'sfcWind', win, keys, sites)
    yrs = np.arange(2041, 2061)
    out = {}
    for k in keys:
        sd, pd_ = daily_mean(ts, s[k]), daily_mean(tp, p[k])
        ry = np.array([sd[sd.index.year == y].mean() / pd_[pd_.index.year == y].mean() for y in yrs])
        out[k] = pd.Series(ry, index=yrs).rolling(5, center=True, min_periods=1).mean()
    return out


def roughness_factor(line, ssp, mem, sites, _unused=None):
    """Remove the land-use roughness artifact in MRI-ESM2-0 ssp370 10 m wind.
    Only for ssp370 and only onshore keys (offshore and all other SSPs: k = 1).
    k_y = R_ref,y / R_ssp370,y with R = 10 m / 850 hPa speed ratio and the reference
    = ssp245 r1 in the same year, so boundary-layer changes common to all scenarios are kept."""
    ones = {k: {y: 1.0 for y in range(2040, 2062)} for k in WIND_KEYS}
    if ssp not in ROUGH_SSPS:
        return ones, {'applied': False}
    on = [k for k in WIND_KEYS if 'onshore' in k]
    r_s = _ratio_by_year(line, ssp, mem, sites, on)
    r_r = _ratio_by_year(line, *ROUGH_REF, sites, on)
    info = {'applied': True, 'reference': '/'.join(ROUGH_REF), 'keys': on}
    for k in on:
        ky = (r_r[k] / r_s[k]).to_dict(); ky[2040] = ky[2041]; ky[2061] = ky[2060]
        ones[k] = {int(y): float(v) for y, v in ky.items()}
        info[k] = {f'k_{y}': round(ones[k][y], 4) for y in (2041, 2050, 2060)}
    return ones, info


NEED = {'3hr': {'3hr': ['uas', 'vas', 'tas'], 'day': ['rsds']},
        'daily': {'3hr': [], 'day': ['sfcWind', 'rsds', 'tas']}}


def sources(line, ssp, mem):
    """dict (period, freq, var) -> file list, or missing list."""
    src, miss = {}, []
    for per, exp, win in (('hist', 'historical', HIST_WIN), ('fut', ssp, FUT_WIN)):
        for freq, vs in NEED[line].items():
            for v in vs:
                fs = (files_3hr if freq == '3hr' else files_day)(exp, mem, v, win)
                if fs:
                    src[(per, freq, v)] = fs
                else:
                    miss.append(f'{exp} {mem} {freq} {v} {win[0][:4]}-{win[1][:4]}')
    return src, miss


SSPS = ['ssp119', 'ssp126', 'ssp245', 'ssp370', 'ssp434', 'ssp460', 'ssp534-over', 'ssp585']


def task_table():
    rows = []
    for line in ['3hr', 'daily']:
        for s in SSPS:
            for r in range(1, 6):
                mem = f'r{r}i1p1f1'
                _, miss = sources(line, s, mem)
                rows.append((line, s, mem, ';'.join(miss)))
    return pd.DataFrame(rows, columns=['line', 'ssp', 'member', 'missing'])


# ------------------------------------------------------------ reading
def read_var(files, v, win, lev=None):
    """Return times (DatetimeIndex, naive UTC), lat, lon, data[t, y, x] (box)."""
    w0, w1 = pd.Timestamp(win[0]), pd.Timestamp(win[1])
    ts, arrs = [], []
    lat = lon = None
    for f in files:
        with nc.Dataset(f) as d:
            la, lo = d['lat'][:].data, d['lon'][:].data
            iy = np.where((la >= LAT_BOX[0]) & (la <= LAT_BOX[1]))[0]
            ix = np.where((lo >= LON_BOX[0]) & (lo <= LON_BOX[1]))[0]
            tv = d['time']
            cal = getattr(tv, 'calendar', 'standard')
            assert cal in ('proleptic_gregorian', 'gregorian', 'standard'), cal
            t = nc.num2date(tv[:], tv.units, cal, only_use_cftime_datetimes=False,
                            only_use_python_datetimes=True)
            t = pd.DatetimeIndex(t)
            it = np.where((t >= w0) & (t <= w1))[0]
            if len(it) == 0:
                continue
            if lev is None:
                x = d[v][it[0]:it[-1] + 1, iy[0]:iy[-1] + 1, ix[0]:ix[-1] + 1]
            else:
                il = int(np.where(np.isclose(d['plev'][:], lev))[0][0])
                x = d[v][it[0]:it[-1] + 1, il, iy[0]:iy[-1] + 1, ix[0]:ix[-1] + 1]
            x = np.ma.filled(x.astype(np.float64), np.nan)
            ts.append(t[it]); arrs.append(x)
            lat, lon = la[iy], lo[ix]
    t = ts[0].append(ts[1:]) if len(ts) > 1 else ts[0]
    a = np.concatenate(arrs)
    o = np.argsort(t.values, kind='stable')
    t, a = t[o], a[o]
    keep = ~t.duplicated()
    t, a = t[keep], a[keep]
    assert not np.isnan(a).any(), (v, files[0])
    return t, lat, lon, a


def site_weights(lat, lon, slat, slon):
    """Mean bilinear weight over the sites -> (ny, nx) weights summing to 1."""
    W = np.zeros((len(lat), len(lon)))
    slon = np.mod(slon, 360)
    for a, b in zip(slat, slon):
        i = np.searchsorted(lat, a) - 1
        j = np.searchsorted(lon, b) - 1
        fy = (a - lat[i]) / (lat[i + 1] - lat[i])
        fx = (b - lon[j]) / (lon[j + 1] - lon[j])
        W[i, j] += (1 - fy) * (1 - fx); W[i + 1, j] += fy * (1 - fx)
        W[i, j + 1] += (1 - fy) * fx; W[i + 1, j + 1] += fy * fx
    return W / W.sum()


def zone_series(a, W):
    return np.tensordot(a, W, axes=([1, 2], [0, 1]))


def to_hourly(t_inst, x, hours):
    """Instantaneous 3-hourly -> hourly mean of [h, h+1): linear at h+30 min."""
    xi = (t_inst.values - np.datetime64('2000-01-01')) / np.timedelta64(1, 'm')
    xo = ((hours + pd.Timedelta(minutes=30)).values - np.datetime64('2000-01-01')) / np.timedelta64(1, 'm')
    assert xo.min() >= xi.min() and xo.max() <= xi.max()
    return np.interp(xo, xi, x)


# ------------------------------------------------------------ analog days
def analog_days(target, obs_daily, obs_doy, tgt_doy, half=15):
    """For every target day pick the obs day (+-half days of year) with the
    nearest standardised multi-zone vector. Returns index into obs days."""
    sd = obs_daily.std(0)
    sd[sd == 0] = 1
    O, T = obs_daily / sd, target / sd
    out = np.empty(len(T), int)
    for k in range(len(T)):
        dd = np.abs(obs_doy - tgt_doy[k])
        dd = np.minimum(dd, 365 - dd)
        c = np.where(dd <= half)[0]
        out[k] = c[np.argmin(((O[c] - T[k]) ** 2).sum(1))]
    return out


WB = float(os.environ.get("ANALOG_WB", 1.0))   # weight of the day-boundary continuity term


def analog_days_seq(target, obs_daily, obs_doy, tgt_doy, U_obs_h, u_tgt, u_obs_d, half=15):
    """Like analog_days, chosen day by day with an extra cost for the jump between the
    previous day's last (rescaled) hour and the candidate's first (rescaled) hour."""
    sd = obs_daily.std(0); sd[sd == 0] = 1
    O, T = obs_daily / sd, target / sd
    su = U_obs_h.std(0)
    first, last = U_obs_h[0::24], U_obs_h[23::24]
    out = np.empty(len(T), int)
    prev = None
    for k in range(len(T)):
        dd = np.abs(obs_doy - tgt_doy[k]); dd = np.minimum(dd, 365 - dd)
        c = np.where(dd <= half)[0]
        cost = ((O[c] - T[k]) ** 2).sum(1)
        if prev is not None:
            f = first[c] * u_tgt[k] / np.maximum(u_obs_d[c], 1e-3)
            cost = cost + WB * (((f - prev) / su) ** 2).sum(1)
        out[k] = c[np.argmin(cost)]
        prev = last[out[k]] * u_tgt[k] / np.maximum(u_obs_d[out[k]], 1e-3)
    return out


XF = 3   # crossfade half-width (h) at each UTC-day boundary


def crossfade(col, ai, nobs_days):
    """Hourly series built from analog days with a +-XF h crossfade at every day
    boundary: near the end of day d blend in the obs day preceding the next analog,
    near the start of day d blend in the obs day following the previous analog.
    Both blends are real continuous obs sequences, so the seam disappears."""
    n = len(ai)
    hr = np.tile(np.arange(24), n)
    d = np.repeat(np.arange(n), 24)
    own = col[ai[d] * 24 + hr]
    out = own.copy()
    end = (hr >= 24 - XF) & (d < n - 1)
    alt_day = np.clip(ai[np.minimum(d + 1, n - 1)] - 1, 0, nobs_days - 1)
    w = (hr - (24 - XF) + 0.5) / (2 * XF)
    out[end] = (1 - w[end]) * own[end] + w[end] * col[alt_day[end] * 24 + hr[end]]
    beg = (hr < XF) & (d > 0)
    alt_day = np.clip(ai[np.maximum(d - 1, 0)] + 1, 0, nobs_days - 1)
    w = (XF - hr - 0.5) / (2 * XF)
    out[beg] = (1 - w[beg]) * own[beg] + w[beg] * col[alt_day[beg] * 24 + hr[beg]]
    return out


def smooth_daily(r):
    """Daily factor -> hourly, linear between day centres (hour 11.5) instead of a step."""
    n = len(r)
    xc = np.arange(n) * 24 + 11.5
    return np.interp(np.arange(n * 24), xc, r)


def main(line, ssp, mem):
    src, miss = sources(line, ssp, mem)
    if miss:
        raise SystemExit(f'MISSING for {line} {ssp} {mem}: {miss}')
    outroot = f'{ROOT}/{line}/{MODEL}/{ssp}/{mem}'
    os.makedirs(outroot, exist_ok=True)

    obs = pd.read_parquet(f'{OBS_DIR}/obs_hourly_2007_2013.parquet')
    sites = pd.read_parquet(f'{OBS_DIR}/sites.parquet')
    curves = json.load(open(f'{OBS_DIR}/wind_curves.json'))
    oh = pd.DatetimeIndex(obs.time_utc)
    oday = oh.floor('D')
    obs_days = pd.DatetimeIndex(oday.unique())
    assert len(obs_days) == 2557 and (oday.value_counts() == 24).all()
    odoy = np.minimum(obs_days.dayofyear.values, 365)

    def obs_daily(col):
        return obs[col].values.reshape(-1, 24).mean(1)

    fut_days = pd.date_range('2041-01-01', '2061-01-01', freq='D')
    fut_hours = pd.date_range('2041-01-01 00:00', '2061-01-01 23:00', freq='h')
    fdoy = np.minimum(fut_days.dayofyear.values, 365)

    # cs climatology by (doy, hour) for the target-day night mask / cap
    cs_clim = {}
    for k in PV_KEYS:
        c = pd.DataFrame({'d': np.minimum(oh.dayofyear, 365), 'h': oh.hour, 'v': obs[f'CS_{k}'].values})
        cs_clim[k] = c.groupby(['d', 'h']).v.mean().unstack().values      # 365 x 24

    meta = {'model': MODEL, 'ssp': ssp, 'member': mem, 'line': line,
            'historical_member_for_bias_correction': mem,
            'sources': {f'{p}/{fr}/{v}': [os.path.basename(f) for f in fs] for (p, fr, v), fs in src.items()},
            'source_dirs': sorted({os.path.dirname(f) for fs in src.values() for f in fs})}

    def zser(per, fr, v, keys):
        win = HIST_WIN if per == 'hist' else FUT_WIN
        if fr == '3hr' and v == 'ws':
            t, la, lo, u = read_var(src[(per, '3hr', 'uas')], 'uas', win)
            _, _, _, vv = read_var(src[(per, '3hr', 'vas')], 'vas', win)
            a = np.sqrt(u ** 2 + vv ** 2)
        else:
            t, la, lo, a = read_var(src[(per, fr, v)], v, win)
        out = {}
        for k in keys:
            s = sites[sites.key == k]
            out[k] = zone_series(a, site_weights(la, lo, s.lat.values, s.lon.values))
        return t, out

    res_h = {}            # key -> hourly future series (UTC fut_hours)
    # ---------------- daily-mean rsds (both lines) -> QDM
    th, gh = zser('hist', 'day', 'rsds', PV_KEYS)
    tf, gf = zser('fut', 'day', 'rsds', PV_KEYS)
    th_d, tf_d = th.floor('D'), tf.floor('D')
    hsel = th_d.isin(obs_days); fsel = tf_d.isin(fut_days)
    assert hsel.sum() == len(obs_days) and fsel.sum() == len(fut_days)
    g_corr = {}
    for k in PV_KEYS:
        g_corr[k] = qdm_monthly(obs_daily(f'GHI_{k}'), obs_days.month.values,
                                gh[k][hsel], obs_days.month.values,
                                gf[k][fsel], fut_days.month.values, 'mult')
    cs_day_obs = {k: obs_daily(f'CS_{k}') for k in PV_KEYS}
    cs_day_tgt = {k: cs_clim[k][fdoy - 1].mean(1) for k in PV_KEYS}
    kt_t = np.column_stack([g_corr[k] / np.maximum(cs_day_tgt[k], 1) for k in PV_KEYS])
    kt_o = np.column_stack([obs_daily(f'GHI_{k}') / np.maximum(cs_day_obs[k], 1) for k in PV_KEYS])

    # ---------------- wind
    kfac, kinfo = roughness_factor(line, ssp, mem, sites, None)
    meta['roughness_correction'] = kinfo
    if line == '3hr':
        tw_h, uh = zser('hist', '3hr', 'ws', WIND_KEYS)
        tw_f, uf = zser('fut', '3hr', 'ws', WIND_KEYS)
        for k in WIND_KEYS:
            hh = to_hourly(tw_h, uh[k], oh)
            ff = to_hourly(tw_f, uf[k], fut_hours) * np.vectorize(kfac[k].get)(fut_hours.year.values)
            go, gf_ = oh.month.values * 100 + oh.hour.values, fut_hours.month.values * 100 + fut_hours.hour.values
            res_h[f'U_{k}'] = qdm_monthly(obs[f'U_{k}'].values, go, hh, go, ff, gf_, 'mult')
        u_day_t = np.column_stack([res_h[f'U_{k}'].reshape(-1, 24).mean(1) for k in WIND_KEYS])
        # 3-hourly tas -> hourly, additive QDM vs NSRDB T
        tt_h, Th = zser('hist', '3hr', 'tas', PV_KEYS)
        tt_f, Tf = zser('fut', '3hr', 'tas', PV_KEYS)
        for k in PV_KEYS:
            hh = to_hourly(tt_h, Th[k] - 273.15, oh)
            ff = to_hourly(tt_f, Tf[k] - 273.15, fut_hours)
            res_h[f'T_{k}'] = qdm_monthly(obs[f'T_{k}'].values, oh.month.values, hh, oh.month.values,
                                          ff, fut_hours.month.values, 'add')
    else:
        th2, uh = zser('hist', 'day', 'sfcWind', WIND_KEYS)
        tf2, uf = zser('fut', 'day', 'sfcWind', WIND_KEYS)
        h2 = th2.floor('D').isin(obs_days); f2 = tf2.floor('D').isin(fut_days)
        assert h2.sum() == len(obs_days) and f2.sum() == len(fut_days)
        u_day_t = np.column_stack([qdm_monthly(obs_daily(f'U_{k}'), obs_days.month.values, uh[k][h2], obs_days.month.values,
                                     uf[k][f2] * np.vectorize(kfac[k].get)(fut_days.year.values),
                                     fut_days.month.values, 'mult') for k in WIND_KEYS])
        th3, Th = zser('hist', 'day', 'tas', PV_KEYS)
        tf3, Tf = zser('fut', 'day', 'tas', PV_KEYS)
        h3 = th3.floor('D').isin(obs_days); f3 = tf3.floor('D').isin(fut_days)
        T_day_t = {k: qdm_monthly(obs_daily(f'T_{k}'), obs_days.month.values, Th[k][h3] - 273.15,
                                  obs_days.month.values, Tf[k][f3] - 273.15, fut_days.month.values, 'add')
                   for k in PV_KEYS}

    # ---------------- analog days (joint solar + wind vector keeps co-variability)
    u_day_o = np.column_stack([obs_daily(f'U_{k}') for k in WIND_KEYS])
    if line == 'daily':
        U_obs_h = np.column_stack([obs[f'U_{k}'].values for k in WIND_KEYS])
        ai = analog_days_seq(np.c_[kt_t, u_day_t], np.c_[kt_o, u_day_o], odoy, fdoy,
                             U_obs_h, u_day_t, u_day_o)
    else:
        ai = analog_days(np.c_[kt_t, u_day_t], np.c_[kt_o, u_day_o], odoy, fdoy)
    meta['analog_obs_days_unique'] = int(len(np.unique(ai)))
    hix = (ai[:, None] * 24 + np.arange(24)[None, :]).ravel()        # obs hour index per future hour
    tgt_doy_h = np.repeat(fdoy, 24); tgt_hr = fut_hours.hour.values
    for j, k in enumerate(PV_KEYS):
        go = obs[f'GHI_{k}'].values[hix]
        gdo = obs_daily(f'GHI_{k}')[ai]
        cs_t = cs_clim[k][tgt_doy_h - 1, tgt_hr]
        scale = np.repeat(g_corr[k] / np.maximum(gdo, 1e-6), 24)
        g = np.where(np.repeat(gdo, 24) > 1.0, go * scale, np.repeat(kt_t[:, j], 24) * cs_t)
        res_h[f'GHI_{k}'] = np.clip(np.minimum(g, 1.1 * cs_t), 0, None)
        if line == 'daily':
            To = crossfade(obs[f'T_{k}'].values, ai, len(obs_days))
            res_h[f'T_{k}'] = To + smooth_daily(T_day_t[k] - obs_daily(f'T_{k}')[ai])
    if line == 'daily':
        for j, k in enumerate(WIND_KEYS):
            uo = crossfade(obs[f'U_{k}'].values, ai, len(obs_days))
            r = u_day_t[:, j] / np.maximum(obs_daily(f'U_{k}')[ai], 1e-3)
            u = uo * smooth_daily(r)
            for _ in range(4):     # pull daily means back to the QDM target, smoothly
                u = u * smooth_daily(u_day_t[:, j] / np.maximum(u.reshape(-1, 24).mean(1), 1e-3))
            res_h[f'U_{k}'] = u

    # ---------------- CF
    tmid = fut_hours + pd.Timedelta(minutes=30)
    cf = {}
    for k in WIND_KEYS:
        c = curves[k]
        cf[k] = np.interp(res_h[f'U_{k}'], c['u'], c['cf'])
    for k in PV_KEYS:
        c = curves[k]
        cf[k] = pv_cf(tmid, c['lat'], c['lon'], res_h[f'GHI_{k}'], res_h[f'T_{k}'])
    for k in cf:
        assert np.isfinite(cf[k]).all() and cf[k].min() >= 0 and cf[k].max() <= 1, k

    # ---------------- write per model year
    base = pd.read_csv(f'{BASE_CASE}/system/availability_1.csv')
    bm = base.mean()
    colmap = {}
    for z in ZONES:
        colmap[f'{z}_onshore_wind_turbine_1'] = (f'{z}_onshore_wind', 1.0)
        colmap[f'{z}_solar_photovoltaic_1'] = (f'{z}_utility_pv', 1.0)
    for z in OFFSHORE_BOX:
        colmap[f'{z}_offshore_wind_turbine_1'] = (f'{z}_offshore_wind', 1.0)
    for c in base.columns:
        z = c[:3]
        if 'landbasedwind' in c:
            colmap[c] = (f'{z}_onshore_wind', bm[c] / bm[f'{z}_onshore_wind_turbine_1'])
        elif 'utilitypv' in c or 'distributed_generation' in c:
            colmap[c] = (f'{z}_utility_pv', bm[c] / bm[f'{z}_solar_photovoltaic_1'])
    meta['availability_column_map'] = {c: {'curve': k, 'scale': round(float(s), 6)} for c, (k, s) in colmap.items()}
    meta['availability_kept_from_baseline'] = [c for c in base.columns if c not in colmap and c != 'Time_Index']

    fh = pd.Series(np.arange(len(fut_hours)), index=fut_hours)
    annual = []
    for y in FUT_YEARS:
        idx = fh[local_year_hours_utc(y)].values
        assert len(idx) == 8760
        d = f'{outroot}/{y}'
        os.makedirs(d, exist_ok=True)
        long = []
        for z, tech in CURVES:
            v = cf[f'{z}_{tech}'][idx]
            long.append(pd.DataFrame({'Time_Index': np.arange(1, 8761), 'zone': z,
                                      'technology': tech, 'capacity_factor': v}))
            annual.append((y, z, tech, v.mean()))
        L = pd.concat(long).sort_values(['Time_Index', 'zone', 'technology'], kind='stable')
        L.to_csv(f'{d}/wind_solar_cf.csv', index=False, float_format='%.6f', encoding='utf-8')
        av = base.copy()
        for c, (k, s) in colmap.items():
            av[c] = np.clip(cf[k][idx] * s, 0, 1)
        av.to_csv(f'{d}/availability_1.csv', index=False, float_format='%.6f')
    pd.DataFrame(annual, columns=['year', 'zone', 'technology', 'mean_cf']).to_csv(
        f'{outroot}/annual_mean_cf.csv', index=False, float_format='%.6f')
    json.dump(meta, open(f'{outroot}/meta.json', 'w'), indent=1)
    log('done', line, ssp, mem)


if __name__ == '__main__':
    if sys.argv[1] == '--list':
        tt = task_table()
        tt.to_csv(f'{ROOT}/task_table.csv', index=False)
        ok = tt[tt.missing == '']
        ok[['line', 'ssp', 'member']].to_csv(f'{ROOT}/tasks_ok.tsv', sep='\t', index=False, header=False)
        print(tt.assign(ok=tt.missing == '').groupby(['line', 'ssp']).ok.sum().to_string())
        print('total ok', len(ok))
    else:
        main(*sys.argv[1:4])
