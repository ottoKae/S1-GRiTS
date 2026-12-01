# Materials reference data

The science record's `S1GRiTS_Ecuador_reference_materials_20261128.zip`
supplements the main source-data ZIP. Extract both into `manuscript_analysis_review1/`.
The new files are under `reference_data/ecuador/` and the original frozen
land-cover experiment paths. No existing scientific result is recalculated.

- `Ecuador_eight_class_reference.gpkg`: one `reference_polygons` layer,
  38,622 features, eight classes across 17MPU and 17MQV, EPSG:32717.
- `class_sources.csv`: dataset, year, original source layer and class selection.
  Banana's source year remains unspecified. These are fixed reference labels.
- `reference_class_counts.csv`: includes absent tile/class combinations.
- `sample_reference_links.csv`: 33,981 released sample rows mapped to unique
  `reference_id` values; original sample IDs remain unchanged. Teak's original
  OBJECTID is not unique across polygons, so the linkage follows the exact
  original sort-and-first selection rather than joining blindly on OBJECTID.
- `Ecuador_tile_burst_coverage.gpkg`: national mainland/45-tile/667-burst
  coverage and study tiles, plus the separately frozen 33/46 observed-burst
  enrollments used by the four study panels.
- `ecuador_tile_burst_links.csv` preserves the archived national lookup;
  `study_enrolled_burst_members.csv` preserves observed study enrollment.
  The old national lookup has 32/42 memberships for the two study tiles;
  these are different selections and must not be interchanged.
- `SOURCE_PROVENANCE.json`, `MEMBER_MANIFEST.csv`, `VALIDATION.json`: source
  identities, checksums, and actual validation results.

The reference vector preserves individual polygons and can overlap. The
experimental class rasters apply the original pixel-centre rule, crop
precedence and conflicting-crop exclusion. Complete frozen MAG land-cover
subsets are included so natural-cover overlap order is preserved. The two
13,402,921-pixel class masks reproduce exactly; all four Figure 3 study-panel
footprint-count arrays and tile masks also reproduce exactly.

The existing `src/q2_crop_class_frame.py` and `src/figure3_burst_geometry.py`
document the original construction rules. The packaged GPKGs and lookup CSVs
provide their frozen geometry selections without requiring a current download
of the upstream grid. The archive README describes direct use in QGIS.

MAG attribution: http://geoportal.agricultura.gob.ec/ . OPERA grid upstream:
https://github.com/opera-adt/dist-s1-enumerator . Third-party terms and
attribution remain applicable. This preparation does not allocate a DOI.
