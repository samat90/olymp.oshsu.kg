#!/bin/bash
# Rebuild resources/style.css and resources/dark/style.css (git-ignored) for the local stand. Run in WSL.
set -e
cd "$(dirname "$0")/../.."
SASS="npx -y sass@1.77.8 --no-source-map --quiet"
cp resources/vars-default.scss resources/vars.scss
$SASS resources/style.scss resources/style.css
cp resources/vars-dark.scss resources/vars.scss
mkdir -p resources/dark
$SASS resources/style.scss resources/dark/style.css
rm -f resources/vars.scss
echo built
