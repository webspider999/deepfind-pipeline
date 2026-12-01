#!/bin/bash
# Decrypt one encrypted run from the branch run-output into OUTDIR.
#   review/decrypt_run.sh RUN_ID OUTDIR [PRIVATE_KEY]
# RUN_ID is the GitHub run ID (46712075332) or its prefix form (forrt-46679311144, ctgov-raw-46697593481).
# PRIVATE_KEY defaults to $DEEPFIND_RUN_KEY. It is the private half of .github/run-output-key.pub.pem and lives only in
# the review workspace, never in this repo. A workspace without it generates a new pair, commits the public key and
# reruns (see review/README.md).
set -euo pipefail
ID=$1; OUT=$2; KEYFILE=${3:-${DEEPFIND_RUN_KEY:?set DEEPFIND_RUN_KEY or pass the private key path}}
REPO=$(cd "$(dirname "$0")/.." && pwd)
cd "$REPO"
git fetch -q origin run-output:refs/remotes/origin/run-output
F=$(git ls-tree --name-only origin/run-output runs/ | grep -E -- "(^|/|-)$ID\.tgz\.enc$" | head -1)
[ -n "$F" ] || { echo "no encrypted output for $ID on run-output" >&2; exit 1; }
B=${F%.tgz.enc}
mkdir -p "$OUT"
git show "origin/run-output:$B.key.enc" > "$OUT/$(basename "$B").key.enc"
git show "origin/run-output:$F" > "$OUT/$(basename "$F")"
KEY=$(openssl pkeyutl -decrypt -inkey "$KEYFILE" -pkeyopt rsa_padding_mode:oaep -pkeyopt rsa_oaep_md:sha256 -in "$OUT/$(basename "$B").key.enc")
cd "$OUT"
openssl enc -d -aes-256-cbc -pbkdf2 -iter 200000 -in "$(basename "$F")" -pass "pass:$KEY" | tar -xz
unset KEY
ls "$OUT"
