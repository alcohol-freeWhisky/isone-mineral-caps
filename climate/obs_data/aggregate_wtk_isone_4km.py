#!/usr/bin/env python3
"""Aggregate ISONE WTK 2 km parquet data to a separate 4 km product.

The WTK HDF5 metadata does not expose row/column indices. This follows the ERCOT
truth rebuild pattern: define a target 4 km lat/lon lattice over the ISONE bbox,
refine it 2x, assign each WTK 2 km site to the nearest refined subcell, then take
2x2 valid-cell means. Wind speed/direction are converted at 2 km using the ERCOT
convention before aggregation:

  u = -windspeed * sin(direction_radians)
  v = -windspeed * cos(direction_radians)

Output:
  ../data_4km/wtk_isone4km_meta.parquet
  ../data_4km/wtk_isone4km_grid_axes.npz
  ../data_4km/wtk_isone4km_<year>_<outvar>_part_<start>_<end>.parquet
"""
from __future__ import annotations

import argparse
import calendar
import glob
import os
import sys
import traceback
from pathlib import Path

import numpy as np
import pandas as pd


ROOT = Path(os.environ['ISONE_WTK']).parent        # ISONE_WTK = <ROOT>/data_4km
IN_DIR = Path(os.environ.get("WTK_ISONE_2KM_OUTDIR", str(ROOT / "data_2km")))
OUT_DIR = Path(os.environ.get("WTK_ISONE_4KM_OUTDIR", str(ROOT / "data_4km")))
OUT_DIR.mkdir(parents=True, exist_ok=True)

LON_MIN, LON_MAX = -74.5, -66.02
LAT_MIN, LAT_MAX = 40.0, 48.0
DLAT = float(os.environ.get("WTK_ISONE_4KM_DLAT", "0.036"))
DLON = float(os.environ.get("WTK_ISONE_4KM_DLON", "0.050"))
SITES_PER_PART = int(os.environ.get("WTK_ISONE_4KM_SITES_PER_PART", "500"))

SCALAR_GROUPS = {
    "temperature_2m": (("temperature_2m",), ("temperature_2m",)),
    "relativehumidity_2m": (("relativehumidity_2m",), ("relativehumidity_2m",)),
    "pressure_0m": (("pressure_0m",), ("pressure_0m",)),
}
WIND_GROUPS = {
    "wind_10m": (("windspeed_10m", "winddirection_10m"), ("u_10m", "v_10m")),
    "wind_100m": (("windspeed_100m", "winddirection_100m"), ("u_100m", "v_100m")),
    "wind_200m": (("windspeed_200m", "winddirection_200m"), ("u_200m", "v_200m")),
}
GROUPS = {**SCALAR_GROUPS, **WIND_GROUPS}
ALIASES = {out: group for group, (_, outs) in GROUPS.items() for out in outs}


def hours_in_year(year: int) -> int:
    return 8784 if calendar.isleap(year) else 8760


def atomic_parquet(df: pd.DataFrame, path: Path) -> None:
    tmp = path.with_suffix(path.suffix + f".{os.getpid()}.tmp")
    df.to_parquet(tmp, index=False)
    os.replace(tmp, path)


def atomic_text(path: Path, text: str) -> None:
    tmp = path.with_suffix(path.suffix + f".{os.getpid()}.tmp")
    tmp.write_text(text)
    os.replace(tmp, path)


def make_axis(lo: float, hi: float, d: float) -> np.ndarray:
    vals = np.arange(lo + d / 2.0, hi + 1e-12, d, dtype="f8")
    vals = vals[vals <= hi - d / 2.0 + 1e-12]
    if len(vals) < 2:
        raise RuntimeError(f"axis too short for bounds {lo}..{hi} d={d}")
    return vals


def refine_axis(g4: np.ndarray) -> np.ndarray:
    g4 = np.asarray(g4, dtype="f8")
    d = np.gradient(g4)
    g2 = np.empty(2 * len(g4), dtype="f8")
    g2[0::2] = g4 - d / 4.0
    g2[1::2] = g4 + d / 4.0
    return g2


def nearest_idx(v: np.ndarray, g: np.ndarray) -> np.ndarray:
    i = np.searchsorted(g, v)
    i = np.clip(i, 1, len(g) - 1)
    i -= np.abs(v - g[i - 1]) <= np.abs(v - g[i])
    return i


def grid_axes() -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    lats4 = make_axis(LAT_MIN, LAT_MAX, DLAT)
    lons4 = make_axis(LON_MIN, LON_MAX, DLON)
    lats2 = refine_axis(lats4)
    lons2 = refine_axis(lons4)
    return lats4, lons4, lats2, lons2


def map_sites(meta: pd.DataFrame, lats2: np.ndarray, lons2: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    slat = meta["latitude"].to_numpy("f8")
    slon = meta["longitude"].to_numpy("f8")
    dlat = float(np.median(np.diff(lats2)))
    dlon = float(np.median(np.diff(lons2)))
    inb = (
        (slat >= lats2[0] - dlat / 2) & (slat <= lats2[-1] + dlat / 2) &
        (slon >= lons2[0] - dlon / 2) & (slon <= lons2[-1] + dlon / 2)
    )
    ci = nearest_idx(slat[inb], lats2)
    cj = nearest_idx(slon[inb], lons2)
    cells = np.full(len(meta), -1, np.int64)
    cells[np.flatnonzero(inb)] = ci * len(lons2) + cj
    return inb, cells


def _part_to_matrix(path: Path, var: str, t_map: pd.DatetimeIndex | None):
    df = pd.read_parquet(path, columns=["site_id", "timestamp", var])
    first_sid = df["site_id"].iloc[0]
    n_time = int((df["site_id"] == first_sid).sum())
    if t_map is None:
        t_map = pd.DatetimeIndex(df["timestamp"].to_numpy()[:n_time])
    n = len(df) // len(t_map)
    if len(df) != n * len(t_map):
        raise RuntimeError(f"{path.name}: length not divisible by time axis")
    sids = df["site_id"].to_numpy().reshape(n, len(t_map))[:, 0]
    ts0 = df["timestamp"].to_numpy()[:len(t_map)]
    if not np.array_equal(ts0, t_map.to_numpy()):
        raise RuntimeError(f"{path.name}: time axis mismatch")
    vals = df[var].to_numpy("f4").reshape(n, len(t_map))
    if not np.isfinite(vals).all():
        bad = int((~np.isfinite(vals)).sum())
        raise RuntimeError(f"{path.name}: {bad} non-finite values; inspect before aggregating")
    return sids, vals, t_map


def block_reduce(acc_flat: np.ndarray, valid2: np.ndarray, ny4: int, nx4: int):
    t = acc_flat.shape[1]
    nvalid = valid2.reshape(ny4, 2, nx4, 2).sum(axis=(1, 3)).ravel()
    bsum = acc_flat.reshape(ny4, 2, nx4, 2, t).sum(axis=(1, 3)).reshape(ny4 * nx4, t)
    denom = np.maximum(nvalid, 1).astype("f4")
    bsum /= denom[:, None]
    bsum[nvalid == 0] = np.nan
    return bsum, nvalid


def write_meta(site_ids4: np.ndarray, nvalid: np.ndarray, lats4: np.ndarray, lons4: np.ndarray) -> None:
    nx4 = len(lons4)
    row = site_ids4 // nx4
    col = site_ids4 % nx4
    meta = pd.DataFrame({
        "site_id": site_ids4.astype("int64"),
        "latitude": lats4[row],
        "longitude": lons4[col],
        "row": row.astype("int32"),
        "col": col.astype("int32"),
        "n_2km_cells": nvalid[site_ids4].astype("int16"),
    })
    path = OUT_DIR / "wtk_isone4km_meta.parquet"
    if path.exists():
        old = pd.read_parquet(path)
        if not np.array_equal(old["site_id"].to_numpy(), meta["site_id"].to_numpy()):
            raise RuntimeError(f"existing {path} has different site_id set")
        return
    atomic_parquet(meta, path)
    tmp = OUT_DIR / f"wtk_isone4km_grid_axes.npz.{os.getpid()}.tmp.npz"
    np.savez(tmp, lats4=lats4, lons4=lons4, dlat=np.array(DLAT), dlon=np.array(DLON),
             description=np.array("ISONE bbox regular 4km-ish lat/lon lattice; "
                                  "refined 2x; nearest WTK sites binned; 2x2 valid-cell mean"))
    os.replace(tmp, OUT_DIR / "wtk_isone4km_grid_axes.npz")


def write_var_parts(year: int, var: str, site_ids4: np.ndarray,
                    t_map: pd.DatetimeIndex, values: np.ndarray) -> None:
    tvals = t_map.to_numpy()
    for start in range(0, len(site_ids4), SITES_PER_PART):
        end = min(start + SITES_PER_PART, len(site_ids4))
        out_path = OUT_DIR / f"wtk_isone4km_{year}_{var}_part_{start:06d}_{end:06d}.parquet"
        if out_path.exists():
            continue
        df = pd.DataFrame({
            "site_id": np.repeat(site_ids4[start:end].astype("int64"), len(t_map)),
            "timestamp": np.tile(tvals, end - start),
            var: values[start:end].reshape(-1).astype("f4"),
        })
        atomic_parquet(df, out_path)
    atomic_text(OUT_DIR / f"wtk_isone4km_{year}_{var}_DONE.txt", f"done {year} {var}\n")


def input_parts(year: int, var: str) -> list[Path]:
    parts = sorted(IN_DIR.glob(f"wtk_isone2km_{year}_{var}_part_*.parquet"))
    if not parts:
        raise RuntimeError(f"no input parts for {year} {var} in {IN_DIR}")
    done = IN_DIR / f"wtk_isone2km_{year}_{var}_DONE.txt"
    if not done.exists():
        raise RuntimeError(f"input not complete: missing {done}")
    return parts


def build(year: int, group: str) -> None:
    group = ALIASES.get(group, group)
    if group not in GROUPS:
        raise SystemExit(f"unknown group/var {group!r}; choices={sorted(GROUPS)}")
    in_vars, out_vars = GROUPS[group]
    if all((OUT_DIR / f"wtk_isone4km_{year}_{ov}_DONE.txt").exists() for ov in out_vars):
        print(f"[skip] {year} {group} already DONE", flush=True)
        return

    meta = pd.read_parquet(IN_DIR / "wtk_isone2km_meta.parquet")
    lats4, lons4, lats2, lons2 = grid_axes()
    ny4, nx4 = len(lats4), len(lons4)
    ny2, nx2 = len(lats2), len(lons2)
    inb, cell_of = map_sites(meta, lats2, lons2)
    row_by_sid = pd.Series(np.arange(len(meta), dtype=np.int64), index=meta["site_id"].to_numpy())
    print(f"[grid] 4km {ny4}x{nx4}; refined {ny2}x{nx2}; "
          f"mapped sites {int(inb.sum())}/{len(meta)}", flush=True)

    parts0 = input_parts(year, in_vars[0])
    if len(in_vars) == 2:
        input_parts(year, in_vars[1])
    t_map = None
    first_sids, _, t_map = _part_to_matrix(parts0[0], in_vars[0], None)
    if len(t_map) != hours_in_year(year):
        raise RuntimeError(f"{year}: {len(t_map)} hours, expected {hours_in_year(year)}")
    del first_sids

    acc = {ov: np.zeros((ny2 * nx2, len(t_map)), dtype="f4") for ov in out_vars}
    cnt = np.zeros(ny2 * nx2, dtype="i4")
    for k, p in enumerate(parts0, start=1):
        if len(in_vars) == 1:
            sids, vals0, _ = _part_to_matrix(p, in_vars[0], t_map)
            vals = {out_vars[0]: vals0}
        else:
            p2 = Path(str(p).replace(f"_{in_vars[0]}_", f"_{in_vars[1]}_"))
            sids, ws, _ = _part_to_matrix(p, in_vars[0], t_map)
            sids2, wd, _ = _part_to_matrix(p2, in_vars[1], t_map)
            if not np.array_equal(sids, sids2):
                raise RuntimeError(f"wind speed/direction site mismatch: {p.name}")
            rad = np.deg2rad(wd)
            vals = {
                out_vars[0]: (-ws * np.sin(rad)).astype("f4"),
                out_vars[1]: (-ws * np.cos(rad)).astype("f4"),
            }
        rows = row_by_sid.reindex(sids).to_numpy()
        if np.isnan(rows).any():
            raise RuntimeError(f"{p.name}: contains site_id not in meta")
        cells = cell_of[rows.astype("int64")]
        keep = cells >= 0
        if keep.any():
            for ov in out_vars:
                np.add.at(acc[ov], cells[keep], vals[ov][keep])
            np.add.at(cnt, cells[keep], 1)
        if k == 1 or k % 50 == 0:
            print(f"[{year} {group}] part {k}/{len(parts0)}", flush=True)

    valid2 = cnt > 0
    denom = np.maximum(cnt, 1).astype("f4")[:, None]
    nvalid = None
    out_mats = {}
    for ov in out_vars:
        acc[ov] /= denom
        mat4, nvalid = block_reduce(acc[ov], valid2, ny4, nx4)
        out_mats[ov] = mat4
        del acc[ov]
    site_ids4 = np.flatnonzero(nvalid > 0)
    print(f"[{year} {group}] kept 4km cells {len(site_ids4)}/{ny4 * nx4}; "
          f"occupancy hist {[int((nvalid == i).sum()) for i in (1, 2, 3, 4)]}",
          flush=True)
    write_meta(site_ids4, nvalid, lats4, lons4)
    for ov in out_vars:
        write_var_parts(year, ov, site_ids4, t_map, out_mats[ov][site_ids4])
        print(f"[done] {year} {ov}", flush=True)


def probe() -> None:
    meta = pd.read_parquet(IN_DIR / "wtk_isone2km_meta.parquet")
    lats4, lons4, lats2, lons2 = grid_axes()
    inb, cells = map_sites(meta, lats2, lons2)
    valid2 = np.zeros(len(lats2) * len(lons2), dtype=bool)
    valid2[cells[cells >= 0]] = True
    nvalid = valid2.reshape(len(lats4), 2, len(lons4), 2).sum(axis=(1, 3)).ravel()
    print(f"4km axes: lat {lats4[0]:.4f}..{lats4[-1]:.4f} n={len(lats4)} "
          f"lon {lons4[0]:.4f}..{lons4[-1]:.4f} n={len(lons4)}")
    print(f"mapped WTK sites: {int(inb.sum())}/{len(meta)}")
    print(f"kept 4km cells: {int((nvalid > 0).sum())}/{nvalid.size}")
    print(f"occupancy hist 1..4: {[int((nvalid == i).sum()) for i in (1, 2, 3, 4)]}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--year", type=int)
    ap.add_argument("--var", default=os.environ.get("WTK_ISONE_AGG_GROUP"))
    ap.add_argument("--probe", action="store_true")
    args = ap.parse_args()
    if args.probe:
        probe()
        return
    if args.year is None or not args.var:
        ap.error("--year and --var are required unless --probe")
    build(args.year, args.var)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
        sys.exit(1)
