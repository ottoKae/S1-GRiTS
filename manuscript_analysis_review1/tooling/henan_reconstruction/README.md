# Henan reconstruction source snapshot

These are the exact exporter and array-processing source files recorded in
the accepted Henan July 2025 reconstruction contract. They accompany the
separate `henan_reconstructed` dataset: 37 native-grid 12-band products and
37 owner-track rasters. They do not reconstruct the historical manuscript
image byte for byte and do not replace the six-region historical archive.

The data ZIP contains the processing contract, frozen product inventories,
selection, original environment record, and production/packaging acceptance.
The exporter takes the original production root as its positional argument;
it requires the accepted tile-track monthly COGs and their receipts. Those
intermediate monthly COGs are not duplicated in this final-product release.
The exact frozen `asf_array_processing.py` must reside at that root's
`code_snapshot/asf_array_processing.py`. See the contract for source hashes,
track priority, finite halo, TV and GLCM parameters.

The released output TIFFs preserve all production bytes. Packaging does not
rerun reconstruction or establish equivalence with the unavailable old TIFFs.
No upload or publication is performed by these source files.
