# Sandbox for the skill evals: the `sandbox` pixi environment from the
# repository's pyproject.toml, installed exactly as pixi.lock pins it, and
# nothing else. compose-offline.yaml builds it from the repository root and
# runs it without network access.
FROM ghcr.io/prefix-dev/pixi:0.87.0 AS build

WORKDIR /opt/sandbox
COPY pyproject.toml pixi.lock ./
RUN pixi install --frozen --environment sandbox

# Copy only the installed environment, at the same path, leaving pixi and
# its package cache behind.
FROM ubuntu:24.04

COPY --from=build /opt/sandbox/.pixi/envs/sandbox /opt/sandbox/.pixi/envs/sandbox
ENV PATH=/opt/sandbox/.pixi/envs/sandbox/bin:$PATH

# The ubuntu user that ubuntu:24.04 ships with.
USER 1000
WORKDIR /home/ubuntu
