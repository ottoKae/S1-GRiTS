# Display input sources and distribution status

Checked on 30 November 2026. The prepared display supplement is a local replay
candidate, not a published attachment. The checks below concern the exact
selected inputs; a public download link alone is not a new license grant.

| Input | Evidence | Packaging decision |
|---|---|---|
| Natural Earth land/context | Provider declares its vector and raster maps public domain | Retain dataset identity and optional Natural Earth credit |
| Nass watershed | Frozen feature is `WHSE_BASEMAPPING.FWA_NAMED_WATERSHEDS_POLY.4962`, named Nass River; the official catalog identifies the Open Government Licence – British Columbia | Retain provider attribution and license link with the selected boundary |
| Terneysky boundary | Frozen and current geoBoundaries metadata agree on `RUS-ADM2-50074027`, source OpenStreetMap/Wambacher and ODbL 1.0 | Retain OpenStreetMap/geoBoundaries attribution, the original metadata and the ODbL link; keep the boundary's terms distinct from the repository code license |
| `17MPU_Esri_Hillshade_Zoom10.tif` | Filename identifies an Esri background, but its acquisition method is not recorded. World Hillshade item terms distinguish online use from offline export; Esri's summary restricts basemap redistribution | Do not include this TIFF in a public redistribution until its applicable rights are established. A paper map and a reusable georeferenced background are different deliverables |
| `S1_GRiTS_Ecuador_Copernicus_Hillshade_Expanded.tif` | Copernicus GLO-30 has a distribution/adaptation license with attribution obligations; the retained TIFF's precise generation history is not yet linked to that product | Recover its generating source/product identity before assigning those terms to this file |
| Ecuador mainland and Amazonia sensu stricto boundaries | Frozen geometry is available, but its original provider/release has not been established | Retain locally; obtain the source link or generating script before public repackaging |
| MAG crop and land-cover layers | Source dataset names and geometry selections are recorded. Two crop XML sidecars contain `Autorizacion de la CONALI`, but their titles identify administrative boundaries rather than the crop datasets | Treat this as inconsistent inherited metadata, neither proof of a crop redistribution ban nor a verified open license. Obtain dataset-specific terms |
| Frozen MGRS/OPERA grid inputs | Historical grid identities are retained in the existing reference-data provenance; upstream OPERA enumeration is linked there | Preserve original identities and upstream attribution; do not substitute a newly downloaded grid or extend the code license to third-party data |
| Author-generated panels and Q2 case tables | Frozen display/summary identities and transformation records are retained | Preserve scientific provenance; underlying third-party layers keep their own terms |

## Provider references

- [Natural Earth terms](https://www.naturalearthdata.com/about/terms-of-use/).
- [Official Nass dataset record](https://open.canada.ca/data/en/dataset/ea63ea04-eab0-4b83-8729-f8a93ac688a1) and [BC license](https://www2.gov.bc.ca/gov/content/data/open-data/open-government-licence-bc).
- [geoBoundaries Russia ADM2 metadata](https://www.geoboundaries.org/api/current/gbOpen/RUS/ADM2/), [OpenStreetMap attribution](https://www.openstreetmap.org/copyright) and [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/). The frozen metadata points to snapshot `1c423398df24ddf6e730b116567d2181c9782778d0459c3f3b76ca2f9f12b6bc`; a current endpoint is a discovery link, not a replacement for the frozen geometry.
- [Esri World Hillshade item](https://www.arcgis.com/home/item.html?id=1b243539f4514b6ba35e7d995890db1d) and [Esri usage summary](https://www.esri.com/content/dam/arcgisonline/docs/tou_summary.pdf).
- [Copernicus DEM product page](https://dataspace.copernicus.eu/explore-data/data-collections/copernicus-contributing-missions/collections-description/COP-DEM) and [GLO-30 license](https://documentation.dataspace.copernicus.eu/APIs/SentinelHub/Data/DEM/resources/license/License-COPDEM-30.pdf).
- [MAG geoportal](https://geoportal.agricultura.gob.ec/). The portal fetch failed during this audit; local XML alone did not settle dataset-specific terms.

The next public package must carry these source-specific notices and omit any
input whose redistribution status is unresolved. For omitted inputs, document
the official acquisition route and required identity; do not describe such a
route as accepted until it has actually been replayed. The complete existing
candidate remains local and unchanged.

The small Figure 9 v8 addendum can be reviewed separately from these map
dependencies. Its two commands passed in a fresh extraction using only its own
contents; this verification did not publish the archive or change its README.
