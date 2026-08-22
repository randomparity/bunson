#!/usr/bin/env bash
set -euo pipefail

if ! command -v docker >/dev/null 2>&1; then
  echo "container verification requires Docker; install Docker with buildx and retry" >&2
  exit 1
fi
if ! docker info >/dev/null 2>&1; then
  echo "container verification cannot reach the Docker daemon; start it and retry" >&2
  exit 1
fi
if ! docker buildx version >/dev/null 2>&1; then
  echo "container verification requires the Docker buildx plugin; install it and retry" >&2
  exit 1
fi

platforms=(linux/amd64 linux/ppc64le)
for platform in "${platforms[@]}"; do
  tag="bunson:verify-${platform//\//-}"
  docker buildx build --platform "$platform" --load --tag "$tag" --file Containerfile .
done
