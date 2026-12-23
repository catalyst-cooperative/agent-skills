# Sandbox for the skill evals: the `sandbox` pixi environment from the
# repository's pyproject.toml, installed exactly as pixi.lock pins it, plus
# what the online sandbox needs to reach remote data. compose-offline.yaml
# builds it from the repository root and runs it without network access;
# compose-online.yaml runs it with network access, for the eval cases that
# need it.
FROM ghcr.io/prefix-dev/pixi:0.87.0 AS build

WORKDIR /opt/sandbox
COPY pyproject.toml pixi.lock ./
RUN pixi install --frozen --environment sandbox

# Copy only the installed environment, at the same path, leaving pixi and
# its package cache behind.
FROM ubuntu:24.04

# CA certificates, so HTTPS requests from the online sandbox can be verified.
COPY --from=build /etc/ssl/certs/ca-certificates.crt /etc/ssl/certs/

COPY --from=build /opt/sandbox/.pixi/envs/sandbox /opt/sandbox/.pixi/envs/sandbox
ENV PATH=/opt/sandbox/.pixi/envs/sandbox/bin:$PATH

# The ubuntu user that ubuntu:24.04 ships with.
USER 1000
WORKDIR /home/ubuntu

# The conda-forge DuckDB build can't autoload extensions, so install httpfs
# (for reading remote files) from DuckDB's core repository ahead of time.
RUN duckdb -c "INSTALL httpfs FROM core"
