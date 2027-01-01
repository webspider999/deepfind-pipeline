#!/bin/bash
# Encrypt packets_*.json of DIR for checker.yml and push them to run-output as inputs/NAME.tgz.enc + .key.enc.
#   review/send_packets.sh DIR NAME [PATTERN]     (PATTERN: other files than packets_*.json, for site-release.yml)
# Uses the public half of keys/input-key (gate-keys.yml), so the workspace never needs the packets key.
set -euo pipefail
DIR=$(cd "$1" && pwd); NAME=$2; PATTERN=${3:-packets_*.json}
REPO=$(cd "$(dirname "$0")/.." && pwd); T=$(mktemp -d); trap 'rm -rf "$T"; git -C "$REPO" worktree prune' EXIT
git -C "$REPO" fetch -q origin run-output:refs/remotes/origin/run-output
git -C "$REPO" worktree add -q --detach "$T/w" origin/run-output
cd "$T/w"
[ ! -e "inputs/$NAME.tgz.enc" ] || { echo "inputs/$NAME exists: choose another name" >&2; exit 1; }
K=$(openssl rand -hex 32)
(cd "$DIR" && ls $PATTERN | grep -v _key.json | tar -czf "$T/p.tgz" -T -)
openssl enc -aes-256-cbc -pbkdf2 -iter 200000 -salt -in "$T/p.tgz" -out "inputs/$NAME.tgz.enc" -pass "pass:$K"
printf %s "$K" | openssl pkeyutl -encrypt -pubin -inkey keys/input-key.pub.pem -pkeyopt rsa_padding_mode:oaep -pkeyopt rsa_oaep_md:sha256 -out "inputs/$NAME.key.enc"
unset K
git add inputs && git commit -qm "Encrypted packets $NAME [skip ci]"
# another run may push first: take its commit and try again
for i in 1 2 3 4 5; do git push -q origin HEAD:run-output && break; [ "$i" = 5 ] && exit 1; sleep $((i * 5)); git fetch -q origin run-output && git rebase -q FETCH_HEAD; done
cd "$REPO"
git -C "$REPO" worktree remove --force "$T/w"
echo "sent inputs/$NAME.tgz.enc"
