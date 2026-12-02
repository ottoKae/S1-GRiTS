# Local temporal backends

These optional backends analyze existing Cubes through the V4 CLI/Python adapters.
Install them separately from the default Cube production environment.

| Algorithm / backend | Availability | Supported scope |
| --- | --- | --- |
| CUSUM: ec-jrc/nrt 0.3.0 | Ship the S1-GRiTS adapter and instructions; user installs nrt separately | Local experimental CLI/Python use only; no bundled backend, automatic install extra or Web/SaaS endpoint. |
| LandTrendr: nthh/LT-rs 0.4.0 | Separately installed experimental local point adapter | Windows x64 / Python 3.12 tested against direct library calls; float32 implementation, maximum 128 valid annual samples. Scientific equivalence to GEE is not assumed. |
| CCDC | No local backend | Explicit Earth Engine single-point analysis is available; see [segmentation](segmentation.md). |

## CUSUM installation and licensing

S1-GRiTS distributes the adapter and instructions under its [project license](../LICENSE).
Install nrt 0.3.0 separately under its own
[EUPL-1.2 terms](https://github.com/ec-jrc/nrt/blob/v0.3.0/LICENSE).
The package does not include nrt source, binaries, an installation extra or an
automatic download. Separate installation does not remove the upstream license
obligations. Redistributing the backend or offering a combined service requires
review of the licenses applicable to that delivery.

The tested combination is nrt 0.3.0, NumPy 2.2.6 and Numba 0.61.2 on Windows x64 /
Python 3.12. See [CUSUM installation, behavior and outputs](cusum.md).

## Local LandTrendr

[LT-rs v0.4.0](https://github.com/nthh/LT-rs/releases/tag/v0.4.0) provides a
single-pixel API under the [MIT license](https://github.com/nthh/LT-rs/blob/v0.4.0/LICENSE).
Upstream describes it as a port of the [original IDL implementation](https://github.com/KennedyResearch/LandTrendr-2012/blob/master/README.md).
No upstream code or wheel is copied into the S1-GRiTS package.

The adapter records this implementation's identity and explicitly maps its disturbance-down convention to the common disturbance-up result fields. Direct-library equality verifies the adapter; agreement with a historical GEE result is a comparison of implementations, not the acceptance reference. See [installation, parameters and output semantics](segmentation.md).

Results carry `implementation_status=experimental`; preserve backend identity when comparing analyses. Different implementations must not be assumed to produce identical numerical results.

## CCDC availability

Local CCDC remains explicitly unsupported, with no automatic cloud fallback.
The explicit GEE single-point path remains available; see [parameters and outputs](segmentation.md#ccdc-preset).
