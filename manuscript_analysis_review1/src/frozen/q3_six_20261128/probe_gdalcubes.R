library(gdalcubes)
for (name in c("create_image_collection", "cube_view", "as_array", "write_ncdf")) {
  cat("\n", name, "\n")
  print(args(get(name)))
}
print(create_image_collection)
print(cube_view)
