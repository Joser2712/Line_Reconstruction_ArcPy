#%%
# -*- coding: utf-8 -*-
"""
LA River segment reconstruction + flat-ended buffer rebuild
============================================================

Reconstruct missing segment centerlines from the master LA_River polyline
and the existing 0-30 m segment polygons, then rebuild:
  - 0-30 m FLAT buffers
  - 0-100 m FLAT buffers
  - 30-100 m outside-only rings

Run inside ArcGIS Pro. Existing source layers are not overwritten.
"""

import arcpy
import csv
import os
import re
from pathlib import Path

# ============================================================
# 1. SETTINGS
# ============================================================

MAP_NAME = "Buffers"
MASTER_RIVER_LAYER = "LA_River"
BUFFER_DISTANCE_M = 30.0
OUTER_DISTANCE_M = 100.0
MASTER_END_TOLERANCE_M = 1.0
MAX_PRIMARY_BOUNDARY_ADJUST_M = 25.0
SAME_SCALE_SNAP_TOLERANCE_M = 10.0
OVERLAP_AREA_TOLERANCE_M2 = 0.01
ADD_OUTPUTS_TO_MAP = True

# Export corrected polygon shapefiles for downstream analysis.
EXPORT_ROOT = Path(r"F:\USE_ME_ONLY\Flat_Buffer_Zones")
EXPORT_030_DIR = EXPORT_ROOT / "0_30m_FLAT"
EXPORT_30100_DIR = EXPORT_ROOT / "30_100m_FLAT"

# Canonical section name, reporting scale, current 0-30 m layer name
SECTION_SPECS = [
    # Primary
    ("West Valley", "Primary", "West_Valley_30m"),
    ("Mid Valley", "Primary", "Mid_Valley_30m"),
    ("East Valley", "Primary", "East_Valley_30m"),
    ("Narrows", "Primary", "Narrows_30m"),
    ("Heights", "Primary", "Heights_30m"),
    ("North Plain", "Primary", "North_Plain_30m"),
    ("Central Plain", "Primary", "Central_Plain_30m"),
    ("South Plain", "Primary", "South_Plain_30m"),
    ("Estuary", "Primary", "Estuary_30m"),

    # Secondary
    ("Sepulveda Basin", "Secondary", "Sepulveda_30m"),
    ("Griffith Park Bend", "Secondary", "Griffith_Park_30m"),
    ("Frogtown", "Secondary", "Frogtown_30m"),
    ("Downtown LA", "Secondary", "DTLA_30m"),
    ("Southeast LA", "Secondary", "Southeast_30m"),

    # Micro
    ("Canoga Park", "Micro", "Canoga_Park_North"),
    ("Sepulveda North", "Micro", "Sepulveda_North"),
    ("Griffith Park North", "Micro", "Griffith_Park_North"),
    ("Griffith Park South", "Micro", "Griffith_Park_South"),
    ("Los Feliz", "Micro", "LosFeliz_Buffer"),
    ("Frogtown North", "Micro", "Frogtown_North"),
    ("Bandini North", "Micro", "Bandini_North"),
    ("Bandini Central", "Micro", "Bandini_Central"),
    ("Gage South", "Micro", "Gage_South"),
    ("North Willow St", "Micro", "North_Willow_St"),
]

# ============================================================
# 2. HELPERS
# ============================================================

def msg(text):
    print(text)
    try:
        arcpy.AddMessage(text)
    except Exception:
        pass


def warn(text):
    print("WARNING:", text)
    try:
        arcpy.AddWarning(text)
    except Exception:
        pass


def safe_name(text):
    text = re.sub(r"[^A-Za-z0-9_]+", "_", str(text))
    return re.sub(r"_+", "_", text).strip("_")


def find_layer(map_obj, exact_name):
    matches = [
        lyr for lyr in map_obj.listLayers()
        if lyr.name.lower() == exact_name.lower()
    ]
    if not matches:
        raise RuntimeError(f"Required layer not found: {exact_name}")
    lyr = matches[0]
    if not lyr.isFeatureLayer:
        raise RuntimeError(f"Layer is not a feature layer: {exact_name}")
    return lyr



def geometry_has_content(geom):
    """Return True when an ArcPy geometry contains at least one point."""
    if geom is None:
        return False
    try:
        return int(geom.pointCount) > 0
    except Exception:
        # Fallback for unusual geometry wrappers.
        try:
            return geom.firstPoint is not None
        except Exception:
            return False

def union_layer_geometry(layer):
    geoms = [
        row[0]
        for row in arcpy.da.SearchCursor(layer, ["SHAPE@"])
        if geometry_has_content(row[0])
    ]
    if not geoms:
        raise RuntimeError(f"No valid geometry in layer: {layer.name}")
    out = geoms[0]
    for geom in geoms[1:]:
        out = out.union(geom)
    return out


def longest_polyline_part(polyline_geom, spatial_reference):
    if not geometry_has_content(polyline_geom):
        return None
    parts = []
    for part in polyline_geom:
        line = arcpy.Polyline(part, spatial_reference)
        if geometry_has_content(line) and line.length > 0:
            parts.append(line)
    return max(parts, key=lambda g: g.length) if parts else None


def point_measure_on_master(master_geom, point, spatial_reference):
    pg = arcpy.PointGeometry(point, spatial_reference)
    return float(master_geom.measureOnLine(pg, False))


def create_single_line_fc(
    out_path,
    line_geom,
    spatial_reference,
    section_name,
    section_type,
    source_layer,
    route_start_m,
    route_end_m,
):
    parent = os.path.dirname(out_path)
    name = os.path.basename(out_path)

    if arcpy.Exists(out_path):
        arcpy.management.Delete(out_path)

    arcpy.management.CreateFeatureclass(
        parent,
        name,
        "POLYLINE",
        spatial_reference=spatial_reference,
    )

    arcpy.management.AddField(out_path, "SECTION", "TEXT", field_length=80)
    arcpy.management.AddField(out_path, "SECTYPE", "TEXT", field_length=20)
    arcpy.management.AddField(out_path, "SOURCELYR", "TEXT", field_length=100)
    arcpy.management.AddField(out_path, "START_M", "DOUBLE")
    arcpy.management.AddField(out_path, "END_M", "DOUBLE")
    arcpy.management.AddField(out_path, "LENGTH_M", "DOUBLE")

    with arcpy.da.InsertCursor(
        out_path,
        ["SHAPE@", "SECTION", "SECTYPE", "SOURCELYR", "START_M", "END_M", "LENGTH_M"],
    ) as cur:
        cur.insertRow([
            line_geom,
            section_name,
            section_type,
            source_layer,
            route_start_m,
            route_end_m,
            line_geom.length,
        ])


def ensure_identity_fields(feature_class, section_name, section_type):
    existing = {f.name.upper() for f in arcpy.ListFields(feature_class)}
    if "SECTION" not in existing:
        arcpy.management.AddField(feature_class, "SECTION", "TEXT", field_length=80)
    if "SECTYPE" not in existing:
        arcpy.management.AddField(feature_class, "SECTYPE", "TEXT", field_length=20)

    arcpy.management.CalculateField(feature_class, "SECTION", repr(section_name), "PYTHON3")
    arcpy.management.CalculateField(feature_class, "SECTYPE", repr(section_type), "PYTHON3")


def get_single_geometry(feature_class):
    geoms = [
        row[0]
        for row in arcpy.da.SearchCursor(feature_class, ["SHAPE@"])
        if geometry_has_content(row[0])
    ]
    if not geoms:
        return None
    out = geoms[0]
    for geom in geoms[1:]:
        out = out.union(geom)
    return out

# ============================================================
# 3. CURRENT PROJECT + OUTPUT GDB
# ============================================================

aprx = arcpy.mp.ArcGISProject("CURRENT")
maps = aprx.listMaps(MAP_NAME)
if not maps:
    raise RuntimeError(
        f"Map named '{MAP_NAME}' was not found in the current ArcGIS Pro project."
    )
m = maps[0]
msg(f"Using ArcGIS Pro map: {m.name}")

project_home = Path(aprx.homeFolder)
output_folder = project_home / "LA_River_Flat_Buffer_Rebuild"
output_folder.mkdir(parents=True, exist_ok=True)

EXPORT_030_DIR.mkdir(parents=True, exist_ok=True)
EXPORT_30100_DIR.mkdir(parents=True, exist_ok=True)

gdb_name = "LA_River_Flat_Buffer_Rebuild.gdb"
gdb_path = output_folder / gdb_name
if not arcpy.Exists(str(gdb_path)):
    arcpy.management.CreateFileGDB(str(output_folder), gdb_name)

arcpy.env.overwriteOutput = True

msg("=" * 80)
msg("LA RIVER FLAT-BUFFER RECONSTRUCTION")
msg("=" * 80)
msg(f"Output GDB: {gdb_path}")

# ============================================================
# 4. MASTER RIVER
# ============================================================

river_layer = find_layer(m, MASTER_RIVER_LAYER)
master_geom = union_layer_geometry(river_layer)
sr = master_geom.spatialReference

if sr is None or sr.name in ("Unknown", ""):
    raise RuntimeError("LA_River has no valid spatial reference.")
if sr.type != "Projected":
    raise RuntimeError("LA_River must be projected before this script is run.")

linear_unit = (sr.linearUnitName or "").lower()
if "meter" not in linear_unit and "metre" not in linear_unit:
    raise RuntimeError(
        f"LA_River linear unit is '{sr.linearUnitName}', not meters. "
        "Use the meter-based projected analysis coordinate system first."
    )

master_length_m = float(master_geom.length)
msg(f"Spatial reference: {sr.name}")
msg(f"Master river length: {master_length_m:,.3f} m")

# ============================================================
# 5. FEATURE DATASETS
# ============================================================

dataset_names = ["Reconstructed_Lines", "Flat_0_30m", "Flat_0_100m", "Flat_30_100m"]
dataset_paths = {}
for ds_name in dataset_names:
    ds_path = str(gdb_path / ds_name)
    if not arcpy.Exists(ds_path):
        arcpy.management.CreateFeatureDataset(str(gdb_path), ds_name, sr)
    dataset_paths[ds_name] = ds_path

# ============================================================
# 6. RECONSTRUCT EACH SEGMENT'S ROUTE INTERVAL
# ============================================================

records = []
missing_primary_sources = []
msg("\nSTEP 1: Reconstructing route intervals...")

for section_name, section_type, source_layer_name in SECTION_SPECS:
    try:
        source_layer = find_layer(m, source_layer_name)
    except RuntimeError:
        # South Plain 0-30 m is not currently present in the Buffer map.
        # Because the Primary sections form a continuous river sequence,
        # South Plain can be reconstructed from the gap between the
        # corrected Central Plain and Estuary route intervals.
        if section_name == "South Plain" and section_type == "Primary":
            warn(
                "South_Plain_30m was not found in map 'Buffer'. "
                "South Plain will be reconstructed from the river interval "
                "between Central Plain and Estuary."
            )
            missing_primary_sources.append(section_name)
            continue
        raise

    source_poly = union_layer_geometry(source_layer)

    # The existing 30 m polygon clips the master centerline.
    clipped = master_geom.intersect(source_poly, 2)
    clipped_main = longest_polyline_part(clipped, sr)

    if clipped_main is None or clipped_main.length <= 0:
        raise RuntimeError(f"No usable LA_River line inside {source_layer_name}.")

    m1 = point_measure_on_master(master_geom, clipped_main.firstPoint, sr)
    m2 = point_measure_on_master(master_geom, clipped_main.lastPoint, sr)
    clip_min_m = min(m1, m2)
    clip_max_m = max(m1, m2)

    # Remove the approximate 30 m contribution of the old ROUND end caps.
    # Do not trim at the actual endpoints of the master LA River.
    raw_start_m = 0.0 if clip_min_m <= MASTER_END_TOLERANCE_M else clip_min_m + BUFFER_DISTANCE_M
    raw_end_m = master_length_m if clip_max_m >= master_length_m - MASTER_END_TOLERANCE_M else clip_max_m - BUFFER_DISTANCE_M

    if raw_end_m <= raw_start_m:
        raise RuntimeError(
            f"Invalid reconstructed interval for {section_name}: "
            f"{raw_start_m:.3f} to {raw_end_m:.3f} m"
        )

    records.append({
        "Section": section_name,
        "Section_Type": section_type,
        "Source_Layer": source_layer_name,
        "Clip_Start_m": clip_min_m,
        "Clip_End_m": clip_max_m,
        "Clip_Length_m": clip_max_m - clip_min_m,
        "Raw_Start_m": raw_start_m,
        "Raw_End_m": raw_end_m,
        "Final_Start_m": raw_start_m,
        "Final_End_m": raw_end_m,
        "Boundary_Adjustment": "",
    })

    msg(
        f"  {section_type:9s} | {section_name:22s} | "
        f"{raw_start_m:,.2f} to {raw_end_m:,.2f} m"
    )


# ============================================================
# 6B. INFER SOUTH PLAIN IF ITS 30 m SOURCE POLYGON IS MISSING
# ============================================================

if "South Plain" in missing_primary_sources:

    central = next(
        (r for r in records if r["Section"] == "Central Plain"),
        None
    )
    estuary = next(
        (r for r in records if r["Section"] == "Estuary"),
        None
    )

    if central is None or estuary is None:
        raise RuntimeError(
            "South Plain cannot be inferred because Central Plain and/or "
            "Estuary could not be reconstructed."
        )

    # South Plain is the Primary river interval between Central Plain
    # and Estuary. This works regardless of the digitized direction of
    # the LA_River polyline.
    if central["Raw_Start_m"] < estuary["Raw_Start_m"]:
        inferred_start_m = central["Raw_End_m"]
        inferred_end_m = estuary["Raw_Start_m"]
    else:
        inferred_start_m = estuary["Raw_End_m"]
        inferred_end_m = central["Raw_Start_m"]

    if inferred_end_m <= inferred_start_m:
        raise RuntimeError(
            "The inferred South Plain interval is invalid. "
            f"Start={inferred_start_m:.3f}, End={inferred_end_m:.3f}. "
            "Inspect Central Plain and Estuary geometry."
        )

    records.append({
        "Section": "South Plain",
        "Section_Type": "Primary",
        "Source_Layer": "INFERRED_FROM_CENTRAL_PLAIN_AND_ESTUARY",
        "Clip_Start_m": None,
        "Clip_End_m": None,
        "Clip_Length_m": None,
        "Raw_Start_m": inferred_start_m,
        "Raw_End_m": inferred_end_m,
        "Final_Start_m": inferred_start_m,
        "Final_End_m": inferred_end_m,
        "Boundary_Adjustment":
            "Inferred from gap between Central Plain and Estuary; ",
    })

    msg(
        "  Primary   | South Plain            | "
        f"INFERRED {inferred_start_m:,.2f} to "
        f"{inferred_end_m:,.2f} m"
    )


# ============================================================
# 7. PRIMARY SEGMENTS: MAKE BREAKPOINTS EXACTLY SHARED
# ============================================================

msg("\nSTEP 2: Harmonizing Primary break points...")
primary = sorted(
    [r for r in records if r["Section_Type"] == "Primary"],
    key=lambda r: r["Final_Start_m"],
)

if len(primary) != 9:
    raise RuntimeError(f"Expected 9 Primary sections, found {len(primary)}.")

for i in range(len(primary) - 1):
    left = primary[i]
    right = primary[i + 1]
    difference_m = right["Final_Start_m"] - left["Final_End_m"]

    if abs(difference_m) > MAX_PRIMARY_BOUNDARY_ADJUST_M:
        raise RuntimeError(
            f"Primary boundary between '{left['Section']}' and '{right['Section']}' "
            f"differs by {difference_m:.3f} m after reconstruction. "
            "Inspect these source polygons before continuing."
        )

    shared_boundary_m = (left["Final_End_m"] + right["Final_Start_m"]) / 2.0
    left["Final_End_m"] = shared_boundary_m
    right["Final_Start_m"] = shared_boundary_m

    note = f"Shared Primary break with {right['Section']} / {left['Section']}"
    left["Boundary_Adjustment"] += note + "; "
    right["Boundary_Adjustment"] += note + "; "

    msg(
        f"  {left['Section']} | {right['Section']} -> "
        f"shared break {shared_boundary_m:,.3f} m "
        f"(pre-adjust {difference_m:+.3f} m)"
    )

primary[0]["Final_Start_m"] = 0.0
primary[-1]["Final_End_m"] = master_length_m

# ============================================================
# 8. SECONDARY/MICRO: SNAP ONLY NEAR-TOUCHING BREAKPOINTS
# ============================================================

msg("\nSTEP 3: Snapping near-touching Secondary/Micro break points...")
for scale_name in ["Secondary", "Micro"]:
    scale_records = sorted(
        [r for r in records if r["Section_Type"] == scale_name],
        key=lambda r: r["Final_Start_m"],
    )

    for i in range(len(scale_records) - 1):
        left = scale_records[i]
        right = scale_records[i + 1]
        difference_m = right["Final_Start_m"] - left["Final_End_m"]

        if abs(difference_m) <= SAME_SCALE_SNAP_TOLERANCE_M:
            shared_boundary_m = (left["Final_End_m"] + right["Final_Start_m"]) / 2.0
            left["Final_End_m"] = shared_boundary_m
            right["Final_Start_m"] = shared_boundary_m

            note = f"Snapped {scale_name} break with {right['Section']} / {left['Section']}"
            left["Boundary_Adjustment"] += note + "; "
            right["Boundary_Adjustment"] += note + "; "

            msg(
                f"  {scale_name}: {left['Section']} | {right['Section']} -> "
                f"shared break {shared_boundary_m:,.3f} m "
                f"(pre-adjust {difference_m:+.3f} m)"
            )

# ============================================================
# 9. BUILD RECONSTRUCTED LINES + FLAT BUFFERS
# ============================================================

msg("\nSTEP 4: Building reconstructed lines and FLAT buffers...")
output_index = []

for rec in records:
    section_name = rec["Section"]
    section_type = rec["Section_Type"]
    start_m = rec["Final_Start_m"]
    end_m = rec["Final_End_m"]

    line_geom = master_geom.segmentAlongLine(start_m, end_m, False)
    base = safe_name(section_name)

    line_fc = os.path.join(dataset_paths["Reconstructed_Lines"], f"{base}_LINE_RECON")
    buffer_30_fc = os.path.join(dataset_paths["Flat_0_30m"], f"{base}_0_30m_FLAT")
    buffer_100_fc = os.path.join(dataset_paths["Flat_0_100m"], f"{base}_0_100m_FLAT")
    ring_fc = os.path.join(dataset_paths["Flat_30_100m"], f"{base}_30_100m_FLAT")

    create_single_line_fc(
        line_fc, line_geom, sr, section_name, section_type,
        rec["Source_Layer"], start_m, end_m
    )

    arcpy.analysis.Buffer(
        line_fc,
        buffer_30_fc,
        f"{BUFFER_DISTANCE_M} Meters",
        "FULL",
        "FLAT",
        "NONE",
        method="PLANAR",
    )
    ensure_identity_fields(buffer_30_fc, section_name, section_type)

    arcpy.analysis.Buffer(
        line_fc,
        buffer_100_fc,
        f"{OUTER_DISTANCE_M} Meters",
        "FULL",
        "FLAT",
        "NONE",
        method="PLANAR",
    )
    ensure_identity_fields(buffer_100_fc, section_name, section_type)

    # Erase only this section's own 30 m polygon from its own 100 m polygon.
    arcpy.analysis.PairwiseErase(buffer_100_fc, buffer_30_fc, ring_fc)
    ensure_identity_fields(ring_fc, section_name, section_type)

    # --------------------------------------------------------
    # EXPORT CORRECTED POLYGONS TO:
    # F:\USE_ME_ONLY\Flat_Buffer_Zones
    # --------------------------------------------------------
    export_030 = str(
        EXPORT_030_DIR / f"{base}_0_30m_FLAT.shp"
    )
    export_30100 = str(
        EXPORT_30100_DIR / f"{base}_30_100m_FLAT.shp"
    )

    if arcpy.Exists(export_030):
        arcpy.management.Delete(export_030)

    if arcpy.Exists(export_30100):
        arcpy.management.Delete(export_30100)

    arcpy.conversion.ExportFeatures(
        buffer_30_fc,
        export_030
    )

    arcpy.conversion.ExportFeatures(
        ring_fc,
        export_30100
    )

    output_index.append({
        "Section": section_name,
        "Section_Type": section_type,
        "Line_FC": line_fc,
        "Buffer_30_FC": buffer_30_fc,
        "Buffer_100_FC": buffer_100_fc,
        "Ring_30_100_FC": ring_fc,
        "Export_0_30m_SHP": export_030,
        "Export_30_100m_SHP": export_30100,
    })

    msg(f"  Built: {section_type:9s} | {section_name}")

# ============================================================
# 10. ROUTE-MEASURE QA CSV
# ============================================================

recon_csv = output_folder / "Reconstruction_Route_Measure_QA.csv"
with open(recon_csv, "w", newline="", encoding="utf-8-sig") as f:
    fieldnames = [
        "Section", "Section_Type", "Source_Layer",
        "Clip_Start_m", "Clip_End_m", "Clip_Length_m",
        "Raw_Start_m", "Raw_End_m",
        "Final_Start_m", "Final_End_m", "Final_Length_m",
        "Boundary_Adjustment",
    ]
    writer = csv.DictWriter(f, fieldnames=fieldnames)
    writer.writeheader()

    for r in sorted(
        records,
        key=lambda x: (
            {"Primary": 0, "Secondary": 1, "Micro": 2}[x["Section_Type"]],
            x["Final_Start_m"],
        ),
    ):
        row = dict(r)
        row["Final_Length_m"] = r["Final_End_m"] - r["Final_Start_m"]
        writer.writerow(row)

# ============================================================
# 11. SAME-SCALE POLYGON OVERLAP QA
# ============================================================

msg("\nSTEP 5: Checking corrected same-scale polygon overlap...")
overlap_csv = output_folder / "Corrected_Same_Scale_Overlap_QA.csv"
qa_rows = []

for zone_label, path_field in [
    ("0-30 m", "Buffer_30_FC"),
    ("30-100 m", "Ring_30_100_FC"),
]:
    for scale_name in ["Primary", "Secondary", "Micro"]:
        items = [x for x in output_index if x["Section_Type"] == scale_name]
        geom_cache = {x["Section"]: get_single_geometry(x[path_field]) for x in items}

        for i in range(len(items)):
            for j in range(i + 1, len(items)):
                a = items[i]
                b = items[j]
                ga = geom_cache[a["Section"]]
                gb = geom_cache[b["Section"]]
                if ga is None or gb is None:
                    continue

                inter = ga.intersect(gb, 4)
                overlap_area = float(inter.area) if geometry_has_content(inter) else 0.0

                if overlap_area > OVERLAP_AREA_TOLERANCE_M2:
                    pct_a = overlap_area / ga.area * 100.0 if ga.area else 0.0
                    pct_b = overlap_area / gb.area * 100.0 if gb.area else 0.0
                    qa_rows.append({
                        "Zone": zone_label,
                        "Section_Type": scale_name,
                        "Section_A": a["Section"],
                        "Section_B": b["Section"],
                        "Overlap_Area_m2": overlap_area,
                        "Pct_A_Overlap": pct_a,
                        "Pct_B_Overlap": pct_b,
                    })

with open(overlap_csv, "w", newline="", encoding="utf-8-sig") as f:
    fieldnames = [
        "Zone", "Section_Type", "Section_A", "Section_B",
        "Overlap_Area_m2", "Pct_A_Overlap", "Pct_B_Overlap",
    ]
    writer = csv.DictWriter(f, fieldnames=fieldnames)
    writer.writeheader()
    writer.writerows(qa_rows)

# ============================================================
# 12. OPTIONAL MAP ADD
# ============================================================

if ADD_OUTPUTS_TO_MAP:
    for x in output_index:
        m.addDataFromPath(x["Buffer_30_FC"])
        m.addDataFromPath(x["Ring_30_100_FC"])

# ============================================================
# 13. FINAL REPORT
# ============================================================

msg("\n" + "=" * 80)
msg("REBUILD COMPLETE")
msg("=" * 80)
msg(f"Output GDB: {gdb_path}")
msg(f"Reconstruction QA: {recon_csv}")
msg(f"Corrected overlap QA: {overlap_csv}")

if not qa_rows:
    msg(
        f"PASS: No same-scale polygon overlap greater than "
        f"{OVERLAP_AREA_TOLERANCE_M2} m² was detected."
    )
else:
    warn(
        f"{len(qa_rows)} same-scale overlap pair(s) remain. "
        "Review the overlap QA CSV before rerunning the thesis analysis."
    )

msg(
    "NEXT: visually inspect the reconstructed lines and corrected buffers, "
    "especially Griffith Park North/South and all Primary break points."
)
msg("DONE.")
