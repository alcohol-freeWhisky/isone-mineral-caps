#!/usr/bin/env python3
"""Download WTK CONUS 2 km hourly data for the ISONE bounding box.

Domain:
  lon -74.5 .. -66.02
  lat  40.0 ..  48.0

Years are intentionally 2007-2013. The public WTK CONUS v1.0.0 S3 product used
by the ERCOT workflow has files only for 2007-2013.

Output:
  ../data_2km/wtk_isone2km_meta.parquet
  ../data_2km/wtk_isone2km_<year>_<var>_part_<start>_<end>.parquet
  ../data_2km/wtk_isone2km_<year>_<var>_DONE.txt
  ../data_2km/wtk_isone2km_<year>_DONE.txt

Parts are site-major long tables: site_id, timestamp, <var>. This matches the
ERCOT 2 km convention and is what aggregate_wtk_isone_4km.py expects.
"""
from __future__ import annotations

import argparse
import os
import sys
import time
import traceback
from pathlib import Path

import h5py
import numpy as np
import pandas as pd
import s3fs


ROOT = Path(os.environ['ISONE_WTK']).parent        # ISONE_WTK = <ROOT>/data_4km
OUTDIR = Path(os.environ.get("WTK_ISONE_2KM_OUTDIR", str(ROOT / "data_2km")))
OUTDIR.mkdir(parents=True, exist_ok=True)

LON_MIN, LON_MAX = -74.5, -66.02
LAT_MIN, LAT_MAX = 40.0, 48.0
YEARS = tuple(range(2007, 2014))
S3_TPL = "s3://nrel-pds-wtk/conus/v1.0.0/wtk_conus_{year}.h5"

DEFAULT_VARS = [
    "temperature_2m",
    "relativehumidity_2m",
    "pressure_0m",
    "windspeed_10m",
    "winddirection_10m",
    "windspeed_100m",
    "winddirection_100m",
    "windspeed_200m",
    "winddirection_200m",
]

SITE_BATCH = int(os.environ.get("WTK_ISONE_SITE_BATCH", "500"))
SPAN_MAX = int(os.environ.get("WTK_ISONE_SPAN_MAX", "20000"))
MAX_PARTS = int(os.environ.get("WTK_ISONE_MAX_PARTS", "0"))
N_RETRIES = int(os.environ.get("WTK_ISONE_RETRIES", "6"))
META_CACHE = OUTDIR / "wtk_conus_meta.parquet"
ISONE_META = OUTDIR / "wtk_isone2km_meta.parquet"


def parse_vars(value: str | None) -> list[str]:
    if not value:
        return list(DEFAULT_VARS)
    return [v for v in value.replace(",", " ").split() if v]


def get_scale(ds) -> float:
    for key in ("psm_scale_factor", "scale_factor"):
        if key in ds.attrs:
            return float(np.asarray(ds.attrs[key]).reshape(-1)[0])
    return 1.0


def get_fill(ds):
    for key in ("fill_value", "_FillValue", "missing_value"):
        if key in ds.attrs:
            return float(np.asarray(ds.attrs[key]).reshape(-1)[0])
    return None


def open_wtk(year: int):
    fs = s3fs.S3FileSystem(anon=True, default_block_size=8 * 1024 * 1024)
    fobj = fs.open(S3_TPL.format(year=year), "rb", cache_type="blockcache")
    return fobj, h5py.File(fobj, "r")


def atomic_parquet(df: pd.DataFrame, path: Path) -> None:
    tmp = path.with_suffix(path.suffix + f".{os.getpid()}.tmp")
    df.to_parquet(tmp, index=False)
    os.replace(tmp, path)


def atomic_text(path: Path, text: str) -> None:
    tmp = path.with_suffix(path.suffix + f".{os.getpid()}.tmp")
    tmp.write_text(text)
    os.replace(tmp, path)


def load_conus_meta(h5) -> pd.DataFrame:
    if META_CACHE.exists():
        print(f"[meta] cache hit {META_CACHE}", flush=True)
        return pd.read_parquet(META_CACHE)
    coords = np.asarray(h5["coordinates"][:])
    meta = pd.DataFrame({
        "latitude": coords[:, 0].astype("f4"),
        "longitude": coords[:, 1].astype("f4"),
        "wtk_site_id": np.arange(coords.shape[0], dtype=np.int64),
    })
    atomic_parquet(meta, META_CACHE)
    print(f"[meta] cached CONUS coordinates -> {META_CACHE}", flush=True)
    return meta


def isone_site_meta(h5) -> pd.DataFrame:
    if ISONE_META.exists():
        meta = pd.read_parquet(ISONE_META)
        print(f"[meta] ISONE cache hit {ISONE_META} ({len(meta)} sites)", flush=True)
        return meta
    meta = load_conus_meta(h5)
    mask = (
        (meta["longitude"] >= LON_MIN) & (meta["longitude"] <= LON_MAX) &
        (meta["latitude"] >= LAT_MIN) & (meta["latitude"] <= LAT_MAX)
    )
    out = meta.loc[mask, ["latitude", "longitude", "wtk_site_id"]].copy()
    out = out.rename(columns={"wtk_site_id": "site_id"}).reset_index(drop=True)
    if out.empty:
        raise RuntimeError("ISONE bbox selected zero WTK sites")
    atomic_parquet(out, ISONE_META)
    print(f"[meta] wrote {ISONE_META} ({len(out)} sites)", flush=True)
    return out


def check_vars(h5, vars_: list[str]) -> None:
    missing = [v for v in vars_ if v not in h5]
    if missing:
        raise RuntimeError(f"WTK source missing variables: {missing}")


def read_site_columns(ds, site_ids: np.ndarray) -> np.ndarray:
    """Read sorted site columns using one contiguous source span when practical."""
    site_ids = np.asarray(site_ids, dtype=np.int64)
    lo = int(site_ids[0])
    hi = int(site_ids[-1])
    span = hi - lo + 1
    if span <= SPAN_MAX:
        block = np.asarray(ds[:, lo:hi + 1])
        return block[:, site_ids - lo]
    return np.asarray(ds[:, site_ids.tolist()])


def read_var(h5, year: int, var: str, site_ids: np.ndarray) -> np.ndarray:
    last_err = None
    for attempt in range(1, N_RETRIES + 1):
        try:
            ds = h5[var]
            scale = get_scale(ds)
            fill = get_fill(ds)
            raw = read_site_columns(ds, site_ids)
            miss = (raw == fill) if fill is not None else None
            arr = raw.astype("f4")
            if scale != 1.0:
                arr /= scale
            if miss is not None and miss.any():
                print(f"[fill] {year} {var}: masked {int(miss.sum())} cells", flush=True)
                arr[miss] = np.nan
            return arr
        except Exception as exc:
            last_err = exc
            wait = min(120, 2 ** attempt)
            print(f"[retry {attempt}/{N_RETRIES}] {year} {var}: {exc}; sleep {wait}s",
                  flush=True)
            time.sleep(wait)
    raise RuntimeError(f"failed reading {year} {var}: {last_err}")


def fetch_year(year: int, vars_: list[str], plan_only: bool = False) -> None:
    if year not in YEARS:
        raise SystemExit(f"year {year} outside supported WTK years {YEARS[0]}-{YEARS[-1]}")

    fobj, h5 = open_wtk(year)
    try:
        check_vars(h5, vars_)
        meta = isone_site_meta(h5)
        site_ids_all = meta["site_id"].to_numpy("int64")
        time_index = pd.to_datetime(h5["time_index"][:].astype(str), utc=True)
        print(f"[plan] year={year} sites={len(site_ids_all)} hours={len(time_index)} "
              f"vars={','.join(vars_)}", flush=True)
        for v in vars_:
            ds = h5[v]
            print(f"[var] {v} shape={ds.shape} scale={get_scale(ds)} fill={get_fill(ds)}",
                  flush=True)
        if plan_only:
            return

        year_done = OUTDIR / f"wtk_isone2km_{year}_DONE.txt"
        if year_done.exists() and all((OUTDIR / f"wtk_isone2km_{year}_{v}_DONE.txt").exists()
                                      for v in vars_):
            print(f"[skip] year {year} already DONE for requested vars", flush=True)
            return

        t0 = time.time()
        n_sites = len(site_ids_all)
        starts = list(range(0, n_sites, SITE_BATCH))
        written = 0
        for var in vars_:
            done = OUTDIR / f"wtk_isone2km_{year}_{var}_DONE.txt"
            if done.exists():
                print(f"[skip] {year} {var} DONE", flush=True)
                continue
            for bi, start in enumerate(starts, start=1):
                end = min(start + SITE_BATCH, n_sites)
                part = OUTDIR / (
                    f"wtk_isone2km_{year}_{var}_part_{start:06d}_{end:06d}.parquet"
                )
                if part.exists():
                    continue
                site_ids = site_ids_all[start:end]
                arr = read_var(h5, year, var, site_ids)
                df = pd.DataFrame({
                    "site_id": np.repeat(site_ids, len(time_index)),
                    "timestamp": np.tile(time_index.to_numpy(), len(site_ids)),
                    var: arr.T.reshape(-1),
                })
                atomic_parquet(df, part)
                written += 1
                elapsed = (time.time() - t0) / 60.0
                print(f"[ok] {year} {var} part {bi}/{len(starts)} "
                      f"sites {start}:{end} elapsed={elapsed:.1f}m", flush=True)
                if MAX_PARTS and written >= MAX_PARTS:
                    print(f"[stop] WTK_ISONE_MAX_PARTS={MAX_PARTS}", flush=True)
                    return
            atomic_text(done, f"done {year} {var}\n")
            print(f"[done] {year} {var}", flush=True)
        if all((OUTDIR / f"wtk_isone2km_{year}_{v}_DONE.txt").exists()
               for v in DEFAULT_VARS):
            atomic_text(year_done, f"done {year} all default vars\n")
            print(f"[done] {year} all default vars", flush=True)
    finally:
        try:
            h5.close()
        finally:
            fobj.close()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--year", type=int,
                    default=int(os.environ.get("SLURM_ARRAY_TASK_ID",
                                               os.environ.get("YEAR", "0"))))
    ap.add_argument("--vars", default=os.environ.get("WTK_ISONE_VARS"))
    ap.add_argument("--plan-only", action="store_true")
    args = ap.parse_args()
    if not args.year:
        ap.error("--year is required outside Slurm")
    fetch_year(args.year, parse_vars(args.vars), args.plan_only)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
        sys.exit(1)
