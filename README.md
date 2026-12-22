LA River Centerline Reconstruction and Flat-Ended Buffer Generation
Author: Jose Coreas Guzman
Language: Python / ArcPy
Platform: ArcGIS Pro
Research area: Environmental Science, Geospatial Science, Urban Heat Islands
Overview
This script reconstructs individual Los Angeles River segment centerlines from a master river polyline and existing 30-meter buffer polygons. It generates corrected flat-ended buffer zones for spatial analysis of environmental conditions and land surface temperature along the Los Angeles River.

The workflow addresses overlapping distance zones and reduces overlap associated with rounded buffer endpoints. The resulting polygons provide a reproducible spatial foundation for subsequent remote sensing and statistical analyses.
Objectives
- Reconstruct missing river segment centerlines using linear referencing.
- Harmonize adjacent Primary section boundaries.
- Snap near-touching Secondary and Micro section boundaries.
- Generate flat-ended 0–30 m and 0–100 m buffers.
- Generate exclusive 30–100 m outer zones using Pairwise Erase.
- Quantify remaining same-scale polygon overlap.
- Export corrected polygons and quality assurance reports.
Study Area
The workflow includes 24 named Los Angeles River sections organized into three reporting scales.
Primary (9)	Secondary (5)	Micro (10)
West Valley	Sepulveda Basin	Canoga Park
Mid Valley	Griffith Park Bend	Sepulveda North
East Valley	Frogtown	Griffith Park North
Narrows	Downtown LA	Griffith Park South
Heights	Southeast LA	Los Feliz
North Plain		Frogtown North
Central Plain		Bandini North
South Plain		Bandini Central
Estuary		Gage South
		North Willow St
Requirements
- ArcGIS Pro with its Python environment and ArcPy.
- An ArcGIS Pro license supporting flat-ended Buffer and Pairwise Erase operations.
- An open ArcGIS Pro project containing a map named Buffers.
- A master polyline layer named LA_River and the source polygon layers defined in SECTION_SPECS.
- A projected, meter-based coordinate system. Input geometries should share the same spatial reference.
- Write access to the project home folder and configured export directory.
Python standard-library dependencies: csv, os, re, and pathlib.
Methodology
1. Centerline reconstruction
The master river polyline is intersected with each existing 30 m section polygon. The longest clipped polyline part is retained, and its endpoints are converted into route measures along the master river using measureOnLine().

An approximate 30 m correction is applied at each non-terminal endpoint to account for the original rounded buffer caps. The actual master river endpoints are preserved. If the South Plain source layer is missing, its interval is inferred from the gap between Central Plain and Estuary.
2. Boundary harmonization
Primary sections are sorted by their route measures. Adjacent endpoints are replaced by a shared midpoint when their initial discrepancy is no greater than 25 m. Larger discrepancies stop execution for inspection. The first and last Primary sections are extended to the master route endpoints.

Secondary and Micro sections are processed separately. Near-touching boundaries within 10 m are snapped to a shared midpoint.
3. Flat-ended buffer construction
Reconstructed centerlines are extracted using segmentAlongLine(). ArcPy Buffer generates planar, full-sided, flat-ended polygons at distances of 30 m and 100 m without dissolving features.
Zone	Definition
0–30 m	Immediate river environment
0–100 m	Intermediate polygon used to construct the outer zone
30–100 m	Exclusive outer zone, with a nominal width of 70 m on each side
The outer zone is calculated as:
30–100 m zone = 0–100 m flat buffer − 0–30 m flat buffer
arcpy.analysis.PairwiseErase() removes each section's own inner polygon from its corresponding 100 m polygon. This avoids treating the full 0–100 m buffer as an independent distance zone.
4. Spatial quality assurance
The script records original and corrected route measures, reconstructed lengths, and boundary adjustments. Polygon intersections are evaluated between pairs of sections within the same reporting scale and distance zone.

Overlap exceeding 0.01 m² is reported with its area and percentage relative to each affected polygon.
Configuration
Parameter	Default
MAP_NAME	Buffers
MASTER_RIVER_LAYER	LA_River
BUFFER_DISTANCE_M	30 m
OUTER_DISTANCE_M	100 m
MASTER_END_TOLERANCE_M	1 m
MAX_PRIMARY_BOUNDARY_ADJUST_M	25 m
SAME_SCALE_SNAP_TOLERANCE_M	10 m
OVERLAP_AREA_TOLERANCE_M2	0.01 m²
ADD_OUTPUTS_TO_MAP	True
EXPORT_ROOT	F:\USE_ME_ONLY\Flat_Buffer_Zones
Update the map name, source layer names, and export path to match your local project before running.
Execution
1. Open the ArcGIS Pro project containing the required layers.
2. Confirm the master river and source polygons use the appropriate projected coordinate system.
3. Open an ArcGIS Pro Notebook or the Python Window.
4. Run the reconstruction script.
5. Review the generated QA reports and visually inspect the corrected boundaries before extracting raster observations.
If running a saved Python script from the ArcGIS Pro Python Window, use:
exec(open(r"C:\path\to\Line_Reconstruction.py", encoding="utf-8").read())
The filename above is illustrative. The script uses arcpy.mp.ArcGISProject("CURRENT") and therefore requires the active ArcGIS Pro project.
Outputs
The following outputs are created under the ArcGIS Pro project home folder:
LA_River_Flat_Buffer_Rebuild/
├── LA_River_Flat_Buffer_Rebuild.gdb/
│   ├── Reconstructed_Lines/
│   ├── Flat_0_30m/
│   ├── Flat_0_100m/
│   └── Flat_30_100m/
├── Reconstruction_Route_Measure_QA.csv
└── Corrected_Same_Scale_Overlap_QA.csv
Corrected polygon shapefiles are also exported to:
F:\USE_ME_ONLY\Flat_Buffer_Zones\
├── 0_30m_FLAT\
└── 30_100m_FLAT\
A complete successful run is expected to produce 24 reconstructed centerlines, 72 buffer/outer-zone feature classes, and 48 exported polygon shapefiles (excluding shapefile companion files).

Original input layers are not intentionally overwritten. However, previously generated outputs at the configured destinations are replaced on reruns. Back up existing results if needed.
Downstream Applications
The corrected polygons are intended for subsequent extraction and analysis of:
- Land Surface Temperature (LST)
- Normalized Difference Vegetation Index (NDVI)
- Modified Normalized Difference Water Index (mNDWI)
- Normalized Difference Built-up Index (NDBI)
Raster extraction, spectral classification, point-level QA, aggregation, correlation analysis, and statistical modeling are separate downstream processes and are not performed by this script.
Limitations
- The 30 m endpoint correction is an approximation; reconstructed centerlines are not guaranteed to reproduce the original endpoints exactly.
- Retaining only the longest clipped line part may omit relevant disconnected portions of complex sections.
- The workflow assumes a coherent master river route and compatible source geometries.
- Flat-ended buffers reduce endpoint overlap but do not guarantee its elimination at bends or complex boundaries.
- The overlap report checks sections within the same reporting scale and distance zone. Cross-scale and cross-zone overlap checks are not included.
- Non-overlapping distance zones do not eliminate spatial autocorrelation or dependence among nested sections and repeated observations.
- South Plain reconstruction, if required, is inferred rather than directly recovered from its source polygon.
Review both QA reports, verify spatial reference compatibility, inspect reconstructed boundaries, and validate point membership before proceeding with statistical analysis.
Research Context
Developed as part of a Los Angeles River urban heat and environmental remote sensing research workflow. The script supports reproducible comparison of near-river and surrounding environmental conditions across multiple spatial reporting scales.
Keywords
ArcPy, ArcGIS Pro, GIS, linear referencing, centerline reconstruction, flat-ended buffers, spatial quality assurance, Los Angeles River, remote sensing, urban heat islands.
