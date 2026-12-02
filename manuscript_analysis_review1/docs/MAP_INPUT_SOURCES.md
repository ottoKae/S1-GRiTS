# Display input sources and distribution status

Provider checks date from 30 November 2026; local source tracing was extended
on 1 and 2 December. The prepared display bundle is local audit material, not a
published attachment. The checks below concern the exact
selected inputs; a public download link alone is not a new license grant.

| Input | Evidence | Packaging decision |
|---|---|---|
| Natural Earth land/context | Provider declares its vector and raster maps public domain | Retain dataset identity and optional Natural Earth credit |
| Nass watershed | Frozen feature is `WHSE_BASEMAPPING.FWA_NAMED_WATERSHEDS_POLY.4962`, named Nass River; the official catalog identifies the Open Government Licence – British Columbia | Retain provider attribution and license link with the selected boundary |
| Terneysky boundary | Frozen and current geoBoundaries metadata agree on `RUS-ADM2-50074027`, source OpenStreetMap/Wambacher and ODbL 1.0 | Retain OpenStreetMap/geoBoundaries attribution, the original metadata and the ODbL link; keep the boundary's terms distinct from the repository code license |
| `17MPU_Esri_Hillshade_Zoom10.tif` | Two World Hillshade z10 tiles, converted with the recovered grayscale weights, match all 131,072 sampled pixels exactly. The QGIS project references the finished local TIFF, without an acquisition command | Service identity has sample-level support; historical acquisition and applicable offline-export rights remain unresolved. Do not redistribute the TIFF solely on this finding |
| `S1_GRiTS_Ecuador_Copernicus_Hillshade_Expanded.tif` | A World Hillshade z8 tile, converted to grayscale and bilinearly mapped to the retained grid, matches 57,840 interior pixels exactly. Its filename is not evidence of Copernicus DEM provenance | Do not assign Copernicus DEM terms based on the filename. Full-extent source reconstruction and applicable export rights remain unresolved |
| Ecuador mainland boundary | ArcGIS XML records a 14 November 2023 Dissolve of GADM 4.1 level-1 boundaries. The 23 retained provinces exactly match the official download after excluding Galápagos | Link to GADM for acquisition. Its terms allow academic article maps but require prior permission for data redistribution; do not repackage the boundary under the repository license |
| Amazonia sensu stricto | The JRC Eva et al. (2005) download, selected by `name`, exactly matches all 124 local features, including attributes, geometry and order | Provide the official download and selection below; retain JRC/Eva et al. attribution |
| MAG crop and land-cover layers | Official catalog entries for oil palm 2020 and second-period annual crops 2021 identify the datasets and label their licenses Share-Alike and Attribution, respectively. Download/API checks returned HTTP 403, so file identity and the precise license versions remain unverified | Use the dataset-specific catalog links below; do not infer crop terms from the inherited CONALI administrative-boundary XML or apply these two catalog labels to other MAG layers |
| Frozen MGRS/OPERA grid inputs | Historical grid identities are retained in the existing reference-data provenance; upstream OPERA enumeration is linked there | Preserve original identities and upstream attribution; do not substitute a newly downloaded grid or extend the code license to third-party data |
| Author-generated panels and Q2 case tables | Frozen display/summary identities and transformation records are retained | Preserve scientific provenance; underlying third-party layers keep their own terms |

## Provider references

- [Natural Earth terms](https://www.naturalearthdata.com/about/terms-of-use/).
- [Official Nass dataset record](https://open.canada.ca/data/en/dataset/ea63ea04-eab0-4b83-8729-f8a93ac688a1) and [BC license](https://www2.gov.bc.ca/gov/content/data/open-data/open-government-licence-bc).
- [geoBoundaries Russia ADM2 metadata](https://www.geoboundaries.org/api/current/gbOpen/RUS/ADM2/), [OpenStreetMap attribution](https://www.openstreetmap.org/copyright) and [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/). The frozen metadata points to snapshot `1c423398df24ddf6e730b116567d2181c9782778d0459c3f3b76ca2f9f12b6bc`; a current endpoint is a discovery link, not a replacement for the frozen geometry.
- [Esri World Hillshade item](https://www.arcgis.com/home/item.html?id=1b243539f4514b6ba35e7d995890db1d) and [Esri usage summary](https://www.esri.com/content/dam/arcgisonline/docs/tou_summary.pdf).
- [Copernicus DEM product page](https://dataspace.copernicus.eu/explore-data/data-collections/copernicus-contributing-missions/collections-description/COP-DEM) and [GLO-30 license](https://documentation.dataspace.copernicus.eu/APIs/SentinelHub/Data/DEM/resources/license/License-COPDEM-30.pdf).
- [GADM 4.1 country downloads](https://gadm.org/download_country.html) and [GADM terms](https://gadm.org/license.html).
- [JRC Amazonia boundaries, Eva et al. (2005)](https://forobs.jrc.ec.europa.eu/amazon).
- MAG official catalog: [oil palm 2020](https://www.datosabiertos.gob.ec/tr/dataset/mapa-de-estimacion-de-superficie-plantada-del-cultivo-de-palma-aceitera-escala-1-25-000-ano-2020) and [second-period annual crops 2021](https://www.datosabiertos.gob.ec/dataset/mapa-estimacion-superficie-sembrada-arroz-maiz-amarillo-duro-soya-segundo-periodo-siembra-anio-2021). The indexed provider pages state Creative Commons Attribution Share-Alike and Creative Commons Attribution, respectively; no license version is inferred. Their direct pages/API were not retrievable in this check. Other layers still need their own records.

- The official [land-cover and agricultural production systems, edited 2020](https://www.datosabiertos.gob.ec/dataset/mapa-de-cobertura-y-uso-de-la-tierra-y-sistemas-productivos-agropecuarios) catalog is a further source candidate for the retained land-cover database; it labels use as Attribution Share-Alike. The actual database has not yet been matched to that resource.

## Recovered MAG resource addresses

On 2 December, the AmeriGEOSS mirror of Ecuador's catalog returned these
historical official resource URLs, matching the retained ZIP filenames:

- [Land-cover database, edited 2020](http://geoportal.agricultura.gob.ec/descargar/zip/gdb_cobertura_tierra_2020.zip),
  from the [mirrored catalog record](https://data.amerigeoss.org/api/3/action/package_show?id=mapa-de-cobertura-y-uso-de-la-tierra-y-sistemas-productivos-agropecuarios).
  The record describes 2009–2015 data collection and a 2020 edition, not
  exclusively observations made in 2020.
- [Oil-palm planted-area ZIP, 2020](http://geoportal.agricultura.gob.ec/geonetwork/srv/spa/resources.get?uuid=00d5d5fd-f0ce-429f-a256-104d4b65e10a&fname=shp_estimacion_cultivo_palma_aceitera_2020.zip&access=public),
  from the matching 2020 record in the [mirrored catalog response](https://data.amerigeoss.org/api/3/action/package_search?q=palma%20aceitera&rows=30).

The catalog responses were retrieved, but the official file endpoints returned
HTTP 502 or TLS errors. These are recovered source addresses, not verified
downloads; file sizes, hashes and selected-layer identities remain unchecked.
The annual-crop catalog identifies `MAG_EstimacionesSegundoPeriodo_2021.zip`
and resource `236841af-e2c2-4c8b-a714-ed84474ce92f`, but its resource API returned
HTTP 403. The banana registry and 2025 plantation inputs still need their own
acquisition checks. The separate oil-palm ZAE 2021 ZIP is not an input to the
current Figure 2 renderer.

The [official banana resource page](https://www.datosabiertos.gob.ec/dataset/mapa-de-catastro-bananero-en-el-ecuador-continental-escala-1-5-000-ano-2013/resource/dfec456f-20f7-4716-9364-8007a8d98557)
also links directly to
[`catastro_bananero_v2.zip`](https://geoportal.agricultura.gob.ec/geonetwork/srv/spa/resources.get?access=public&fname=catastro_bananero_v2.zip&uuid=d03f1616-be7f-433c-b2a4-b373227460b4).
The catalog describes a 2013, 1:5,000 banana registry; its resource date is
29 October 2021, not a new observation year. The page was retrieved, but the
file endpoint was unavailable, so archive hashes and selected GDB layers have
not been compared. The retained plantation map's official PDF identifies the
2025 edition, prepared by SPF and issued by SIFCA in August 2025; its exact
public download resource and dataset terms still need to be identified.

## Verified boundary acquisition

Download the [JRC boundary ZIP](https://forobs.jrc.ec.europa.eu/static/amazon/amazonia_boundary_proposal_Eva_2005.zip)
to `downloads/amazonia_boundary_proposal_Eva_2005.zip`. The checked file is
153,541 bytes, SHA256 `45233dc353447a78404fdc9e5cc645d99b8de61cf53e95169e7f0670d55d6e02`.
With GeoPandas from the map environment, select the original features without
dissolving, simplifying or reordering them:

```python
from pathlib import Path
import geopandas as gpd

archive = Path("downloads/amazonia_boundary_proposal_Eva_2005.zip").resolve()
regions = gpd.read_file("zip://" + archive.as_posix())
amazonia = regions.loc[regions["name"] == "Amazonia - sensu stricto"]
target = Path("inputs/maps/dataset/Ecuador/amazonia_boundary_Amazonia _sensuStricto")
target.mkdir(parents=True, exist_ok=True)
amazonia.to_file(target / "amazonia_boundary_Amazonia _sensuStricto.shp", index=False)
```

The 124 selected features and a fresh Shapefile export/readback were checked
against the adopted local input: attribute values, CRS and ordered geometries
match exactly. This establishes this boundary's acquisition route, not the
availability of every Figure 2 input.

For Ecuador, obtain [GADM 4.1 Ecuador Shapefiles](https://geodata.ucdavis.edu/gadm/gadm4.1/shp/gadm41_ECU_shp.zip)
from the provider. The checked ZIP is 60,232,583 bytes, SHA256
`3ee6170958937972f940cc4113b71c4dfca8f01954fc8b83ddb697495d353880`.
Use `gadm41_ECU_1.shp`, exclude `NAME_1 = 'Galápagos'`, and dissolve the remaining
23 provinces without grouping. Each retained province matches the local
level-1 input exactly. The historical mainland was dissolved in ArcGIS 10.3;
a GeoPandas union had zero symmetric-difference area but did not pass exact
geometry equality. Do not label a newly exported mainland byte-identical to
the historical Shapefile. The original adopted boundary is preserved locally.

## Acquisition details still needed

- The two named hillshades: historical acquisition date and generating command
  or QGIS processing history. The inspected projects point to finished TIFFs;
  their sidecars contain statistics, not generation history. The 2 December
  sample comparisons identify matching World Hillshade tiles, not a full-image
  reconstruction or a grant of redistribution rights. The provider's World
  Hillshade item distinguishes the ordinary service from its separate export
  service. Original TIFFs and adopted figures remain unchanged.
- MAG: retrieve the identified catalog resources and compare them to the
  retained files. The banana ZIP address is now known, but its contents remain
  unchecked; the plantation 2025 download resource is still unidentified.
  A matching year or crop name alone is insufficient.

These gaps concern the exact adopted display inputs. Current provider links
help locate datasets but do not prove that a new download reproduces those
inputs. Keep the local bundle and adopted figures unchanged. No map upload or
new Zenodo version is part of this documentation closeout.

The Figure 9 heatmap uses the existing public CSV and repository renderer; it
is independent of these map dependencies. Its separate case-summary input
gap is recorded in [Display replay](DISPLAY_REPLAY.md#figure-9-case-summary).
