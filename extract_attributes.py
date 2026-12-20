"""
extract_attributes.py
---------------------
Reads the PLATEAU building files (.gml) directly and pulls out the
attributes the QGIS plugin did not show (thesis Section 3.3):

  * Structure type (構造種別) and fireproof structure type (耐火構造種別)
  * Official flood risk per building (river, L1/L2 scale, depth, rank)

Outputs (in C:\\flood_koriyama\\data\\processed\\):
  building_details.csv   one row per building (structure)
  building_flood_risk.csv one row per building x river x scale
  buildings_full.gpkg    buildings.gpkg + structure columns (if buildings.gpkg exists)

What it does, in short:
  1. Goes through every building in every .gml file.
  2. Reads its structure-type code and official flood-risk records, and turns
     each code into its Japanese label using PLATEAU's code lists.
  3. Saves the results as two CSV tables and prints a summary.
  4. Joins the structure type to the building shapes (buildings.gpkg), using
     each building's id, to make buildings_full.gpkg.

Run from Miniforge Prompt:
    conda activate flood
    cd C:\\flood_koriyama\\scripts
    python extract_attributes.py
"""

import csv
import os
import xml.etree.ElementTree as ET
from pathlib import Path

# ---------- Settings (change only if your folders differ) ----------
BASE = Path(r"C:\flood_koriyama")
# Folder with the PLATEAU building files (.gml), one file per map square
BLDG_DIR = BASE / "data" / "processed" / "bldg"
# Folder with PLATEAU's code lists, which translate codes (e.g. 601) into labels
CODELIST_DIR = BASE / "data" / "raw" / "plateau" / "codelists"
OUT_DIR = BASE / "data" / "processed"
# Building shapes exported from QGIS, which the structure type is joined to
BUILDINGS_GPKG = OUT_DIR / "buildings.gpkg"
# --------------------------------------------------------------------

# The attribute that holds each building's unique id (bldg_...) in CityGML
GML_ID = "{http://www.opengis.net/gml}id"
# Code lists already read, kept so each file is only read once
_codelists = {}
FLOOD_TAGS = set()  # flood-related element names seen (for troubleshooting)


def local(tag):
    """Tag name without its namespace, e.g. '{...}Building' -> 'Building'."""
    return tag.rsplit("}", 1)[-1]


def load_codelist(filename):
    """Load a PLATEAU code list (code -> Japanese label), cached."""
    if filename not in _codelists:
        table = {}
        path = CODELIST_DIR / filename
        if path.exists():
            for _, el in ET.iterparse(path):
                if local(el.tag) == "Definition":
                    code = label = None
                    for child in el:
                        name = local(child.tag)
                        if name == "name":
                            code = (child.text or "").strip()
                        elif name == "description":
                            label = (child.text or "").strip()
                    if code:
                        table[code] = label
        _codelists[filename] = table
    return _codelists[filename]


def first(el, name):
    """First element (including el's descendants) with this local name."""
    for d in el.iter():
        if d is not el and local(d.tag) == name:
            return d
    return None


def decode(el):
    """Return (code, label) for a coded element, using its codeSpace list."""
    if el is None:
        return "", ""
    code = (el.text or "").strip()
    space = el.get("codeSpace")
    label = load_codelist(os.path.basename(space)).get(code, "") if space else ""
    return code, label


def parse_files():
    details, floods = [], []
    # Find all .gml files and stop with a message if there are none
    files = sorted(BLDG_DIR.glob("*.gml"))
    if not files:
        raise SystemExit(f"No .gml files found in {BLDG_DIR}")
    if not CODELIST_DIR.exists():
        print(f"WARNING: code list folder not found ({CODELIST_DIR}); labels will be empty.")

    # Read each file piece by piece (iterparse), so large files do not fill the memory
    for gml in files:
        count = 0
        for _, el in ET.iterparse(gml, events=("end",)):
            if local(el.tag) != "Building":
                continue
            bid = el.get(GML_ID, "")
            # Structure type and fireproof structure type: a code and its label
            s_code, s_label = decode(first(el, "buildingStructureType"))
            f_code, f_label = decode(first(el, "fireproofStructureType"))
            details.append({
                "id": bid,
                "structure_code": s_code, "structure": s_label,
                "fireproof_code": f_code, "fireproof": f_label,
            })
            # Look inside the building for its official flood-risk records.
            # A building can have several: one per river and flood scale (L1/L2).
            for fr in el.iter():
                tag = local(fr.tag)
                if "Flood" in tag:
                    FLOOD_TAGS.add(tag)
                # Name differs by spec version: BuildingRiverFloodingRiskAttribute (v2)
                # or RiverFloodingRiskAttribute (v3/v4)
                if not tag.endswith("RiverFloodingRiskAttribute"):
                    continue
                # river name, flood scale (L1 = planned scale, L2 = maximum scale), depth rank
                _, river = decode(first(fr, "description"))
                scale_code, scale = decode(first(fr, "scale"))
                _, rank = decode(first(fr, "rank"))
                _, admin = decode(first(fr, "adminType"))
                depth_el = first(fr, "depth")
                floods.append({
                    "id": bid, "river": river, "scale": scale or scale_code,
                    "admin": admin, "rank": rank,
                    "depth_m": (depth_el.text or "").strip() if depth_el is not None else "",
                })
            count += 1
            # free the memory used by this building before reading the next one
            el.clear()
        print(f"  {gml.name}: {count} buildings")
    return details, floods


def write_csv(rows, path, fields):
    with open(path, "w", newline="", encoding="utf-8-sig") as f:  # utf-8-sig opens cleanly in Excel
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    print(f"Saved {path}")


def summarize(details, floods):
    # Prints the totals that are checked in Section 3.3 (count check)
    import pandas as pd
    d = pd.DataFrame(details)
    print(f"\nTotal buildings: {len(d)}")
    print("\nStructure types (構造種別):")
    print(d["structure"].replace("", "(empty)").value_counts().to_string())
    if floods:
        f = pd.DataFrame(floods)
        print("\nOfficial flood-risk records (river / scale):")
        print(f.groupby(["river", "scale"]).size().to_string())
    else:
        print("\nNo flood-risk records found.")
        if FLOOD_TAGS:
            print("Flood-related element names seen in the files:", ", ".join(sorted(FLOOD_TAGS)))


def join_to_buildings(details):
    if not BUILDINGS_GPKG.exists():
        print(f"\n{BUILDINGS_GPKG.name} not found yet - skipping the join.")
        print("Finish saving buildings.gpkg in QGIS, then run this script again.")
        return
    import geopandas as gpd
    import pandas as pd
    b = gpd.read_file(BUILDINGS_GPKG)
    if "id" not in b.columns:
        print("\nbuildings.gpkg has no 'id' column - cannot join. Tell Claude which column holds bldg_... ids.")
        return
    # Join the structure columns to the building shapes by their id.
    # how="left" keeps every shape, even if no attributes are found for it.
    merged = b.merge(pd.DataFrame(details), on="id", how="left")
    # count how many shapes received a structure code (join check)
    matched = merged["structure_code"].fillna("").ne("").sum()
    out = OUT_DIR / "buildings_full.gpkg"
    merged.to_file(out, layer="buildings", driver="GPKG")
    print(f"\nJoined structure to {matched} of {len(merged)} buildings -> {out}")


def main():
    # The main steps, in order
    print("Reading building files...")
    details, floods = parse_files()
    write_csv(details, OUT_DIR / "building_details.csv",
              ["id", "structure_code", "structure", "fireproof_code", "fireproof"])
    write_csv(floods, OUT_DIR / "building_flood_risk.csv",
              ["id", "river", "scale", "admin", "rank", "depth_m"])
    summarize(details, floods)
    join_to_buildings(details)
    print("\nDone!")


if __name__ == "__main__":
    main()
