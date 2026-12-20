"""
make_iric_input.py
------------------
Prepares everything iRIC (Nays2DFlood) needs (thesis Section 4.4).

Nays2DFlood only lets water ENTER at the edges of the grid. So besides the
terrain with walls, this script digs a narrow "feeder channel" inside the
walls from each breach / overflow point to the nearest grid edge, and cuts a
gap through the levee at the breach. In iRIC, the inflow is set where each
feeder meets the edge; the water then runs through the feeder and comes out
exactly at the breach.

Points closer than 500 m to each other (the two 谷田川 breaches) share ONE
feeder and one inflow; iRIC then decides how the water splits between them.

Outputs (in C:\\flood_koriyama\\data\\iric\\):
  iric_dem_10m.tif / .csv     terrain for test runs (csv = x,y,z points)
  iric_dem_5m.tif  / .csv     terrain for the final run
  feeders_10m.tif / _5m.tif   1 = feeder channel, 2 = breach gap, 3 = added levee wall
  inflow_edges_10m.csv / _5m  where to put each inflow on the grid edge in iRIC
  hydrograph_initial.csv      time (s) and discharge (m3/s) for each inflow
  hydro_inflow1.csv, ...      one file per inflow for iRIC (seconds; *_hours.csv = hours)
  grid_setup_10m.txt / _5m    exact iRIC grid coordinates and inflow node locations
  calibration_targets.txt     numbers to compare the simulation against

What it does, in short:
  1. Turns the 5 m elevation data into a 10 m grid, and raises the rivers and
     everything outside the model area to 300 m, so they act as walls.
  2. For each breach, carves a feeder channel from the river to a grid edge,
     cuts a gap through the levee, and adds walls along the feeder.
  3. Writes the terrain and the inflow locations in the formats iRIC reads.
  4. Calculates the flood volume from GSI's map and makes the triangular
     inflow hydrograph (4.8 million m3, peak at 4 h, end at 12 h).

Run from Miniforge Prompt:
    conda activate flood
    cd C:\\flood_koriyama\\scripts
    python make_iric_input.py
"""

import csv
import heapq
from pathlib import Path

import numpy as np

# ---------- Settings ----------
# Folders and input files
BASE = Path(r"C:\flood_koriyama")
P = BASE / "data" / "processed"
OUT = BASE / "data" / "iric"
DEM = P / "dem5m_old_domain.tif"          # pre-flood terrain
DOMAIN = P / "sim_domain.gpkg"
NO_FLOW = P / "noflow.gpkg"               # hand-drawn river areas (made in QGIS)
POINTS = P / "breach_point.gpkg"
GSI_DEPTH = P / "gsi_depth_m.tif"
BUILDINGS = P / "buildings_damage_gsi.gpkg"
STUDY = P / "study_area.gpkg"
# Height given to walls (rivers and the area outside the model), so water can never cross them
WALL = 300.0                 # m, far above any flood level
CELLS = (10, 5)              # grid sizes to prepare (m)
UPSTREAM_EDGE = "W"          # iRIC rectangular grids number i from west (xmin) to east, and
                             # Nays2DFlood's upstream end is i = 1, so the WEST edge is upstream
GROUP_DIST = 500.0           # m; points closer than this share one feeder
GAP_WIDTH = 30.0             # m; default width of a breach gap cut through the levee
# Per-breach gap widths (m), by point name - a calibration setting.
# Gaps are cut as an odd number of grid nodes: 30 m -> 3 nodes, 50 m -> 5, 70 m -> 7.
# iRIC averages cell corners, so the open width for the water is one cell less (3 nodes = 20 m).
GAP_WIDTHS = {"上行合": 30.0, "下行合": 70.0}
TARGET_MAX = 150.0           # m; a point further than this from the bank is snapped to the bank
TRACE_WL = 227.84            # measured flood-trace water level near the confluence (TP m)
DURATION_H, PEAK_H = 12, 4   # starting hydrograph shape: triangle, 12 h long, peak at 4 h
END_H = 14                   # hydrograph files (and so the iRIC run) end here; the flood settles by ~14 h
VOLUME_FACTOR = 1.2          # GSI map is after the peak, so start with 20% more water
SHARES = {"谷田川左岸": 0.4, "谷田川右岸": 0.3, "阿武隈川越水": 0.3}   # starting guess
# ------------------------------

# Neighbour directions on the grid: N8 = all 8 surrounding cells, N4 = only up/down/left/right
N8 = [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)]
N4 = [(-1, 0), (1, 0), (0, -1), (0, 1)]
# The four edges of the grid (north, east, south, west) and the edge facing each one
EDGES = ("N", "E", "S", "W")
OPPOSITE = {"N": "S", "S": "N", "E": "W", "W": "E"}


def neighbours_any(mask, offsets):
    """True where any neighbour (given offsets) is True."""
    h, w = mask.shape
    out = np.zeros_like(mask, dtype=bool)
    for dr, dc in offsets:
        src = mask[max(0, dr):h + min(0, dr), max(0, dc):w + min(0, dc)]
        out[max(0, -dr):h + min(0, -dr), max(0, -dc):w + min(0, -dc)] |= src
    return out


def line_cells(r0, c0, r1, c1):
    """Bresenham line between two cells, inclusive."""
    cells, dr, dc = [], abs(r1 - r0), abs(c1 - c0)
    sr, sc = (1 if r1 > r0 else -1), (1 if c1 > c0 else -1)
    err, r, c = dr - dc, r0, c0
    while True:
        cells.append((r, c))
        if (r, c) == (r1, c1):
            return cells
        e2 = 2 * err
        if e2 > -dc:
            err -= dc; r += sr
        if e2 < dr:
            err += dr; c += sc


def snap_to_bank(rc, active, river):
    """Nearest active cell touching a river-wall cell."""
    bank = active & neighbours_any(river, N8)
    rr, cc = np.nonzero(bank)
    if len(rr) == 0:
        raise ValueError("No river bank cells found")
    k = np.argmin((rr - rc[0]) ** 2 + (cc - rc[1]) ** 2)
    return int(rr[k]), int(cc[k])


# Nearest cell in a mask to a given cell
def nearest(rc, mask):
    rr, cc = np.nonzero(mask)
    k = np.argmin((rr - rc[0]) ** 2 + (cc - rc[1]) ** 2)
    return int(rr[k]), int(cc[k])


def dijkstra(start, wall, cost):
    """Shortest paths through wall cells only (8-connected; diagonal steps are fixed later).
    Returns dist and predecessor (flat index)."""
    h, w = wall.shape
    dist = np.full(h * w, np.inf)
    pred = np.full(h * w, -1, dtype=np.int64)
    s = start[0] * w + start[1]
    dist[s] = 0.0
    heap = [(0.0, s)]
    while heap:
        d, i = heapq.heappop(heap)
        if d > dist[i]:
            continue
        r, c = divmod(i, w)
        for dr, dc in N8:
            rr, cc = r + dr, c + dc
            if 0 <= rr < h and 0 <= cc < w and wall[rr, cc]:
                j = rr * w + cc
                nd = d + cost[rr, cc] * (1.4142 if dr and dc else 1.0)
                if nd < dist[j]:
                    dist[j], pred[j] = nd, i
                    heapq.heappush(heap, (nd, j))
    return dist.reshape(h, w), pred


# List of the cells along one edge of the grid
def edge_cells(shape, edge):
    h, w = shape
    if edge == "N":
        return [(0, c) for c in range(w)]
    if edge == "S":
        return [(h - 1, c) for c in range(w)]
    if edge == "W":
        return [(r, 0) for r in range(h)]
    return [(r, w - 1) for r in range(h)]


def build_feeders(z, wall_value, river, groups, gap_cells=3, lane_cells=3, leak_margin=1.5,
                  target_max_cells=15, upstream=None):
    """
    z: elevation grid with walls (= wall_value); river: bool mask of river-wall cells.
    groups: list of dicts {"name": str, "members": [(name, (row, col))]}
    Modifies a copy of z: carves a feeder lane from each group's river hub to a grid edge,
    and opens breach gaps from the hub to each member's bank cell.
    Returns z_new, feeder_mask (1 lane, 2 gap), info list, chosen edges.
    """
    # Step 1: for each group of breach points, find the river cell ("hub") the water
    # comes from, and the cheapest route from it, through wall cells only, to each grid edge.
    z = z.copy()
    wall = z >= wall_value
    active = ~wall
    near_active = neighbours_any(active, N8)
    # route length matters most; a small extra cost keeps feeders slightly away from land
    # (levee walls are added afterwards anyway)
    cost = np.where(near_active, 1.5, 1.0)
    feeder = np.zeros(z.shape, dtype=np.uint8)
    h, w = z.shape
    results = []
    for g in groups:
        banks = []
        for nm, rc in g["members"]:
            b = snap_to_bank(rc, active, river)
            # breach target: the user's point if it is close to the bank (behind the levee),
            # otherwise the bank cell itself (overflow over the levee crest)
            far = np.hypot(rc[0] - b[0], rc[1] - b[1]) > target_max_cells
            t = b if (far or not active[rc]) else rc
            banks.append((nm, b, t))
        grounds = [float(z[t]) for _, _, t in banks]
        cr = int(round(np.mean([b[0] for _, b, _ in banks])))
        cc = int(round(np.mean([b[1] for _, b, _ in banks])))
        hub = nearest((cr, cc), river & wall)
        # the feeder bed is set 0.3 m below the lowest breach ground, so water flows out of it
        bed = min(grounds) - 0.3
        # shortest routes from the hub to every wall cell (Dijkstra's algorithm)
        dist, pred = dijkstra(hub, wall, cost)
        best = {}
        for e in EDGES:
            cand = [(dist[rc], rc) for rc in edge_cells(z.shape, e) if np.isfinite(dist[rc])]
            if cand:
                best[e] = min(cand)
        results.append(dict(group=g, banks=banks, grounds=grounds, hub=hub, bed=bed,
                            dist=dist, pred=pred, best=best))

    # Step 2: choose which grid edge is upstream, and which edge each feeder ends on.
    # choose the upstream edge U (downstream = opposite, no inflow allowed there).
    # The two edges next to U are iRIC's side boundaries, which also accept inflow.
    # At least one feeder must end on U, so try forcing each group onto U.
    choice, best_score = None, np.inf
    for U in (EDGES if upstream is None else [upstream]):
        D = OPPOSITE[U]
        opts = [{e: v for e, v in res["best"].items() if e != D} for res in results]
        if any(not o for o in opts):
            continue
        for k in range(len(results)):
            if U not in opts[k]:
                continue
            picks, score = [], 0.0
            for j, o in enumerate(opts):
                e = U if j == k else min(o, key=lambda key: o[key][0])
                picks.append(e)
                score += o[e][0]
            if score < best_score:
                choice, best_score = (U, D, picks), score
    if choice is None:
        msg = ["Could not route feeders to the grid edges through wall cells."]
        for res in results:
            reach = ", ".join(f"{e} ({v[0]:.0f})" for e, v in res["best"].items()) or "NONE"
            msg.append(f"  {res['group']['name']}: reachable edges {reach}")
        msg.append("A group with NONE means its river area does not connect to the outside walls:")
        msg.append("in QGIS, extend that noflow polygon so it touches the edge of sim_domain.")
        raise ValueError("\n".join(msg))
    U, D, picks = choice

    # Step 3: carve each feeder into the terrain and cut its breach gaps.
    info = []
    for res, e in zip(results, picks):
        _, end = res["best"][e]
        # reconstruct path end -> hub
        path, i = [], end[0] * w + end[1]
        while i != -1:
            path.append(divmod(int(i), w))
            if path[-1] == res["hub"]:
                break
            i = res["pred"][i]
        path = path[::-1]
        # turn diagonal steps into 4-connected ones (water cannot flow through a corner)
        fixed, forced = [path[0]], 0
        for (r0, c0), (r1, c1) in zip(path[:-1], path[1:]):
            if r0 != r1 and c0 != c1:
                a, b = (r1, c0), (r0, c1)
                if wall[a] or wall[b]:
                    mid = a if wall[a] else b
                else:
                    mid = a if z[a] >= z[b] else b
                    forced += 1
                fixed.append(mid)
            fixed.append((r1, c1))
        path = fixed
        lane = set(path)
        # widen the lane to lane_cells nodes everywhere - also into land if the river is thin.
        # iRIC averages the 4 corner nodes of each cell, so a lane only 1 node wide would
        # leave every cell half on a wall (about 262 m) and block the flow.
        rad = lane_cells // 2
        for (r, c) in list(path):
            for dr in range(-rad, rad + 1):
                for dc in range(-rad, rad + 1):
                    rr, cc = r + dr, c + dc
                    if 0 <= rr < h and 0 <= cc < w:
                        lane.add((rr, cc))
        for rc in lane:
            z[rc] = res["bed"]
            feeder[rc] = 1
        # breach gaps: hub -> each member bank cell, lowered to that bank's ground
        for (nm, b, t), gnd in zip(res["banks"], res["grounds"]):
            gc = gap_cells.get(nm, 3) if isinstance(gap_cells, dict) else gap_cells
            grad = max(1, gc // 2)
            for (r, c) in line_cells(res["hub"][0], res["hub"][1], t[0], t[1]):
                for dr in range(-grad, grad + 1):
                    for dc in range(-grad, grad + 1):
                        rr, cc = r + dr, c + dc
                        if 0 <= rr < h and 0 <= cc < w and feeder[rr, cc] != 1:
                            if wall[rr, cc] or z[rr, cc] > gnd:
                                z[rr, cc] = gnd          # cut through levee / river wall
                            feeder[rr, cc] = 2           # always mark, so it stays open
        leaks = 0
        edge_run = [rc for rc in lane if (e == "N" and rc[0] == 0) or (e == "S" and rc[0] == h - 1)
                    or (e == "W" and rc[1] == 0) or (e == "E" and rc[1] == w - 1)]
        info.append(dict(name=res["group"]["name"], edge=e, edge_cells=sorted(edge_run),
                         lane_len=len(path), bed=res["bed"], hub=res["hub"], forced=forced,
                         banks=[(nm, b, rc) for nm, b, rc in res["banks"]], leaks=leaks))
    # Levee walls: land cells touching a feeder (other than the breach gaps) become wall,
    # so water can only leave a feeder through its breach gap.
    lane_all = feeder == 1
    add = neighbours_any(lane_all, N8) & (z < wall_value) & (feeder == 0)
    z[add] = wall_value
    feeder[add] = 3
    for it in info:
        it["walls_added"] = int(add.sum())
    return z, feeder, info, (U, D)


def union(gdf):
    """Merge all shapes into one, repairing invalid ones first (buffer(0))."""
    geoms = gdf.geometry.buffer(0)
    geoms = geoms[~geoms.is_empty]
    return geoms.union_all() if hasattr(geoms, "union_all") else geoms.unary_union


def group_points(names, xy):
    """Cluster points closer than GROUP_DIST (simple single-linkage)."""
    groups = []
    for i in range(len(names)):
        for g in groups:
            if any(np.hypot(xy[i][0] - xy[j][0], xy[i][1] - xy[j][1]) < GROUP_DIST for j in g):
                g.append(i)
                break
        else:
            groups.append([i])
    return groups


def main():
    import geopandas as gpd
    import rasterio
    from rasterio.features import geometry_mask
    from rasterio.transform import from_origin, rowcol
    from rasterio.warp import reproject, Resampling

    # ---- Read the inputs ----
    OUT.mkdir(parents=True, exist_ok=True)
    with rasterio.open(DEM) as src:
        dem, tf0, crs, nod = src.read(1), src.transform, src.crs, src.nodata
        left, bottom, right, top = src.bounds
        res0 = src.res[0]

    domain = gpd.read_file(DOMAIN).to_crs(crs)
    nf = gpd.read_file(NO_FLOW).to_crs(crs)
    dom_geoms = [g for g in domain.geometry if g is not None and not g.is_empty]
    nf_geoms = [g for g in nf.geometry.buffer(0) if g is not None and not g.is_empty]

    # Breach and overflow points, with their names and starting share of the inflow
    pts = gpd.read_file(POINTS).to_crs(crs)
    raw = list(pts["name"]) if "name" in pts.columns else [None] * len(pts)
    names = [str(n) if (n is not None and str(n) != "nan") else f"point{i + 1}" for i, n in enumerate(raw)]
    xy = [(g.x, g.y) for g in pts.geometry]
    shares = [SHARES.get(n) for n in names]
    if None in shares or abs(sum(shares) - 1) > 1e-6:
        shares = [1 / len(names)] * len(names)
    # points closer than GROUP_DIST share one feeder and one inflow
    groups = group_points(names, xy)
    group_names = ["+".join(names[i] for i in g) for g in groups]
    group_shares = [sum(shares[i] for i in g) for g in groups]
    print("Inflow groups (one feeder each):")
    for gn, gs in zip(group_names, group_shares):
        print(f"  {gn}: {gs:.0%} of the inflow")

    # ---- Build the terrain for each grid size (10 m for the runs) ----
    grids = {}
    for cell in CELLS:
        # resample the 5 m elevation data to the grid size (average of the cells)
        if abs(cell - res0) < 1e-6:
            arr, tf = dem.astype("float32").copy(), tf0
        else:
            w, h = int((right - left) // cell), int((top - bottom) // cell)
            tf = from_origin(left, top, cell, cell)
            arr = np.full((h, w), nod if nod is not None else -9999, dtype="float32")
            reproject(dem, arr, src_transform=tf0, src_crs=crs, src_nodata=nod,
                      dst_transform=tf, dst_crs=crs, dst_nodata=nod, resampling=Resampling.average)
        shape = arr.shape
        inside = geometry_mask(dom_geoms, shape, tf, invert=True)
        # all_touched: every cell a river polygon touches becomes river, so thin rivers stay continuous
        river = (geometry_mask(nf_geoms, shape, tf, invert=True, all_touched=True)
                 if nf_geoms else np.zeros(shape, bool))
        bad = (arr == nod) if nod is not None else np.zeros(shape, bool)
        # walls: everything outside the model area, the rivers, and cells with no data
        z = arr.copy()
        z[~inside | river | bad] = WALL

        # grid cell of each breach point, by group
        grp = []
        for g, gn in zip(groups, group_names):
            members = []
            for i in g:
                r, c = rowcol(tf, xy[i][0], xy[i][1])
                members.append((names[i], (int(np.clip(r, 0, shape[0] - 1)), int(np.clip(c, 0, shape[1] - 1)))))
            grp.append({"name": gn, "members": members})
        # carve the feeders and breach gaps (see build_feeders above)
        z, feeder, info, (U, D) = build_feeders(
            z, WALL, river, grp,
            gap_cells={n: max(3, 2 * int(round(GAP_WIDTHS.get(n, GAP_WIDTH) / cell / 2 - 0.5)) + 1)
                       for n in names},
            lane_cells=3, target_max_cells=int(TARGET_MAX / cell), upstream=UPSTREAM_EDGE)
        grids[cell] = (z, tf)

        # ---- Save the terrain, the feeder map and the x, y, z points for iRIC ----
        prof = dict(driver="GTiff", width=shape[1], height=shape[0], count=1, crs=crs,
                    transform=tf, compress="deflate")
        with rasterio.open(OUT / f"iric_dem_{cell}m.tif", "w", dtype="float32", **prof) as f:
            f.write(z, 1)
        with rasterio.open(OUT / f"feeders_{cell}m.tif", "w", dtype="uint8", nodata=0, **prof) as f:
            f.write(feeder, 1)
        rows, cols = np.indices(shape)
        xs, ys = tf.c + (cols + 0.5) * tf.a, tf.f + (rows + 0.5) * tf.e
        with open(OUT / f"iric_dem_{cell}m.csv", "w", newline="") as f:
            wr = csv.writer(f)
            wr.writerow(["x", "y", "z"])
            for x, y, v in zip(xs.ravel(), ys.ravel(), z.ravel()):
                wr.writerow([f"{x:.2f}", f"{y:.2f}", f"{v:.3f}"])

        active = z < WALL
        print(f"\n{cell} m grid: {shape[1]} x {shape[0]} cells, {active.sum():,} active "
              f"({active.sum() * cell * cell / 1e6:.2f} km2)")
        print(f"  iRIC edges: UPSTREAM end = {U} edge, DOWNSTREAM end = {D} edge")
        # where each inflow meets the grid edge, so it can be set in iRIC
        with open(OUT / f"inflow_edges_{cell}m.csv", "w", newline="", encoding="utf-8-sig") as f:
            wr = csv.writer(f)
            wr.writerow(["inflow", "edge", "x_min", "x_max", "y_min", "y_max", "feeder_bed_m"])
            for it in info:
                rr = [r for r, _ in it["edge_cells"]]; cc = [c for _, c in it["edge_cells"]]
                x0, x1 = tf.c + min(cc) * cell, tf.c + (max(cc) + 1) * cell
                y1, y0 = tf.f - min(rr) * cell, tf.f - (max(rr) + 1) * cell
                wr.writerow([it["name"], it["edge"], f"{x0:.1f}", f"{x1:.1f}", f"{y0:.1f}", f"{y1:.1f}",
                             f"{it['bed']:.2f}"])
                snaps = ", ".join(f"{nm} moved {np.hypot(b[0] - p[0], b[1] - p[1]) * cell:.0f} m to the bank"
                                  for nm, b, p in it["banks"])
                print(f"  {it['name']}: feeder {it['lane_len'] * cell / 1000:.2f} km to the {it['edge']} edge "
                      f"(x {x0:.0f}-{x1:.0f}, y {y0:.0f}-{y1:.0f}), bed {it['bed']:.2f} m; {snaps}")
                if it["forced"]:
                    print(f"    note: feeder squeezed past land at {it['forced']} corner(s)")
            print(f"  Added {info[0]['walls_added']} cells of levee wall along the feeders "
                  f"(water can only leave a feeder through its breach gap)")

        # iRIC grid settings: put grid NODES on the cell centres of this terrain
        hgt, wid = shape
        nx0, nx1 = tf.c + cell / 2, tf.c + (wid - 0.5) * cell
        ny0, ny1 = tf.f - (hgt - 0.5) * cell, tf.f - cell / 2
        L = [f"iRIC grid settings for the {cell} m terrain (iric_dem_{cell}m.csv)",
             "Grid algorithm: 矩形領域の格子を生成 (rectangular region)",
             f"  Xmin = {nx0:.2f}", f"  Xmax = {nx1:.2f}",
             f"  Ymin = {ny0:.2f}", f"  Ymax = {ny1:.2f}",
             f"  Grid spacing (X and Y) = {cell} m   ->  {wid} x {hgt} grid nodes",
             "",
             f"Boundary edges: UPSTREAM end (i = 1) = {U} edge, DOWNSTREAM end (i = imax) = {D} edge",
             "  sides: S edge = j = 1, N edge = j = jmax (check by hovering over a grid node in iRIC)", ""]
        for k, it in enumerate(info, 1):
            rr = [r for r, _ in it["edge_cells"]]; cc = [c for _, c in it["edge_cells"]]
            xs_n = [tf.c + (c + 0.5) * cell for c in cc]; ys_n = [tf.f - (r + 0.5) * cell for r in rr]
            L += [f"Inflow {k}: {it['name']}  ->  hydro_inflow{k}.csv",
                  f"  edge: {it['edge']}",
                  f"  select the grid nodes with x {min(xs_n):.2f} to {max(xs_n):.2f}, "
                  f"y {min(ys_n):.2f} to {max(ys_n):.2f}  ({len(it['edge_cells'])} nodes)", ""]
        (OUT / f"grid_setup_{cell}m.txt").write_text("\n".join(L), encoding="utf-8")
        print(f"  iRIC grid settings -> grid_setup_{cell}m.txt")

    # ---- Check: how many buildings lie under the no-flow (river) areas ----
    if BUILDINGS.exists() and nf_geoms:
        b = gpd.read_file(BUILDINGS).to_crs(crs)
        covered = b.intersects(union(nf))
        study = union(gpd.read_file(STUDY).to_crs(crs))
        elig = b["eligible"].astype(bool) if "eligible" in b.columns else covered & False
        print(f"\nBuildings touching no-flow areas: {int(covered.sum())} of {len(b)}"
              f"  (eligible houses: {int((covered & elig).sum())}, "
              f"of which in study area: {int((covered & elig & b.intersects(study)).sum())})")

    # ---- Calibration targets from GSI's depth map (Section 3.5) ----
    # Flood volume = sum of (depth x cell area) over all flooded cells; each 10 m cell is 100 m2.
    z10, tf10 = grids[10]
    with rasterio.open(GSI_DEPTH) as g:
        d = np.zeros(z10.shape, dtype="float32")
        reproject(g.read(1), d, src_transform=g.transform, src_crs=g.crs,
                  dst_transform=tf10, dst_crs=crs, resampling=Resampling.average)
    active = z10 < WALL
    vol = float((d * active).sum() * 100.0)
    flooded = active & (d > 0.05)
    wse = (z10 + d)[flooded]
    lines = [f"GSI flooded area inside the model: {flooded.sum() * 100 / 1e6:.2f} km2",
             f"GSI flood volume inside the model: {vol / 1e6:.2f} million m3",
             f"GSI water-surface elevation: median {np.median(wse):.2f} m, "
             f"90th percentile {np.percentile(wse, 90):.2f} m",
             f"Measured flood-trace level near the confluence: {TRACE_WL:.2f} m"]

    # ---- Inflow hydrograph: a triangle that rises to its peak at 4 h and ends at 12 h ----
    # Volume of a triangle = 1/2 x duration x peak, so peak = 2 x volume / duration (Section 3.5).
    # (one column per inflow group)
    v_in = vol * VOLUME_FACTOR
    T, tp = DURATION_H * 3600, PEAK_H * 3600
    q_peak = 2 * v_in / T
    with open(OUT / "hydrograph_initial.csv", "w", newline="", encoding="utf-8-sig") as f:
        wr = csv.writer(f)
        wr.writerow(["time_s"] + group_names)
        # discharge at time t: rising before the peak, falling after it, zero after 12 h
        for t in range(0, END_H * 3600 + 1, 600):
            q = q_peak * t / tp if t <= tp else (q_peak * (T - t) / (T - tp) if t <= T else 0.0)
            wr.writerow([t] + [f"{q * s:.2f}" for s in group_shares])
    # one inflow file per feeder, in seconds and in hours
    for k, (gn, gs) in enumerate(zip(group_names, group_shares), 1):
        with open(OUT / f"hydro_inflow{k}.csv", "w", newline="") as f:
            wr = csv.writer(f)
            wr.writerow(["time_s", "discharge_m3s"])
            for t in range(0, END_H * 3600 + 1, 600):
                q = q_peak * t / tp if t <= tp else (q_peak * (T - t) / (T - tp) if t <= T else 0.0)
                wr.writerow([t, f"{q * gs:.2f}"])
        with open(OUT / f"hydro_inflow{k}_hours.csv", "w", newline="") as f:
            wr = csv.writer(f)
            wr.writerow(["time_h", "discharge_m3s"])
            for t in range(0, END_H * 3600 + 1, 600):
                q = q_peak * t / tp if t <= tp else (q_peak * (T - t) / (T - tp) if t <= T else 0.0)
                wr.writerow([f"{t / 3600:.4f}", f"{q * gs:.2f}"])
    lines += [f"Starting total inflow volume: {v_in / 1e6:.2f} million m3 (GSI volume x {VOLUME_FACTOR})",
              f"Starting peak discharge (all inflows): {q_peak:.1f} m3/s at {PEAK_H} h, over {DURATION_H} h",
              "Split: " + ", ".join(f"{n} {s:.0%}" for n, s in zip(group_names, group_shares))]
    (OUT / "calibration_targets.txt").write_text("\n".join(lines), encoding="utf-8")
    print("\nCalibration targets:")
    for ln in lines:
        print("  " + ln)
    print(f"\nAll files saved in {OUT}\nDone!")


if __name__ == "__main__":
    main()
