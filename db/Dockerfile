# The postgis/postgis images have no arm64 build, so add PostGIS to the official image.
FROM postgres:17
RUN apt-get update && apt-get install -y --no-install-recommends postgresql-17-postgis-3 && rm -rf /var/lib/apt/lists/*
