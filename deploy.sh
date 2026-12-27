#!/usr/bin/env bash
# Puts Deadline Elf on a Sprite over SSH. Usage: ./deploy.sh ORG [SPRITE]
set -euo pipefail
cd "$(dirname "$0")"
ORG=${1:?usage: ./deploy.sh ORG [SPRITE]}
NAME=${2:-deadline-elf}
BOX="$NAME--default--$ORG@sprites.dev"
ssh "$ORG@sprites.dev" sprite get "$NAME" >/dev/null 2>&1 || ssh "$ORG@sprites.dev" sprite create "$NAME"
tar czf - app.py elf.py safefetch.py static | ssh "$BOX" 'mkdir -p ~/elf && tar xzf - -C ~/elf'
ssh "$BOX" 'sprite-env service register http --port 8080 --protocol http -- /bin/sh -c "cd $HOME/elf && ELF_DATA=$HOME/elf-data exec python3 app.py"'
echo "Next: grant the Gemini connector to $NAME, add the 7:00 automation, then make the page public."
