# The unit `bed-host`: what the test bed's container has that the sandbox's image has not (docs/bed.md): the services a site
# stands on, as Ubuntu packs them, and the Python packages of the site, so that an install in it asks nothing of the network.
# Built over python-ft (uv), under a policy that reaches any host. `bed.py recipe` prints it whole, with uv.lock's packages in it.
set -eu
R=/opt/bed; T=/tmp/bed; mkdir -p $R $T/lists/partial $T/cache/archives/partial $T/debs $T/build
export HOME=/tmp
echo "== 1. the services: the archive's own packages, unpacked in place"
. /etc/os-release
cat > $T/sources.list <<L
deb [signed-by=/usr/share/keyrings/ubuntu-archive-keyring.gpg] https://archive.ubuntu.com/ubuntu $VERSION_CODENAME main universe
deb [signed-by=/usr/share/keyrings/ubuntu-archive-keyring.gpg] https://archive.ubuntu.com/ubuntu $VERSION_CODENAME-updates main universe
L
A="-o Dir::Etc::SourceList=$T/sources.list -o Dir::Etc::SourceParts=/dev/null -o Dir::State::Lists=$T/lists -o Dir::Cache=$T/cache -o APT::Sandbox::User=root -o Acquire::Languages=none"
apt-get $A update 2>&1 | tail -2
get() { # get FOLDER PACKAGE…: them and what they need that is not here; never the C library under what runs on it
    to=$1; shift
    (cd "$to" && apt-get $A download $(apt-get $A install -s --no-install-recommends "$@" | awk '$1 == "Inst" {print $2}' | grep -vE '^(libc6|libc-bin|libc-gconv.*)$') 2>&1 | tail -1)
}
get $T/debs slapd ldap-utils krb5-kdc krb5-kdc-ldap krb5-admin-server krb5-user libsasl2-modules libsasl2-modules-gssapi-mit nginx
for d in $T/debs/*.deb; do dpkg-deb --fsys-tarfile "$d" | tar -x -C / --no-same-owner --keep-directory-symlink; done
for f in /usr/bin/*.mit; do ln -sf "$(basename "$f")" "${f%.mit}"; done # what the package's own script links
(cd $T && apt-get $A download samba 2>&1 | tail -1) # of it only how the directory says a Samba account
dpkg-deb --fsys-tarfile $T/samba_*.deb | tar -x -C / --no-same-owner --wildcards '*/examples/LDAP/samba.ldif*'
for f in /usr/share/doc/samba/examples/LDAP/samba.ldif*; do case $f in *.gz) gunzip -c "$f" ;; *) cat "$f" ;; esac; done > /etc/ldap/schema/samba.ldif

echo "== 2. the site's Python packages, in uv's cache; gssapi is built here, against the Kerberos above, and the compiler goes again"
find / -xdev \( -type f -o -type l \) > $T/before
get $T/build gcc libc6-dev libkrb5-dev python3-dev
for d in $T/build/*.deb; do dpkg-deb --fsys-tarfile "$d" | tar -x -C / --no-same-owner --keep-directory-symlink --skip-old-files; done
ln -sf gcc /usr/bin/cc
cat > $T/packages <<'P'
@PACKAGES@
P
mkdir -p $T/site/site && touch $T/site/site/__init__.py
printf '[project]\nname = "site"\nversion = "1"\n[build-system]\nrequires = ["hatchling"]\nbuild-backend = "hatchling.build"\n' > $T/site/pyproject.toml
export UV_CACHE_DIR=$R/uv-cache UV_PYTHON_DOWNLOADS=never UV_LINK_MODE=copy PATH=/usr/bin:/usr/sbin:$PATH
V=$R/venv  # what is under /tmp may not be run while a unit is built
uv venv -q --python /usr/bin/python3 $V
VIRTUAL_ENV=$V uv pip install -q -r $T/packages $T/site
for d in $T/build/*.deb; do dpkg-deb --fsys-tarfile "$d" | tar -t | sed 's|^\.||'; done | grep -v '/$' | sort -u > $T/brought
sort $T/before | comm -13 - $T/brought | while read -r f; do rm -f "$f"; done
rm -f /usr/bin/cc

echo "== 3. it holds"
chmod -R a+rX $R /etc/krb5kdc /var/lib/krb5kdc 2>/dev/null || true
slapd -VV 2>&1 | head -1; nginx -v 2>&1; ls -l /usr/bin/kadmin /usr/lib/*/krb5/plugins/kdb/kldap.so
UV_OFFLINE=1 VIRTUAL_ENV=$V uv pip install -q --reinstall -r $T/packages $T/site
$V/bin/python -c 'import gssapi, numpy, onnxruntime, PIL; print("packages", len(open("'$T'/packages").readlines()), "gssapi", gssapi.__name__)'
rm -rf "$V"; du -sh $R; echo "ok bed-host"
