FROM postgres:16-bookworm

# The base Alpine TimescaleDB image does not include the toolkit extension.
# We need timescaledb_toolkit for percentile_agg / approx_percentile used
# in continuous aggregates.  Build a Debian-based image that ships both.

# Install TimescaleDB + toolkit from the official packagecloud repo
RUN apt-get update -qq \
    && apt-get install -y --no-install-recommends curl ca-certificates \
    && curl -s https://packagecloud.io/install/repositories/timescale/timescaledb/script.deb.sh | bash \
    && apt-get install -y --no-install-recommends \
        timescaledb-2-postgresql-16 \
        timescaledb-toolkit-postgresql-16 \
    && apt-get purge -y curl ca-certificates \
    && apt-get autoremove -y \
    && rm -rf /var/lib/apt/lists/*

# Preload TimescaleDB shared library
RUN echo "shared_preload_libraries = 'timescaledb'" \
    >> /usr/share/postgresql/postgresql.conf.sample
