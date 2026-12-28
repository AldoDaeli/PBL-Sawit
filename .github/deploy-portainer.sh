#!/usr/bin/env bash
# Deploy satu server. Sama seperti klik "Pull and redeploy" di Portainer, lalu MENUNGGU dan memastikan versi barunya benar-benar jalan.
# Pakai: deploy-portainer.sh <nama environment di Portainer>     mis. web-server-1
# Butuh env: PORTAINER_URL, PORTAINER_TOKEN, COMMIT (commit yang di-build), APP_URL
set -euo pipefail
server=$1 stack=sawitku container=webapp
gagal() { echo "::error::[$server] $*"; exit 1; }
api() { curl -sSk --fail-with-body --connect-timeout 10 --max-time 300 -H "X-API-Key: $PORTAINER_TOKEN" "${PORTAINER_URL%/}/api$1" "${@:2}"; }

daftar=$(api /endpoints) || gagal "Portainer menolak atau tidak terjangkau: $daftar"
env_id=$(jq -r --arg n "$server" '.[] | select(.Name == $n) | .Id' <<<"$daftar")
[ -n "$env_id" ] || gagal "environment tidak ditemukan. Yang ada: $(jq -r '[.[].Name] | join(", ")' <<<"$daftar")"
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
# Env dikirim balik apa adanya: Portainer versi lama mengosongkannya bila tidak disertakan. Jangan pernah mencetak $info (berisi password).
isi=$(jq -c '{Env, RepullImageAndRedeploy: true, PullImage: true, RepositoryReferenceName: .GitConfig.ReferenceName,
              RepositoryAuthentication: (.GitConfig.Authentication != null)}' <<<"$info")
balasan=$(api "/stacks/$id/git/redeploy?endpointId=$env_id" -X PUT -H 'Content-Type: application/json' -d @- <<<"$isi") \
  || gagal "Portainer menolak deploy: $(jq -r '"\(.message) (\(.details))"' <<<"$balasan" 2>/dev/null || echo 'tidak ada balasan')"
tunggu
[ "$status" = 1 ] || gagal "deploy gagal: $(jq -r '.DeploymentStatus[-1].Message // "lihat log Portainer"' <<<"$info")"

sleep 10     # beri waktu: container yang rusak akan restart terus
c=$(api "/endpoints/$env_id/docker/containers/$container/json") || gagal "container $container tidak ada"
versi=$(jq -r '.Config.Labels["org.opencontainers.image.revision"] // "tanpa label"' <<<"$c")
[ "$versi" = "$COMMIT" ] || gagal "container masih versi lama ($versi), seharusnya $COMMIT"
jq -e '.State.Running and .RestartCount == 0' <<<"$c" >/dev/null || gagal "container versi baru tidak mau jalan. Lihat log $container di Portainer"

curl -fsSL -o /dev/null --retry 12 --retry-delay 5 --retry-all-errors --max-time 10 "$APP_URL" || gagal "$APP_URL tidak bisa dibuka"
echo "[$server] OK, sekarang menjalankan ${COMMIT:0:7}"