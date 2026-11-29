#!/bin/sh
# Run the suite, then copy artifacts out of the container even when tests fail.
npx --no-install playwright test
code=$?
mkdir -p /runner/work/results
[ -d /tmp/pw-artifacts ] && cp -r /tmp/pw-artifacts /runner/work/results/artifacts
exit $code
