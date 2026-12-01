library(gdalcubes)
library(jsonlite)
request <- fromJSON(commandArgs(trailingOnly = TRUE)[1])
g <- request$grid
tf <- g$transform
gdalcubes_options(parallel = request$workers)
view <- cube_view(extent = list(left = tf[3], right = tf[3] + g$width * tf[1],
    top = tf[6], bottom = tf[6] + g$height * tf[5], t0 = request$time, t1 = request$time),
    srs = g$crs, nx = g$width, ny = g$height, dt = "PT1S", aggregation = "first",
    resampling = "nearest")
for (i in seq_len(nrow(request$files))) {
    files <- request$files[i, ]
    collection <- create_image_collection(files, date_time = rep(request$time, length(files)),
        band_names = c("VV", "VH"), one_band_per_file = TRUE,
        out_file = paste0(request$output, i, ".sqlite"), quiet = TRUE)
    # Keep each candidate separate: gdalcubes' flag mask cannot express finite-value fallback.
    cube <- raster_cube(collection, view, chunking = c(1, 256, 256), incomplete_ok = FALSE)
    write_ncdf(cube, paste0(request$output, i, ".nc"))
}
