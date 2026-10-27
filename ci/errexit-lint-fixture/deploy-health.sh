# the deploy loop's health check until 2026-10-27: errexit switched on inside an if-condition,
# where bash ignores it, so only the last line decided.
healthy=0
if ( set -e
     systemctl is-active --quiet sshd.service
     systemctl is-active --quiet netbird-mesh.service
     mountpoint -q /tank
   ) >/dev/null 2>&1; then healthy=1; fi
echo "$healthy"
