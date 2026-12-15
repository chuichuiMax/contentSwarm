#!/bin/sh
set -e
cd /opt/contentSwarm/web
docker run --rm -v /opt/contentSwarm/web:/web -w /web node:22-alpine sh -ec '
  corepack enable
  corepack prepare pnpm@9.15.4 --activate
  pnpm run build
'
rm -rf dist-live.bak
cp -a dist-live dist-live.bak 2>/dev/null || true
mkdir -p dist-live
rm -rf dist-live/*
cp -a dist/. dist-live/
grep -c pm-qualification dist-live/assets/agent*.js || true
echo web_build_ok