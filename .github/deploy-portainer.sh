#!/usr/bin/env bash
# Pasang satu versi ke satu server lewat Portainer, lalu MENUNGGU dan memastikan versi itu benar-benar jalan dan sehat.
# Pakai: deploy-portainer.sh <nama environment di Portainer>            pasang versi $COMMIT, mis. web-server-1
#        deploy-portainer.sh --versi <nama environment di Portainer>    tampilkan versi yang sedang jalan
# Butuh env: PORTAINER_URL, PORTAINER_TOKEN; untuk memasang juga COMMIT (tag image) dan APP_URL
set -euo pipefail
mode=pasang
if [ "$1" = --versi ]; then mode=versi; shift; fi
server=$1 stack=sawitku container=webapp
gagal() { echo "::error::[$server] $*" >&2; exit 1; }
keluaran() { echo "$1" >> "${GITHUB_OUTPUT:-/dev/null}"; }
api() { curl -sSk --fail-with-body --connect-timeout 10 --max-time 300 -H "X-API-Key: $PORTAINER_TOKEN" "${PORTAINER_URL%/}/api$1" "${@:2}"; }

daftar=$(api /endpoints) || gagal "Portainer menolak atau tidak terjangkau: $daftar"
env_id=$(jq -r --arg n "$server" '.[] | select(.Name == $n) | .Id' <<<"$daftar")
[ -n "$env_id" ] || gagal "environment tidak ditemukan. Yang ada: $(jq -r '[.[].Name] | join(", ")' <<<"$daftar")"
lihat_container() { api "/endpoints/$env_id/docker/containers/$container/json"; }
versi_dari() { jq -r '.Config.Labels["org.opencontainers.image.revision"] // ""'; }

if [ $mode = versi ]; then
  c=$(lihat_container) || exit 0        # belum ada container: tidak ada versi lama untuk dikembalikan
  versi_dari <<<"$c"; exit 0
fi

id=$(api /stacks | jq -r --arg n "$stack" --argjson e "$env_id" '.[] | select(.Name == $n and .EndpointId == $e) | .Id')
[ -n "$id" ] || gagal "stack '$stack' tidak ditemukan"

# Status stack: 1 aktif, 2 berhenti, 3 sedang deploy, 4 gagal
tunggu() {
  for _ in $(seq 60); do
    info=$(api "/stacks/$id")
    status=$(jq -r .Status <<<"$info")
    [ "$status" = 3 ] || return 0
    echo "Portainer masih men-deploy..."; sleep 5
  done
  gagal "stack macet di status Deploying lebih dari 5 menit. Restart Portainer, lalu jalankan ulang job ini"
}

tunggu       # deploy lain (mis. klik manual) selesai dulu, supaya tidak ditolak dengan 409
# Env lama dikirim balik apa adanya (Portainer versi lama mengosongkannya bila tidak disertakan), kecuali VERSI yang menentukan
# image di docker-compose.yaml. Jangan pernah mencetak $info atau $isi: berisi password.
isi=$(jq -c --arg v "$COMMIT" '{Env: ([.Env[]? | select(.name != "VERSI")] + [{name: "VERSI", value: $v}]),
              RepullImageAndRedeploy: true, PullImage: true, RepositoryReferenceName: .GitConfig.ReferenceName,
              RepositoryAuthentication: (.GitConfig.Authentication != null)}' <<<"$info")
balasan=$(api "/stacks/$id/git/redeploy?endpointId=$env_id" -X PUT -H 'Content-Type: application/json' -d @- <<<"$isi") \
  || gagal "Portainer menolak deploy: $(jq -r '"\(.message) (\(.details))"' <<<"$balasan" 2>/dev/null || echo 'tidak ada balasan')"
tunggu
[ "$status" = 1 ] || gagal "deploy gagal: $(jq -r '.DeploymentStatus[-1].Message // "lihat log Portainer"' <<<"$info")"

# Log hanya dibaca untuk mencari baris migrasi; isinya tidak pernah dicetak karena repo publik dan log bisa berisi data pengguna
log=$(mktemp -d)
ambil_log() {
  api "/endpoints/$env_id/docker/containers/$container/logs?stdout=1&stderr=1&tail=1000" | tr -cd '\11\12\40-\176' > "$log/gagal-${COMMIT:0:7}.log" || true
  migrasi=$(grep -oE 'Migrasi (selesai|GAGAL): [A-Za-z0-9_]+ -> [A-Za-z0-9_]+|Cadangan database gagal' "$log"/*.log | tail -1 || true)
  cadangan=$(grep -oE 'cadangan/[0-9-]+\.sql\.gz' "$log"/*.log | tail -1 || true)
  [ -z "$migrasi" ] || { keluaran "migrasi=$migrasi"; keluaran "cadangan=${cadangan#cadangan/}"; }
}
# Container yang rusak akan diganti saat rollback, jadi log-nya disalin dulu ke volume cadangan
rusak() {
  ambil_log
  if tar -C "$log" -c . | api "/endpoints/$env_id/docker/containers/$container/archive?path=/srv/cadangan" -X PUT -H 'Content-Type: application/x-tar' --data-binary @- > /dev/null; then
    lokasi="Portainer, $server, console $container: cat /srv/cadangan/gagal-${COMMIT:0:7}.log"
  else lokasi="log $container di Portainer"; fi
  case $migrasi in *GAGAL*|*gagal*) gagal "migrasi database gagal ($migrasi). Log: $lokasi" ;; esac
  gagal "$1. Log: $lokasi"
}

# Sehat = healthcheck di docker-compose.yaml lolos (aplikasi menjawab, database terjangkau, migrasi sudah selesai)
sehat=
for _ in $(seq 40); do
  c=$(lihat_container) || gagal "container $container tidak ada"
  versi=$(versi_dari <<<"$c")
  [ "$versi" = "$COMMIT" ] || gagal "container masih versi lain (${versi:-tanpa label}), seharusnya $COMMIT"
  jq -e '.State.Running and .RestartCount == 0' <<<"$c" >/dev/null || rusak "container tidak mau jalan"
  sehat=$(jq -r '.State.Health.Status // "healthy"' <<<"$c")
  [ "$sehat" = starting ] || break
  echo "Menunggu aplikasi siap..."; sleep 5
done
[ "$sehat" = healthy ] || rusak "container jalan, tetapi aplikasi tidak menjawab atau database tidak terjangkau"
ambil_log

curl -fsSL -o /dev/null --retry 12 --retry-delay 5 --retry-all-errors --max-time 10 "$APP_URL" || gagal "$APP_URL tidak bisa dibuka"
echo "[$server] OK, sekarang menjalankan ${COMMIT:0:7}"