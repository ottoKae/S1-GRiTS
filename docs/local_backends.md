# Local temporal backends

These are V4 development-candidate capabilities. Default Cube production and package dependencies are unchanged.

| Algorithm / backend | Availability | Supported scope |
| --- | --- | --- |
| CUSUM: ec-jrc/nrt 0.3.0 | Ship the S1-GRiTS adapter and instructions; user installs nrt separately | Local experimental CLI/Python use only; no bundled backend, automatic install extra or Web/SaaS endpoint. |
| LandTrendr: nthh/LT-rs 0.4.0 | Separately installed experimental local point adapter | Windows x64 / Python 3.12 tested against direct library calls; float32 implementation, maximum 128 valid annual samples. Scientific equivalence to GEE is not assumed. |
| CCDC | No local backend | Explicit Earth Engine single-point analysis is available; see [segmentation](segmentation.md). |

## CUSUM distribution decision

S1-GRiTS currently uses PolyForm Noncommercial 1.0.0 with a separate commercial licensing route. nrt is EUPL-1.2. The [EUPL text](https://github.com/ec-jrc/nrt/blob/master/LICENSE) distinguishes use, interoperability and redistribution of derivative works; PolyForm is not in its compatible-license appendix. That absence alone does **not** prove that an unmodified API dependency is an incompatible derivative.

The European Commission's [FAQ](https://interoperable-europe.ec.europa.eu/collection/eupl/faqs) distinguishes independent components linked through their interfaces from incorporated code, while noting that derivative-work classification depends on applicable law. Our adapter imports the separately installed CuSum API; it does not vendor or modify nrt.

**V4 distribution decision, 2026-11-27:** include the S1-GRiTS adapter, CLI/Python
entry points, tests and usage instructions in the S1-GRiTS source/wheel distribution.
Keep nrt 0.3.0 separately installed from its upstream distribution under its own
[EUPL-1.2 terms](https://github.com/ec-jrc/nrt/blob/v0.3.0/LICENSE).
No nrt code, binaries, copied detection implementation, dependency extra or
automatic download is included. S1-GRiTS retains its existing license.

This is the engineering interpretation for the inspected independent adapter,
supported by the FAQ's interoperability distinction; separate installation alone
is not a license exemption. It closes this V4 packaging-scope decision, not
universal legal clearance. Bundled/modified nrt distributions, containers that
redistribute nrt, commercial combined deliveries and CUSUM Web/SaaS remain outside
this scope and need their own review of the actual delivery and obligations.
No claim that EUPL prohibits commercial use is made.

The tested versions are nrt 0.3.0, NumPy 2.2.6 and Numba 0.61.2 on Windows x64 / Python 3.12. Use a separate environment so this combination does not replace a production stack. See [CUSUM behavior and outputs](cusum.md). This assessment is a dependency/distribution record, not legal clearance for every jurisdiction or business model.

## Local LandTrendr selection

[LT-rs v0.4.0](https://github.com/nthh/LT-rs/releases/tag/v0.4.0) exposes a small single-pixel API and only declares NumPy as a Python dependency. Its [license](https://github.com/nthh/LT-rs/blob/v0.4.0/LICENSE) is MIT. Upstream describes it as a port of the original IDL algorithm; retain that attribution and the [original project's usage information](https://github.com/KennedyResearch/LandTrendr-2012/blob/master/README.md) in any subsequent distribution review. No upstream code or wheel is copied into the S1-GRiTS package.

The adapter records this implementation's identity and explicitly maps its disturbance-down convention to the common disturbance-up result fields. Direct-library equality verifies the adapter; agreement with a historical GEE result is a comparison of implementations, not the acceptance reference. See [installation, parameters and output semantics](segmentation.md).

Results carry `implementation_status=experimental`; preserve backend identity when comparing analyses. Different implementations must not be assumed to produce identical numerical results.

## CCDC availability

Local CCDC remains explicitly unsupported, with no automatic cloud fallback.
The explicit GEE single-point path remains available; see [parameters and outputs](segmentation.md#ccdc-preset).
