#!/usr/bin/env sh
set -eu
TAG="$1"
docker tag gateway:"$TAG" registry/gateway:"$TAG"
docker push registry/gateway:"$TAG"
