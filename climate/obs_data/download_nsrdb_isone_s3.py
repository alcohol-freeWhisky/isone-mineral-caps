#!/usr/bin/env python3
"""Download NSRDB hourly data for the ISONE bounding box.

Domain:
  lon -74.5 .. -66.02
  lat  40.0 ..  48.0

Default variables match the ERCOT NSRDB truth payload, with surface wind added:
  ghi, clearsky_ghi, air_temperature, wind_speed, wind_direction

`clearsky_ratio = ghi / clearsky_ghi` is derived into every part.
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import os
import sys
import time
import traceback
from pathlib import Path

import h5py
import numpy as np
import pandas as pd
import s3fs


ROOT = Path(os.environ['ISONE_NSRDB']).parent      # ISONE_NSRDB = <ROOT>/data_hourly
OUTDIR = Path(os.environ.get("NSRDB_ISONE_OUTDIR", str(ROOT / "data_hourly")))
OUTDIR.mkdir(parents=True, exist_ok=True)

LON_MIN, LON_MAX = -74.5, -66.02
LAT_MIN, LAT_MAX = 40.0, 48.0
YEARS = tuple(range(2007, 2014))
S3_PREFIX = "nrel-pds-nsrdb/GOES/aggregated/v4.0.0"
DEFAULT_VARS = ["ghi", "clearsky_ghi", "air_temperature", "wind_speed", "wind_direction"]

SITE_BATCH = int(os.environ.get("NSRDB_ISONE_SITE_BATCH", "100"))
SPAN_MAX = int(os.environ.get("NSRDB_ISONE_SPAN_MAX", "3000"))
N_WORKERS = int(os.environ.get("NSRDB_ISONE_WORKERS", "4"))
N_RETRIES = int(os.environ.get("NSRDB_ISONE_RETRIES", "5"))
MAX_PARTS = int(os.environ.get("NSRDB_ISONE_MAX_PARTS", "0"))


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


def open_nsrdb(year: int):
    fs = s3fs.S3FileSystem(anon=True, default_block_size=16 * 1024 * 1024)
    fobj = fs.open(f"{S3_PREFIX}/nsrdb_{year}.h5", "rb", cache_type="blockcache")
    return fobj, h5py.File(fobj, "r")


def atomic_parquet(df: pd.DataFrame, path: Path) -> None:
    tmp = path.with_suffix(path.suffix + f".{os.getpid()}.tmp")
    df.to_parquet(tmp, index=False)
    os.replace(tmp, path)


def atomic_text(path: Path, text: str) -> None:
    tmp = path.with_suffix(path.suffix + f".{os.getpid()}.tmp")
    tmp.write_text(text)
    os.replace(tmp, path)


def plan_year(year: int, vars_: list[str]):
    fobj, h5 = open_nsrdb(year)
    try:
        missing = [v for v in vars_ if v not in h5]
        if missing:
            raise RuntimeError(f"NSRDB source missing variables: {missing}")
        meta = pd.DataFrame(h5["meta"][:])
        lat = pd.to_numeric(meta["latitude"], errors="coerce")
        lon = pd.to_numeric(meta["longitude"], errors="coerce")
        mask = (
            (lon >= LON_MIN) & (lon <= LON_MAX) &
            (lat >= LAT_MIN) & (lat <= LAT_MAX)
        )
        site_idx = np.where(mask.to_numpy())[0]
        if len(site_idx) == 0:
            raise RuntimeError("ISONE bbox selected zero NSRDB sites")
        time_index = pd.to_datetime(h5["time_index"][:].astype(str), utc=True)
        hourly_mask = np.asarray(time_index.minute == 0)
        time_hourly = time_index[hourly_mask]
        meta_sel = meta.iloc[site_idx].copy()
        meta_sel["site_id"] = site_idx
        print(f"[plan] year={year} sites={len(site_idx)} "
              f"source_steps={len(time_index)} hourly_steps={len(time_hourly)} "
              f"vars={','.join(vars_)}", flush=True)
        for v in vars_:
            ds = h5[v]
            print(f"[var] {v} shape={ds.shape} scale={get_scale(ds)} fill={get_fill(ds)}",
                  flush=True)
        return site_idx, time_hourly, hourly_mask, meta_sel
    finally:
        try:
            h5.close()
        finally:
            fobj.close()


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


def fetch_batch(year: int, vars_: list[str], start: int, end: int, idx: np.ndarray,
                time_hourly: pd.DatetimeIndex, hourly_mask: np.ndarray,
                batch_no: int, n_batches: int, t0: float) -> str:
    part = OUTDIR / f"nsrdb_isone_{year}_part_{start:06d}_{end:06d}.parquet"
    if part.exists():
        print(f"[skip] {part.name}", flush=True)
        return "skip"
    n_time = len(time_hourly)
    n_site = len(idx)
    last_err = None
    for attempt in range(1, N_RETRIES + 1):
        try:
            fobj, h5 = open_nsrdb(year)
            try:
                df = pd.DataFrame({
                    "site_id": np.repeat(idx, n_time),
                    "timestamp": np.tile(time_hourly.to_numpy(), n_site),
                })
                for var in vars_:
                    ds = h5[var]
                    raw = read_site_columns(ds, idx)
                    raw = raw[hourly_mask, :]
                    fill = get_fill(ds)
                    miss = (raw == fill) if fill is not None else None
                    arr = raw.astype("f4")
                    scale = get_scale(ds)
                    if scale != 1.0:
                        arr /= scale
                    if miss is not None and miss.any():
                        arr[miss] = np.nan
                    df[var] = arr.T.reshape(-1)
                if "ghi" in df and "clearsky_ghi" in df:
                    df["clearsky_ratio"] = np.where(
                        df["clearsky_ghi"] > 1e-6,
                        df["ghi"] / df["clearsky_ghi"],
                        np.nan,
                    ).astype("f4")
                atomic_parquet(df, part)
            finally:
                try:
                    h5.close()
                finally:
                    fobj.close()
            elapsed = (time.time() - t0) / 60.0
            eta = elapsed / max(batch_no, 1) * (n_batches - batch_no)
            print(f"[ok] {year} part {batch_no}/{n_batches} sites {start}:{end} "
                  f"elapsed={elapsed:.1f}m eta={eta:.1f}m", flush=True)
            return "ok"
        except Exception as exc:
            last_err = exc
            wait = min(120, 2 ** attempt)
            print(f"[retry {attempt}/{N_RETRIES}] {year} {start}:{end}: {exc}; "
                  f"sleep {wait}s", flush=True)
            traceback.print_exc()
            time.sleep(wait)
    print(f"[fail] {year} {start}:{end}: {last_err}", flush=True)
    return "fail"


def fetch_year(year: int, vars_: list[str], plan_only: bool = False) -> None:
    if year not in YEARS:
        raise SystemExit(f"year {year} outside supported years {YEARS[0]}-{YEARS[-1]}")
    site_idx, time_hourly, hourly_mask, meta_sel = plan_year(year, vars_)
    if plan_only:
        return
    meta_path = OUTDIR / f"nsrdb_isone_{year}_meta.parquet"
    if not meta_path.exists():
        atomic_parquet(meta_sel, meta_path)
    starts = list(range(0, len(site_idx), SITE_BATCH))
    n_batches = len(starts)
    t0 = time.time()
    submitted = 0
    failures = 0
    with cf.ThreadPoolExecutor(max_workers=N_WORKERS) as ex:
        futs = []
        for bn, start in enumerate(starts, start=1):
            end = min(start + SITE_BATCH, len(site_idx))
            if MAX_PARTS and submitted >= MAX_PARTS:
                break
            futs.append(ex.submit(fetch_batch, year, vars_, start, end, site_idx[start:end],
                                  time_hourly, hourly_mask, bn, n_batches, t0))
            submitted += 1
        for fut in cf.as_completed(futs):
            if fut.result() == "fail":
                failures += 1
    if failures:
        raise RuntimeError(f"{year}: {failures} batch failures")
    if not MAX_PARTS:
        atomic_text(OUTDIR / f"nsrdb_isone_{year}_DONE.txt",
                    f"done {year} vars={','.join(vars_)}\n")
        print(f"[done] {year}", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--year", type=int,
                    default=int(os.environ.get("SLURM_ARRAY_TASK_ID",
                                               os.environ.get("YEAR", "0"))))
    ap.add_argument("--vars", default=os.environ.get("NSRDB_ISONE_VARS"))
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
