"""Shared pieces for the ISO-NE CMIP6 -> hourly wind/solar CF pipeline.

Everything that both build_obs.py (historical WTK/NSRDB reference) and
build_gcm.py (MRI-ESM2-0 future) must do identically lives here, so the
historical reference and the future curves use the same PV model, power
curves, zone definitions and time conventions.
"""
import os
import numpy as np
import pandas as pd

ROOT = os.environ['ISONE_CLIMATE']                 # output root of this pipeline
OBS_DIR = f'{ROOT}/obs_reference'
WTK4 = os.environ['ISONE_WTK']                     # WIND Toolkit 4 km files, ISO-NE subset
NSRDB = os.environ['ISONE_NSRDB']                  # NSRDB hourly files, ISO-NE subset
BASE_CASE = os.environ['ISONE_BASE_CASE']          # PowerGenome case: its availability_1.csv gives the column layout, the hourly hydro,
                                                   # biomass and run-of-river profiles, and the wind/PV means used to scale each resource
OBS_YEARS = list(range(2007, 2014))          # WTK/NSRDB overlap with CMIP6 historical
FUT_YEARS = list(range(2041, 2061))          # 2041..2060 inclusive

ZONES = ['CT1', 'MA1', 'ME1', 'NH1', 'RI1', 'VT1']
STATE = {'Connecticut': 'CT1', 'Massachusetts': 'MA1', 'Maine': 'ME1',
         'New Hampshire': 'NH1', 'Rhode Island': 'RI1', 'Vermont': 'VT1'}
# Offshore wind energy areas (lat0, lat1, lon0, lon1). MA = Massachusetts WEA
# (south of Martha's Vineyard/Nantucket); RI = RI/MA WEA (Revolution/South Fork).
OFFSHORE_BOX = {'MA1': (40.75, 41.25, -70.75, -69.90),
                'RI1': (40.90, 41.40, -71.40, -70.75)}
ONSHORE_TOP_FRAC = 0.20   # onshore wind: windiest 20 % of land 4 km cells per state

# 14 curves in the order of the deliverable
CURVES = ([(z, 'onshore_wind') for z in ZONES] + [(z, 'utility_pv') for z in ZONES]
          + [('MA1', 'offshore_wind'), ('RI1', 'offshore_wind')])
WIND_KEYS = [f'{z}_onshore_wind' for z in ZONES] + ['MA1_offshore_wind', 'RI1_offshore_wind']
PV_KEYS = [f'{z}_utility_pv' for z in ZONES]

# ---------------------------------------------------------------- power curves
# Normalised turbine power curves (fraction of rating vs hub-height speed, m/s).
# Onshore: generic ~3-4 MW land-based IEC class II/III machine (rated ~12 m/s).
# Offshore: generic 12-15 MW machine (rated ~11.5 m/s). Cut-out 25 m/s.
PC_ON = np.array([[0, 0], [3, 0], [4, .04], [5, .10], [6, .18], [7, .29], [8, .43],
                  [9, .60], [10, .77], [11, .90], [12, .97], [12.5, 1], [25, 1], [25.01, 0], [40, 0]])
PC_OFF = np.array([[0, 0], [3, 0], [4, .05], [5, .11], [6, .20], [7, .31], [8, .46],
                   [9, .63], [10, .80], [11, .95], [11.5, 1], [25, 1], [25.01, 0], [40, 0]])
WIND_LOSS = 0.15          # availability + wake + electrical, applied to both
OFFSHORE_HUB = 150.0      # m; from WTK 100 m and 200 m by power law


def turbine_cf(ws, offshore=False):
    pc = PC_OFF if offshore else PC_ON
    return np.interp(ws, pc[:, 0], pc[:, 1]) * (1 - WIND_LOSS)


def hub_offshore(ws100, ws200):
    alpha = np.log(np.maximum(ws200, 0.1) / np.maximum(ws100, 0.1)) / np.log(2.0)
    alpha = np.clip(alpha, -0.1, 0.5)
    return ws100 * (OFFSHORE_HUB / 100.0) ** alpha


# ---------------------------------------------------------------- PV model
# Utility PV, single-axis N-S tracker (+-60 deg, backtracking GCR 0.35),
# DC/AC (ILR) 1.34, DC losses 14 %, inverter 96 %, gamma -0.35 %/C, NOCT 45 C,
# Erbs decomposition, isotropic sky, albedo 0.2. CF is AC output / AC rating.
ILR, DC_LOSS, INV_EFF, GAMMA, NOCT, ALBEDO, GCR, MAXROT = 1.34, 0.14, 0.96, -0.0035, 45.0, 0.2, 0.35, 60.0


def solar_position(t_utc, lat, lon):
    """t_utc: pandas DatetimeIndex (UTC, naive or aware). lat/lon in degrees.
    Returns (cos_zenith, zenith_rad, azimuth_rad_from_north_cw, I0 W/m2)."""
    t = pd.DatetimeIndex(t_utc)
    doy = t.dayofyear.values.astype(float)
    hr = t.hour.values + t.minute.values / 60.0
    g = 2 * np.pi / 365.0 * (doy - 1 + (hr - 12) / 24.0)
    eqt = 229.18 * (0.000075 + 0.001868 * np.cos(g) - 0.032077 * np.sin(g)
                    - 0.014615 * np.cos(2 * g) - 0.040849 * np.sin(2 * g))
    decl = (0.006918 - 0.399912 * np.cos(g) + 0.070257 * np.sin(g) - 0.006758 * np.cos(2 * g)
            + 0.000907 * np.sin(2 * g) - 0.002697 * np.cos(3 * g) + 0.00148 * np.sin(3 * g))
    tst = hr * 60 + eqt + 4 * lon
    ha = np.deg2rad(tst / 4 - 180)
    la = np.deg2rad(lat)
    cz = np.sin(la) * np.sin(decl) + np.cos(la) * np.cos(decl) * np.cos(ha)
    cz = np.clip(cz, -1, 1)
    z = np.arccos(cz)
    sz = np.maximum(np.sin(z), 1e-6)
    caz = (np.sin(decl) - np.sin(la) * cz) / (np.cos(la) * sz)
    az = np.arccos(np.clip(caz, -1, 1))
    az = np.where(ha > 0, 2 * np.pi - az, az)
    i0 = 1361.0 * (1 + 0.033 * np.cos(2 * np.pi * doy / 365.0))
    return cz, z, az, i0


def pv_cf(t_mid_utc, lat, lon, ghi, tair_c):
    """Hourly AC capacity factor. t_mid_utc = mid-point of each hour (UTC);
    ghi = hourly-mean GHI W/m2; tair_c = air temperature C."""
    cz, z, az, i0 = solar_position(t_mid_utc, lat, lon)
    ghi = np.where(cz > 0.0, np.maximum(ghi, 0.0), 0.0)
    czp = np.maximum(cz, 0.0436)                      # zenith <= 87.5 deg for decomposition
    kt = np.clip(ghi / (i0 * czp), 0, 1.0)
    fd = np.where(kt <= 0.22, 1 - 0.09 * kt,
                  np.where(kt <= 0.80, 0.9511 - 0.1604 * kt + 4.388 * kt ** 2 - 16.638 * kt ** 3 + 12.336 * kt ** 4,
                           0.165))
    dhi = ghi * fd
    dni = np.where(cz > 0.0436, (ghi - dhi) / czp, 0.0)
    dni = np.clip(dni, 0, 1100)
    # ideal tracker angle, axis N-S horizontal; positive = tilted toward west
    th = np.arctan2(-np.sin(z) * np.sin(az), np.maximum(cz, 1e-6))
    temp = np.abs(np.cos(th)) / GCR
    th = np.where((temp < 1) & (cz > 0), th - np.sign(th) * np.arccos(np.clip(temp, -1, 1)), th)
    th = np.clip(th, -np.deg2rad(MAXROT), np.deg2rad(MAXROT))
    caoi = np.clip(-np.sin(th) * np.sin(z) * np.sin(az) + np.cos(th) * cz, 0, 1)
    poa = dni * caoi + dhi * (1 + np.cos(th)) / 2 + ghi * ALBEDO * (1 - np.cos(th)) / 2
    tc = tair_c + poa / 800.0 * (NOCT - 20.0)
    pdc = poa / 1000.0 * (1 + GAMMA * (tc - 25.0))
    ac = np.minimum(pdc * ILR * (1 - DC_LOSS) * INV_EFF, 1.0)
    return np.clip(ac, 0, 1)


# ---------------------------------------------------------------- QDM
def qdm(obs, hist, fut, kind='mult', nq=200):
    """Quantile delta mapping (Cannon et al. 2015). Each argument is a 1-D
    array for one calendar month. Future quantile tau is taken within the
    future pool itself, so the GCM's projected change in every quantile is kept."""
    fut = np.asarray(fut, float)
    if fut.size == 0:
        return fut
    q = np.linspace(0, 1, nq + 1)
    qo, qh, qf = np.quantile(obs, q), np.quantile(hist, q), np.quantile(fut, q)
    tau = np.interp(fut, qf, q)                      # ties fine: monotone
    xo, xh = np.interp(tau, q, qo), np.interp(tau, q, qh)
    if kind == 'add':
        return xo + (fut - xh)
    ratio = np.where(xh > 1e-3, fut / np.maximum(xh, 1e-3), 1.0)
    return np.maximum(xo * ratio, 0.0)


def qdm_monthly(obs, obs_month, hist, hist_month, fut, fut_month, kind='mult'):
    """QDM separately in every group (calendar month, or month x hour)."""
    out = np.empty(len(fut))
    for m in np.unique(fut_month):
        i = fut_month == m
        out[i] = qdm(obs[obs_month == m], hist[hist_month == m], fut[i], kind)
    return out


# ---------------------------------------------------------------- time axis
def local_year_hours_utc(year):
    """UTC start time of every hour of the model year (fixed UTC-05:00, no DST),
    Feb 29 removed after the time-zone shift. Returns DatetimeIndex (8760)."""
    loc = pd.date_range(f'{year}-01-01 00:00', f'{year}-12-31 23:00', freq='h')
    loc = loc[~((loc.month == 2) & (loc.day == 29))]
    assert len(loc) == 8760
    return loc + pd.Timedelta(hours=5)


def empirical_curve(u, cf, step=0.25):
    """Monotone zone-aggregate power curve CF = f(zone-mean speed) from obs."""
    edges = np.arange(0, np.nanmax(u) + step, step)
    idx = np.digitize(u, edges) - 1
    xs, ys = [], []
    for k in range(len(edges)):
        s = idx == k
        if s.sum() >= 5:
            xs.append(u[s].mean()); ys.append(cf[s].mean())
    xs, ys = np.array(xs), np.maximum.accumulate(np.array(ys))
    return np.r_[0.0, xs], np.r_[0.0, ys]
