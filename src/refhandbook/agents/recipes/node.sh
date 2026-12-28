# The current Node.js LTS from conda-forge, under /opt/node: env/ the packages, bin/ the commands. What it is linked
# against comes with it (nodejs.org's own wants a libatomic that a small image has not).
# (/tmp is noexec in a build: what runs is unpacked where the layer keeps it.)
set -eu
R=/opt/node; mkdir -p $R/bin $R/.mm
case "$(uname -m)" in x86_64) a=64 ;; aarch64) a=aarch64 ;; *) echo "no micromamba for $(uname -m)"; exit 1 ;; esac
u="https://github.com/mamba-org/micromamba-releases/releases/latest/download/micromamba-linux-${a}"
python3 /recipes/fetch.py --sums "${u}.sha256" "$u" $R/.mm/micromamba
chmod 755 $R/.mm/micromamba
v=$(python3 /recipes/fetch.py --json https://nodejs.org/dist/index.json latest-lts-version)
major=${v#v}; major=${major%%.*}
export HOME=$R/.mm MAMBA_ROOT_PREFIX=$R/.mm/root TAR_OPTIONS=--no-same-owner
$R/.mm/micromamba create -y -q -p $R/env -c conda-forge --override-channels "nodejs=${major}"
$R/.mm/micromamba list -p $R/env > $R/packages.txt
rm -rf $R/.mm
for b in node npm npx corepack; do
  [ -e "$R/env/bin/$b" ] || continue  # corepack comes with some of them only
  if [ "$(head -c2 "$R/env/bin/$b")" = '#!' ]; then  # a script finds node and its files from where it is
    printf '#!/bin/sh\nPATH=%s/env/bin:$PATH exec %s/env/bin/%s "$@"\n' $R $R $b > $R/bin/$b; chmod 755 $R/bin/$b
  else
    ln -sf ../env/bin/$b $R/bin/$b
  fi
done
chmod -R a+rX $R
PATH=$R/bin:$PATH; npm --version; node --version
