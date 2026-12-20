"""
damage_from_sim.py
------------------
Building damage over time, from the iRIC simulation (thesis Section 4.5).

What it does, in short:
  1. Reads the simulated water depth for every grid cell at every time step
     (every 10 minutes, 0-14 hours).
  2. For every building, reads the depth at each corner of its footprint
     (its walls) and at its centre.
  3. Keeps the SHALLOWEST wall depth for each building, as the Cabinet Office
     rule requires, and the highest value it reaches during the flood.
  4. Turns that depth into a damage class with the 2019 Cabinet Office rule
     (Table 4.1), using a floor height of 0.5 m.
  5. Prints summary tables (compared with the GSI-based estimate and the
     official records), and saves the results and a damage timeline that the
     3D visualizations use.

Input:   the depth series from analyze_iric.py, and the buildings file from
         gsi_damage.py (which already holds the GSI-based damage classes).
Output (in C:\\flood_koriyama\\data\\processed\\):
  buildings_damage_sim_<run>.gpkg   buildings + simulated depth and damage
  damage_timeline_<run>.csv         when each house's damage class changed
  damage_summary_<run>.txt          the printed summary tables

Run from Miniforge Prompt:
    conda activate flood
    cd C:\\flood_koriyama\\scripts
    python damage_from_sim.py test3      (test3 = the baseline run, run 3)
"""

import sys
import warnings
from pathlib import Path

import numpy as np

# ---------- Settings ----------
# Folders where the input and output files are kept
BASE = Path(r"C:\flood_koriyama")
P = BASE / "data" / "processed"
IRIC = BASE / "data" / "iric"
BUILDINGS = P / "buildings_damage_gsi.gpkg"
FEEDERS = IRIC / "feeders_10m.tif"     # map of the artificial feeder channels (Section 4.4)
FLOOR_HEIGHT = 0.5                     # assumed height of the floor above the ground (m)
WET = 0.10                             # depths of 0.10 m or less count as "not flooded"
                                       # (ignores thin water films the model leaves on dry ground)
UNKNOWN_MAX_AREA = 200.0   # small 1-2 storey 不明 houses count as wooden
# NOTE: the building shapes are 3D boxes, and geometry.area adds the floor and
# the roof together, so it is twice the ground area. 200 here therefore means
# a ground area of 100 m2 or less (Section 4.5).

# Official damage certificates (罹災証明) for all of Koriyama (Section 3.6)
OFFICIAL = {"全壊": 1488, "大規模半壊": 2134, "半壊": 5180, "一部損壊": 2611}
# The damage classes, from worst to none
CLASSES = ["全壊", "大規模半壊", "半壊", "一部損壊", "浸水なし"]
# A number for each class, so the script can tell whether a house got worse
RANK = {"浸水なし": 0, "一部損壊": 1, "半壊": 2, "大規模半壊": 3, "全壊": 4}
# ------------------------------


def classify(depth, floor=FLOOR_HEIGHT):
    """Turn water depths at the wall (m) into damage classes (Table 4.1).

    The conditions are checked in order, and the first one that is true wins:
      no data              -> 範囲外 (outside the map)
      depth <= 0.10 m      -> 浸水なし (not flooded)
      below the floor      -> 一部損壊 (partially damaged)
      0 to <1.0 m above    -> 半壊 (half destroyed)
      1.0 to <1.8 m above  -> 大規模半壊 (large-scale half destroyed)
      1.8 m or more above  -> 全壊 (completely destroyed)
    """
    depth = np.asarray(depth, dtype=float)
    above = depth - floor                      # depth above the floor
    return np.select([~np.isfinite(depth), depth <= WET, above < 0, above < 1.0, above < 1.8],
                     ["範囲外", "浸水なし", "一部損壊", "半壊", "大規模半壊"], default="全壊")


def table(rows, title, say):
    """rows: list of (label, pandas Series of classes)."""
    # Prints one summary table: for each damage class, the number of houses
    # and their share of all damaged houses, next to the official share.
    say(f"\n{title}")
    head = f"  {'class':<10}" + "".join(f"{lab:>14}" for lab, _ in rows) + f"{'official':>12}"
    say(head)
    off_total = sum(OFFICIAL.values())
    # number of damaged houses (all classes except "not flooded") in each column
    damaged = {lab: max(1, sum((s == c).sum() for c in CLASSES[:4])) for lab, s in rows}
    for c in CLASSES:
        line = f"  {c:<10}"
        for lab, s in rows:
            n = int((s == c).sum())
            pct = f"{n / damaged[lab]:.0%}" if c != "浸水なし" else "  -"
            line += f"{n:>8} {pct:>5}"
        line += f"{OFFICIAL[c] / off_total:>12.0%}" if c in OFFICIAL else f"{'-':>12}"
        say(line)
    say("  (% = share of damaged houses; official = Koriyama city-wide certificates, all causes)")


def main():
    import geopandas as gpd
    import pandas as pd
    import rasterio
    import shapely
    from rasterio.transform import rowcol

    warnings.filterwarnings("ignore", category=RuntimeWarning)
    # Which simulation run to use (default: test3, the baseline)
    run = sys.argv[1] if len(sys.argv) > 1 else "test3"
    series = IRIC / f"analysis_{run}" / "depth_series.tif"
    if not series.exists():
        raise SystemExit(f"{series} not found - run analyze_iric.py results_{run} first")

    # ---- Step 1: read the simulated depths ----
    # The file holds one depth map per time step, stacked on top of each other.
    with rasterio.open(series) as src:
        tf, crs, shape = src.transform, src.crs, (src.height, src.width)
        times = np.array([float(t) for t in src.tags().get("times_s", "").split(",") if t])
        stack = src.read().astype("float32")                 # (time, row, col)
    if len(times) != stack.shape[0]:
        times = np.arange(stack.shape[0]) * 600.0            # fallback: one map every 600 s (10 min)
    if FEEDERS.exists():
        with rasterio.open(FEEDERS) as f:
            feeder = f.read(1)
        stack[:, feeder > 0] = np.nan                        # ignore feeder channels and gaps
    print(f"Depth series: {stack.shape[0]} times, {times[0] / 3600:.1f}-{times[-1] / 3600:.1f} h")

    # Buildings, in the same coordinate system as the depth maps
    b = gpd.read_file(BUILDINGS).to_crs(crs)
    n = len(b)

    def sample(xs, ys):
        # Reads the depth at the given points (x, y) for every time step.
        # Points outside the simulation grid get "no data" (NaN).
        r, c = rowcol(tf, xs, ys)                    # map coordinates -> grid row and column
        r, c = np.asarray(r), np.asarray(c)
        ok = (r >= 0) & (r < shape[0]) & (c >= 0) & (c < shape[1])
        out = np.full((stack.shape[0], len(r)), np.nan, dtype="float32")
        out[:, ok] = stack[:, r[ok], c[ok]]
        return out                                            # (time, points)

    # ---- Step 2: depth at each building's corners (walls) and centre ----
    # coords = every corner of every footprint; idx = which building it belongs to
    coords, idx = shapely.get_coordinates(b.geometry.values, return_index=True)
    corner = sample(coords[:, 0], coords[:, 1])
    # shallowest wall depth per building per time
    # (group the corners by building and keep the smallest depth: Cabinet Office rule)
    df = pd.DataFrame(corner.T)
    df["b"] = idx
    wall_min = df.groupby("b").min().reindex(range(n)).to_numpy().T   # (time, building)
    # depth at the centre of each building, kept only for comparison
    cen = b.geometry.centroid
    center = sample(cen.x.values, cen.y.values)

    # ---- Step 3: highest depth during the flood, and its timing ----
    with np.errstate(all="ignore"):
        d_wall = np.nanmax(wall_min, axis=0)              # highest shallowest-wall depth
        d_cent = np.nanmax(center, axis=0)                # highest centre depth
        # time when the wall depth was highest (peak time)
        t_peak = times[np.nanargmax(np.where(np.isnan(wall_min), -1, wall_min), axis=0)]
        # first time the centre was wet (flood arrival time)
        wet_c = np.nan_to_num(center) > WET
        t_flood = np.where(wet_c.any(axis=0), times[np.argmax(wet_c, axis=0)], np.nan)

    # ---- Step 4: damage class of each building, saved as new columns ----
    b["depth_sim"] = np.round(d_wall, 3)
    b["depth_sim_center"] = np.round(d_cent, 3)
    b["damage_sim"] = classify(d_wall)                    # main result
    b["damage_sim_center"] = classify(d_cent)             # comparison only
    b["t_flood_h"] = np.round(t_flood / 3600, 2)          # seconds -> hours
    b["t_peak_h"] = np.where(d_wall > WET, np.round(t_peak / 3600, 2), np.nan)

    # ---- Which buildings to count ----
    # sensitivity group
    # "elig" = wooden 1-2 storey residential houses (decided in gsi_damage.py).
    # "unknown_house" = buildings with no structure data (不明) that are small,
    # at most 2 storeys and not recorded as something other than housing.
    # These are added in the "Buildings without data" check (Section 4.5).
    storeys = pd.to_numeric(b.get("storeysAboveGround"), errors="coerce")
    storeys = storeys.where((storeys >= 1) & (storeys < 99))      # placeholder values (e.g. 9999) -> unknown
    usage = b.get("usage").fillna("").astype(str)
    elig = b["eligible"].astype(bool)
    non_house = (usage != "") & ~usage.str.contains("住宅") & ~usage.str.contains("不明")
    unknown_house = ((b["structure"] == "不明") & (storeys.isna() | storeys.between(1, 2))
                     & ~non_house & ~usage.str.contains("共同住宅") & (b.geometry.area <= UNKNOWN_MAX_AREA))
    b["eligible_plus_unknown"] = elig | unknown_house
    unk = b["structure"].fillna("") == "不明"
    study = b["in_study"].astype(bool)                    # inside the study area
    domain = b["in_domain"].astype(bool)                  # inside the simulation area
    # zones.tif marks the two flooded pockets (1 = west, 2 = east of the Yatagawa)
    zones_tif = IRIC / f"analysis_{run}" / "zones.tif"
    if zones_tif.exists():
        with rasterio.open(zones_tif) as zf:
            zarr = zf.read(1)
        zr, zc = rowcol(tf, cen.x.values, cen.y.values)
        zr, zc = np.clip(np.asarray(zr), 0, shape[0] - 1), np.clip(np.asarray(zc), 0, shape[1] - 1)
        b["zone"] = zarr[zr, zc]
    else:
        b["zone"] = 0
    modelled = b["zone"].isin([1, 2])        # the two pockets that receive water in the model

    # ---- Step 5: summary tables ----
    # say() prints a line and also keeps it, so it can be saved to a text file
    lines = []

    def say(s=""):
        print(s)
        lines.append(s)

    say("=" * 72)
    say(f"DAMAGE FROM SIMULATION RUN: {run}   (rule: 2019 Cabinet Office, floor {FLOOR_HEIGHT} m, shallowest wall)")
    say("=" * 72)
    e = b[elig]
    # GSI-based estimate vs simulation, for three areas (Table 5.2)
    table([("GSI", e.loc[study[elig], "damage_gsi"]), ("simulation", e.loc[study[elig], "damage_sim"])],
          f"STUDY AREA - wooden 1-2 storey houses ({int((elig & study).sum())})", say)
    table([("GSI", e.loc[domain[elig], "damage_gsi"]), ("simulation", e.loc[domain[elig], "damage_sim"]),
           ("sim centre", e.loc[domain[elig], "damage_sim_center"])],
          f"SIMULATION AREA - wooden 1-2 storey houses ({int((elig & domain).sum())})", say)
    table([("GSI", e.loc[modelled[elig], "damage_gsi"]), ("simulation", e.loc[modelled[elig], "damage_sim"])],
          f"MODELLED POCKETS ONLY (zones 1+2, west and east of the 谷田川) - wooden 1-2 storey houses "
          f"({int((elig & modelled).sum())})", say)
    # Sensitivity to depth (Table 5.3): shift every flooded house's depth by
    # -0.6, -0.3, 0 and +0.3 m and classify again
    ds = e.loc[study[elig], "depth_sim"].to_numpy()
    sens = [(f"depth {off:+.1f}m", pd.Series(classify(np.where(ds > WET, ds + off, ds))))   # shift wet houses only
            for off in (-0.6, -0.3, 0.0, 0.3)]
    table(sens, "STUDY AREA - how the simulated damage changes if all depths were off by this much", say)
    # Buildings without data: how many there are, and the damage if the small
    # ones are counted as wooden houses (Section 5.2)
    ep = b[b["eligible_plus_unknown"]]
    dp = (modelled & b["eligible_plus_unknown"])[b["eligible_plus_unknown"]]
    um = unk & modelled
    say(f"\n不明 buildings in the modelled pockets: {int(um.sum())}; of these "
        f"<= {UNKNOWN_MAX_AREA:.0f} m2: {int((um & (b.geometry.area <= UNKNOWN_MAX_AREA)).sum())}, "
        f"at most 2 storeys or unknown: {int((um & (storeys.isna() | storeys.between(1, 2))).sum())}, "
        f"not recorded as non-housing: {int((um & ~non_house).sum())}")
    say("  most common use recorded for them: " + ", ".join(
        f"{k or '(none)'} {v}" for k, v in usage[um].value_counts().head(6).items()))
    table([("sim + 不明", ep.loc[dp, "damage_sim"])],
          f"SENSITIVITY - modelled pockets, also counting {int((unknown_house & modelled).sum())} small "
          f"不明 buildings (<= {UNKNOWN_MAX_AREA:.0f} m2, at most 2 storeys) as wooden houses", say)

    # agreement GSI vs simulation, study area
    # (a cross table: how many houses got each combination of the two classes;
    #  the diagonal = houses with the same class from both methods)
    s = e[study[elig]]
    ct = pd.crosstab(s["damage_gsi"], s["damage_sim"]).reindex(index=CLASSES, columns=CLASSES, fill_value=0)
    same = int(np.trace(ct.to_numpy()))
    say(f"\nSTUDY AREA - GSI class (rows) vs simulation class (columns): same class for {same} of {len(s)} houses")
    say("  " + " " * 10 + "".join(f"{c:>8}" for c in CLASSES))
    for c in CLASSES:
        say(f"  {c:<10}" + "".join(f"{int(v):>8}" for v in ct.loc[c]))

    # timing
    # (median time when damaged houses were first flooded, and when the water peaked)
    dmg = e[domain[elig] & e["damage_sim"].isin(CLASSES[:4])]
    if len(dmg):
        say(f"\nTIMING (damaged houses, simulation area): flooded after median {np.nanmedian(dmg['t_flood_h']):.1f} h "
            f"(10-90%: {np.nanpercentile(dmg['t_flood_h'], 10):.1f}-{np.nanpercentile(dmg['t_flood_h'], 90):.1f} h); "
            f"peak depth at median {np.nanmedian(dmg['t_peak_h']):.1f} h")

    # ---- Step 6: damage timeline for the 3D visualizations ----
    # class from the running maximum of the wall depth
    # run_max keeps the highest depth reached SO FAR at each time step, so a
    # house's class can only stay the same or get worse (damage does not go
    # away when the water goes down).
    run_max = np.fmax.accumulate(np.nan_to_num(wall_min, nan=0.0), axis=0)
    ids = b["id"].astype(str).to_numpy() if "id" in b.columns else np.arange(n).astype(str)
    keep = np.where(b["eligible_plus_unknown"] & domain)[0]
    # Go through the time steps and write a row only when a house's class changes
    rows, prev = [], np.zeros(len(keep), dtype=int)
    for k, t in enumerate(times):
        cls = classify(run_max[k, keep])
        rank = np.array([RANK.get(c, 0) for c in cls])
        ch = np.nonzero(rank != prev)[0]                  # houses whose class changed
        rows += [(ids[keep[j]], int(t), cls[j]) for j in ch]
        prev = rank
    pd.DataFrame(rows, columns=["id", "time_s", "damage"]).to_csv(
        P / f"damage_timeline_{run}.csv", index=False, encoding="utf-8-sig")

    # ---- Save the results ----
    out = P / f"buildings_damage_sim_{run}.gpkg"
    b.to_file(out, layer="buildings", driver="GPKG")
    (P / f"damage_summary_{run}.txt").write_text("\n".join(lines), encoding="utf-8")
    print(f"\nSaved {out.name}, damage_timeline_{run}.csv and damage_summary_{run}.txt in {P}\nDone!")


if __name__ == "__main__":
    main()
