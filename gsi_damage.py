"""
gsi_damage.py
-------------
Damage estimate from GSI's flood-depth map, without a simulation
(thesis Section 4.3). Uses the map tiles downloaded by gsi_depth_tiles.py.

1. Turns GSI's colors into depths (m) using the legend's color ramp
   (white = 0 m ... dark blue = 6.5 m or more).
2. Reads the water depth at each building: at every corner of its footprint
   (= its walls) and at its centre.
3. Applies the 2019 Cabinet Office rule to wooden 1-2 storey houses, using the
   SHALLOWEST depth at the walls, as the official survey does.
4. Prints damage counts for the study area and the simulation area, next to the
   shares in Koriyama's official damage certificates.

Outputs (in C:\\flood_koriyama\\data\\processed\\):
  gsi_depth_m.tif           GSI depth in metres (open in QGIS)
  buildings_damage_gsi.gpkg buildings + depth and damage-class columns

Run from Miniforge Prompt:
    conda activate flood
    cd C:\\flood_koriyama\\scripts
    python gsi_damage.py
"""

from pathlib import Path

import numpy as np

# ---------- Settings ----------
# Folders and input files
BASE = Path(r"C:\flood_koriyama")
P = BASE / "data" / "processed"
RGB_TIF = P / "gsi_depth_rgb.tif"     # GSI's coloured depth map, joined into one image
BUILDINGS = P / "buildings_full.gpkg" # PLATEAU buildings with structure type (Section 3.3)
STUDY = P / "study_area.gpkg"         # outline of the study area
DOMAIN = P / "sim_domain.gpkg"        # outline of the simulation area
FLOOR_HEIGHT = 0.5            # assumed floor height above ground (m)
WOODEN = "木造・土蔵造"        # PLATEAU's label for wooden buildings
MAX_STOREYS = 2               # the rule covers houses of 1 or 2 storeys
# Official 罹災証明 counts for Koriyama, 2019 (as of Sept 2020)
OFFICIAL = {"全壊": 1488, "大規模半壊": 2134, "半壊": 5180, "一部損壊": 2611}
# ------------------------------

# Legend ramp read from GSI's 推定浸水深 legend (depth m, R, G, B)
# Each entry is one colour on the legend: its depth, then its red, green and
# blue values (0-255). Lighter colours = shallower water.
RAMP = [
    (0.00, 247, 251, 254), (0.12, 241, 246, 252), (0.22, 238, 244, 251), (0.32, 235, 242, 250),
    (0.42, 232, 241, 249), (0.53, 229, 239, 248), (0.63, 226, 238, 247), (0.73, 223, 236, 247),
    (0.84, 221, 234, 245), (0.94, 218, 232, 244), (1.04, 215, 230, 243), (1.15, 212, 228, 243),
    (1.25, 209, 226, 242), (1.35, 206, 224, 241), (1.46, 204, 223, 241), (1.56, 203, 221, 240),
    (1.66, 198, 219, 239), (1.76, 194, 217, 237), (1.87, 190, 215, 236), (1.97, 186, 214, 234),
    (2.07, 181, 212, 232), (2.18, 176, 210, 230), (2.28, 172, 208, 229), (2.38, 167, 205, 227),
    (2.48, 163, 205, 226), (2.59, 157, 202, 225), (2.69, 151, 198, 224), (2.79, 145, 194, 222),
    (2.90, 140, 191, 220), (3.00, 133, 188, 219), (3.10, 128, 185, 218), (3.21, 122, 182, 217),
    (3.31, 115, 178, 216), (3.41, 111, 176, 214), (3.51, 105, 172, 212), (3.62, 101, 170, 210),
    (3.72, 95, 166, 208), (3.82, 92, 163, 206), (3.93, 86, 159, 206), (4.03, 82, 156, 203),
    (4.13, 77, 153, 202), (4.24, 73, 150, 199), (4.34, 69, 146, 198), (4.44, 64, 141, 195),
    (4.54, 61, 138, 193), (4.65, 57, 133, 190), (4.75, 53, 130, 189), (4.85, 49, 126, 187),
    (4.96, 45, 122, 185), (5.06, 41, 118, 183), (5.16, 39, 114, 180), (5.26, 36, 111, 177),
    (5.37, 32, 106, 174), (5.47, 29, 103, 170), (5.57, 26, 98, 168), (5.68, 23, 95, 165),
    (5.78, 20, 90, 161), (5.88, 19, 87, 157), (5.99, 19, 81, 149), (6.09, 19, 76, 142),
    (6.19, 19, 71, 133), (6.29, 19, 66, 126), (6.50, 11, 57, 118),
]

# The damage classes, from worst to none
CLASSES = ["全壊", "大規模半壊", "半壊", "一部損壊", "浸水なし"]


def colors_to_depth(rgba):
    """Map each RGBA pixel to depth via the nearest legend color. Returns depth, match distance."""
    # For every pixel, find the legend colour that is closest to it and use
    # that colour's depth. "Closest" = smallest straight-line distance between
    # the two colours' red, green and blue values (Section 4.3).
    ramp = np.array(RAMP, dtype=float)
    alpha = rgba[3] > 0                          # pixels that are not transparent = flooded
    rgb = rgba[:3].astype(np.uint32)
    # Speed-up: many pixels share the same colour, so pack each colour into one
    # number and compare only the distinct colours with the legend.
    packed = (rgb[0] << 16) | (rgb[1] << 8) | rgb[2]
    uniq, inv = np.unique(packed[alpha], return_inverse=True)
    uc = np.stack([uniq >> 16, (uniq >> 8) & 255, uniq & 255], axis=1).astype(float)
    # squared colour distance from every distinct colour to every legend colour
    d2 = ((uc[:, None, :] - ramp[None, :, 1:]) ** 2).sum(axis=2)
    nearest = d2.argmin(axis=1)                  # the closest legend colour
    depth = np.zeros(alpha.shape, dtype="float32")
    dist = np.zeros(alpha.shape, dtype="float32")
    depth[alpha] = ramp[nearest, 0][inv]         # its depth, put back on every pixel
    dist[alpha] = np.sqrt(d2[np.arange(len(uniq)), nearest])[inv]   # how close the match was
    return depth, dist, alpha


def classify(depth, floor=FLOOR_HEIGHT):
    # Turns water depths at the wall (m) into damage classes (Table 4.1).
    # The conditions are checked in order, and the first one that is true wins:
    # no data -> 範囲外, not flooded -> 浸水なし, below the floor -> 一部損壊,
    # 0 to <1.0 m above the floor -> 半壊, 1.0 to <1.8 m -> 大規模半壊,
    # 1.8 m or more -> 全壊.
    above = depth - floor                        # depth above the floor
    return np.select(
        [~np.isfinite(depth), depth <= 0, above < 0, above < 1.0, above < 1.8],
        ["範囲外", "浸水なし", "一部損壊", "半壊", "大規模半壊"],
        default="全壊")


def summary(df, col, title):
    # Prints one table: the number of houses in each damage class, their share
    # of all damaged houses, and the official share for the whole city.
    counts = df[col].value_counts()
    damaged = sum(counts.get(c, 0) for c in CLASSES[:4])
    off_total = sum(OFFICIAL.values())
    print(f"\n{title}  ({len(df)} eligible houses, {damaged} damaged)")
    print("  class         houses   share of damaged   official share (city)")
    for c in CLASSES:
        n = counts.get(c, 0)
        share = f"{n / damaged:6.1%}" if damaged and c != "浸水なし" else "     -"
        off = f"{OFFICIAL[c] / off_total:6.1%}" if c in OFFICIAL else "     -"
        print(f"  {c:<10} {n:>8}   {share:>16}   {off:>20}")


def main():
    import geopandas as gpd
    import pandas as pd
    import rasterio
    import shapely
    from rasterio.transform import rowcol

    # 1. Colors -> depth
    with rasterio.open(RGB_TIF) as src:
        rgba, prof, tf, crs = src.read(), src.profile.copy(), src.transform, src.crs
    depth, dist, alpha = colors_to_depth(rgba)
    flooded = alpha.sum()
    # Report how well the colours matched the legend (the 1.9 in Section 4.3)
    print(f"Flooded pixels: {flooded:,}")
    print(f"Legend match: average color distance {dist[alpha].mean():.1f} "
          f"(0 = exact; under ~10 is good); {(dist[alpha] > 20).mean():.1%} of pixels poorly matched")
    print(f"Depth range: {depth[alpha].min():.2f} - {depth[alpha].max():.2f} m, "
          f"median {np.median(depth[alpha]):.2f} m")
    # Save the depths as a new map with one value (metres) per pixel
    for key in ("photometric", "alpha"):
        prof.pop(key, None)
    prof.update(count=1, dtype="float32", nodata=None)
    with rasterio.open(P / "gsi_depth_m.tif", "w", **prof) as f:
        f.write(depth, 1)
    print(f"Saved {P / 'gsi_depth_m.tif'}")

    # 2. Buildings and sample points (footprint corners + centre)
    b = gpd.read_file(BUILDINGS)
    study = gpd.read_file(STUDY).to_crs(b.crs)
    domain = gpd.read_file(DOMAIN).to_crs(b.crs)
    # mark which buildings are inside the study area and the simulation area
    b["in_study"] = b.intersects(study.union_all() if hasattr(study, "union_all") else study.unary_union)
    b["in_domain"] = b.intersects(domain.union_all() if hasattr(domain, "union_all") else domain.unary_union)

    # coords = every corner of every footprint; idx = which building it belongs to
    coords, idx = shapely.get_coordinates(b.geometry.values, return_index=True)
    corners = gpd.GeoSeries(gpd.points_from_xy(coords[:, 0], coords[:, 1]), crs=b.crs).to_crs(crs)
    centres = b.geometry.centroid.to_crs(crs)

    def sample(points):
        # Reads the depth map at each point; points outside the map get NaN (no data)
        rows, cols = rowcol(tf, points.x.values, points.y.values)   # coordinates -> pixel row/column
        rows, cols = np.asarray(rows), np.asarray(cols)
        ok = (rows >= 0) & (rows < depth.shape[0]) & (cols >= 0) & (cols < depth.shape[1])
        out = np.full(len(rows), np.nan, dtype="float32")
        out[ok] = depth[rows[ok], cols[ok]]
        return out

    # group the corner depths by building, and keep the shallowest and deepest
    corner_depth = pd.Series(sample(corners)).groupby(idx)
    b["depth_min"] = corner_depth.min().reindex(range(len(b))).values      # shallowest wall point
    b["depth_max"] = corner_depth.max().reindex(range(len(b))).values
    b["depth_center"] = sample(centres)

    # 3. Eligibility and damage class
    # The rule applies only to wooden, 1-2 storey, residential houses
    # (apartment buildings, 共同住宅, are excluded).
    storeys = pd.to_numeric(b.get("storeysAboveGround"), errors="coerce")
    usage = b.get("usage").fillna("").astype(str)
    b["eligible"] = ((b["structure"] == WOODEN) & storeys.between(1, MAX_STOREYS)
                     & usage.str.contains("住宅") & ~usage.str.contains("共同住宅"))
    b["damage_gsi"] = classify(b["depth_min"].values)          # main result (shallowest wall)
    b["damage_gsi_center"] = classify(b["depth_center"].values) # sensitivity check

    out = P / "buildings_damage_gsi.gpkg"
    b.to_file(out, layer="buildings", driver="GPKG")
    print(f"Saved {out}")

    # 4. Summaries
    e = b[b["eligible"]]
    print(f"\nEligible houses (wooden, 1-{MAX_STOREYS} storeys, residential): {len(e)} of {len(b)} buildings"
          f"  [{int(storeys.isna().sum())} buildings had no storey count]")
    summary(e[e["in_study"]], "damage_gsi", "STUDY AREA - shallowest wall depth (main result)")
    summary(e[e["in_study"]], "damage_gsi_center", "STUDY AREA - centre depth (sensitivity check)")
    summary(e[e["in_domain"]], "damage_gsi", "SIMULATION AREA - shallowest wall depth")
    print("\nNote: official shares are for all of Koriyama (all causes), so compare the pattern, not exact numbers.")
    print("Done!")


if __name__ == "__main__":
    main()
