# Display input sources and distribution status

These references identify the adopted display inputs and their availability
as checked through 2 December 2026. Some Figure 2 inputs and the Figure 5/6
overview bundle are not publicly supplied. Dataset terms remain separate from
the repository's code license.

| Input | Source identity | Availability and attribution |
|---|---|---|
| Natural Earth land/context | Provider declares its vector and raster maps public domain | Retain dataset identity and optional Natural Earth credit |
| Nass watershed | Frozen feature is `WHSE_BASEMAPPING.FWA_NAMED_WATERSHEDS_POLY.4962`, named Nass River; the official catalog identifies the Open Government Licence – British Columbia | Retain provider attribution and license link with the selected boundary |
| Terneysky boundary | Frozen and current geoBoundaries metadata agree on `RUS-ADM2-50074027`, source OpenStreetMap/Wambacher and ODbL 1.0 | Retain OpenStreetMap/geoBoundaries attribution, the original metadata and the ODbL link; keep the boundary's terms distinct from the repository code license |
| `17MPU_Esri_Hillshade_Zoom10.tif` | Sampled pixels match Esri World Hillshade z10 tiles | Complete historical acquisition and offline-export rights are unresolved; the TIFF is not publicly supplied |
| `S1_GRiTS_Ecuador_Copernicus_Hillshade_Expanded.tif` | Sampled pixels match mapped Esri World Hillshade z8 data; the filename does not establish Copernicus DEM provenance | Complete source reconstruction and export rights are unresolved; Copernicus terms cannot be inferred from the filename |
| Ecuador mainland boundary | ArcGIS XML records a 14 November 2023 Dissolve of GADM 4.1 level-1 boundaries. The 23 retained provinces exactly match the official download after excluding Galápagos | Link to GADM for acquisition. Its terms allow academic article maps but require prior permission for data redistribution; do not repackage the boundary under the repository license |
| Amazonia sensu stricto | The JRC Eva et al. (2005) download, selected by `name`, exactly matches all 124 local features, including attributes, geometry and order | Provide the official download and selection below; retain JRC/Eva et al. attribution |
| MAG crop and land-cover layers | Official catalog entries identify oil palm 2020 and second-period annual crops 2021, with Share-Alike and Attribution labels respectively | File identity and precise license versions remain unverified; use each dataset's catalog entry rather than applying one layer's terms to the others |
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
- MAG official catalog: [oil palm 2020](https://www.datosabiertos.gob.ec/tr/dataset/mapa-de-estimacion-de-superficie-plantada-del-cultivo-de-palma-aceitera-escala-1-25-000-ano-2020) and [second-period annual crops 2021](https://www.datosabiertos.gob.ec/dataset/mapa-estimacion-superficie-sembrada-arroz-maiz-amarillo-duro-soya-segundo-periodo-siembra-anio-2021). The indexed provider pages state Creative Commons Attribution Share-Alike and Creative Commons Attribution, respectively; no license version is inferred.

- The official [land-cover and agricultural production systems, edited 2020](https://www.datosabiertos.gob.ec/dataset/mapa-de-cobertura-y-uso-de-la-tierra-y-sistemas-productivos-agropecuarios) catalog is a further source candidate for the retained land-cover database; it labels use as Attribution Share-Alike. The actual database has not yet been matched to that resource.

## MAG resource addresses

The AmeriGEOSS mirror of Ecuador's catalog lists these official resource URLs,
matching the retained ZIP filenames:

- [Land-cover database, edited 2020](http://geoportal.agricultura.gob.ec/descargar/zip/gdb_cobertura_tierra_2020.zip),
  from the [mirrored catalog record](https://data.amerigeoss.org/api/3/action/package_show?id=mapa-de-cobertura-y-uso-de-la-tierra-y-sistemas-productivos-agropecuarios).
  The record describes 2009–2015 data collection and a 2020 edition, not
  exclusively observations made in 2020.
- [Oil-palm planted-area ZIP, 2020](http://geoportal.agricultura.gob.ec/geonetwork/srv/spa/resources.get?uuid=00d5d5fd-f0ce-429f-a256-104d4b65e10a&fname=shp_estimacion_cultivo_palma_aceitera_2020.zip&access=public),
  from the matching 2020 record in the [mirrored catalog response](https://data.amerigeoss.org/api/3/action/package_search?q=palma%20aceitera&rows=30).

These resource addresses have not been verified against the adopted file
sizes, hashes and selected-layer identities.
The annual-crop catalog identifies `MAG_EstimacionesSegundoPeriodo_2021.zip`
and resource `236841af-e2c2-4c8b-a714-ed84474ce92f`. The separate oil-palm ZAE
2021 ZIP is not an input to the current Figure 2 renderer.

The [official banana resource page](https://www.datosabiertos.gob.ec/dataset/mapa-de-catastro-bananero-en-el-ecuador-continental-escala-1-5-000-ano-2013/resource/dfec456f-20f7-4716-9364-8007a8d98557)
also links directly to
[`catastro_bananero_v2.zip`](https://geoportal.agricultura.gob.ec/geonetwork/srv/spa/resources.get?access=public&fname=catastro_bananero_v2.zip&uuid=d03f1616-be7f-433c-b2a4-b373227460b4).
The catalog describes a 2013, 1:5,000 banana registry; its resource date is
29 October 2021, not a new observation year. Archive hashes and selected GDB
layers have not been compared. The retained plantation map's official PDF identifies the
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

## Inputs without a complete public replay route

- The two hillshades lack a verified full-image acquisition recipe and
  applicable export rights. Sample agreement with World Hillshade does not
  establish either.
- MAG resource URLs are listed above, but their files have not been matched
  to the adopted inputs. The plantation 2025 download resource remains unidentified.

These gaps concern the exact adopted display inputs. Current provider links
help locate datasets but do not prove that a new download reproduces those
inputs.

The Figure 9 heatmap uses the public display CSV and repository renderer.
Its case summary has a verified route from published monthly arrays; see
[Display replay](DISPLAY_REPLAY.md#figure-9-case-summary). Neither route depends
on these additional map inputs.
