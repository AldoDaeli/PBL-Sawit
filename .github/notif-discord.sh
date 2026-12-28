#!/usr/bin/env bash
# Kirim hasil workflow ini ke Discord dalam bentuk kartu. Dipanggil dari job terakhir di ci.yml dan deploy.yml.
# Butuh env: GH_TOKEN, DISCORD (URL webhook), NAMA (mis. "Deploy"), GAGAL (true/false), COMMIT
# Opsional: LANGKAH (regex; yang ditampilkan langkahnya, bukan job-nya), SITUS (tautan), PING (mis. "<@&123>", hanya saat gagal)
#           VERSI_LAMA (commit sebelum deploy), ROLLBACK (success/failure/skipped: hasil pengembalian otomatis ke VERSI_LAMA)
#           JENIS=rollback atau JENIS=migrasi: kartu khusus untuk channel-nya sendiri (MIGRASI, CADANGAN, MANUAL, OLEH)
set -euo pipefail
api() { gh api "repos/$GITHUB_REPOSITORY/$1"; }

run=$(api "actions/runs/$GITHUB_RUN_ID")
commit=$(api "commits/$COMMIT")
jobs=$(api "actions/runs/$GITHUB_RUN_ID/jobs?per_page=100" | jq '[.jobs[] | select(.status == "completed")]')

# Alasan gagal: langkah yang gagal + pesan ::error:: dari langkah itu
alasan=
while IFS=$'\t' read -r id url nama langkah; do
  [ -n "$id" ] || continue
  pesan=$(api "check-runs/$id/annotations" | jq -r '[.[] | select(.annotation_level == "failure") | .message
            | select(startswith("Process completed") | not)][0] // "" | .[0:300]' || true)
  alasan+="[$nama]($url) › $langkah"$'\n'
  [ -z "$pesan" ] || alasan+="> ${pesan//$'\n'/$'\n'> }"$'\n'
done < <(jq -r '.[] | select(.conclusion == "failure") | [.id, .html_url, .name, ([.steps[] | select(.conclusion == "failure") | .name][0] // "tidak diketahui")] | @tsv' <<<"$jobs")

kirim() { curl -fsS --retry 3 -H 'Content-Type: application/json' -d @- "$DISCORD"; }

if [ -n "${JENIS:-}" ]; then
  jq -n --argjson run "$run" --argjson commit "$commit" --arg alasan "$alasan" --arg jenis "$JENIS" --arg gagal "$GAGAL" --arg ping "${PING:-}" \
        --arg lama "${VERSI_LAMA:-}" --arg rollback "${ROLLBACK:-}" --arg manual "${MANUAL:-}" --arg oleh "${OLEH:-}" \
        --arg migrasi "${MIGRASI:-}" --arg cadangan "${CADANGAN:-}" --arg repo "$GITHUB_SERVER_URL/$GITHUB_REPOSITORY" '
    def versi: if . == "" then "tidak diketahui" else "[`\(.[0:7])`](\($repo)/commit/\(.))" end;
    ($migrasi | test("gagal"; "i")) as $mgagal
    | (if $jenis == "migrasi" then
         if $mgagal then {t: "❌ Migrasi database GAGAL", w: 15548997, i: "Struktur database bisa jadi baru berubah sebagian. Website tetap memakai versi lama.",
              f: [{name: "Migrasi", value: $migrasi},
                  {name: "Yang perlu dicek", value: "1. Baca log di bagian Penyebab\n2. Perbaiki file migrasinya, lalu buat PR baru\n3. Pulihkan cadangan hanya kalau datanya rusak"}]}
         else {t: "🗄️ Migrasi database berhasil", w: 5763719, i: "Struktur database sudah diperbarui.",
              f: [{name: "Migrasi", value: ($migrasi | sub("Migrasi selesai: "; ""))}]} end
         | .f += [(if $cadangan != "" then {name: "Cadangan sebelum migrasi", value: "`\($cadangan)` di volume cadangan web-server-1"} else empty end),
                  {name: "Commit", value: ($commit.sha | versi)}]
       elif $manual == "true" and $gagal != "true" then
         {t: "↩️ Rollback manual berhasil", w: 5763719, i: "Kedua server memakai versi yang dipilih.", f: [{name: "Dari", value: ($lama | versi), inline: true}, {name: "Ke", value: ($commit.sha | versi), inline: true}]}
       elif $manual == "true" and $rollback != "failure" then
         {t: "❌ Rollback manual GAGAL", w: 15548997, i: "Versi yang dipilih tidak bisa dipasang. Server tetap memakai versi sebelumnya.", f: [{name: "Versi sekarang", value: ($lama | versi)}]}
       elif $rollback == "success" then
         {t: "↩️ Rollback otomatis berhasil", w: 16705372,
          i: "Versi yang dipasang bermasalah, jadi server dikembalikan ke versi sebelumnya.", f: [{name: "Dari", value: ($commit.sha | versi), inline: true}, {name: "Ke", value: ($lama | versi), inline: true}]}
       else {t: "🚨 Rollback GAGAL, cek server sekarang", w: 15548997, i: "Versi yang dipasang bermasalah, dan versi sebelumnya juga tidak bisa dipasang.",
          f: [{name: "Dari", value: ($commit.sha | versi), inline: true}, {name: "Ke", value: ($lama | versi), inline: true}]} end) as $k
    | {content: (if $k.w == 15548997 then $ping else "" end), allowed_mentions: {parse: ["roles"]}, embeds: [{
        title: $k.t, url: $run.html_url, color: $k.w, description: $k.i,
        fields: ($k.f + [(if $alasan != "" and ($jenis != "migrasi" or $mgagal) then {name: "Penyebab", value: $alasan[0:1000]} else empty end),
                         (if $manual == "true" then {name: "Dijalankan oleh", value: $oleh} else empty end)]),
        footer: {text: "SawitKU · \(if $jenis == "migrasi" then "Migrasi" else "Rollback" end)"}, timestamp: (now | todateiso8601)}]}' | kirim
  exit 0
fi

jq -n --argjson run "$run" --argjson commit "$commit" --argjson jobs "$jobs" --arg alasan "$alasan" \
      --arg nama "$NAMA" --arg gagal "$GAGAL" --arg langkah "${LANGKAH:-}" --arg situs "${SITUS:-}" --arg ping "${PING:-}" \
      --arg lama "${VERSI_LAMA:-}" --arg rollback "${ROLLBACK:-}" --arg repo "$GITHUB_SERVER_URL/$GITHUB_REPOSITORY" '
  def ikon: {success: "✅", failure: "❌", skipped: "⏭️"}[. // ""] // "⚪";
  def lama: if . >= 60 then "\(. / 60 | floor) mnt \(. % 60) dtk" else "\(.) dtk" end;
  def durasi: if .conclusion != "skipped" and .started_at and .completed_at
              then " · " + ((.completed_at | fromdateiso8601) - (.started_at | fromdateiso8601) | lama) else "" end;
  # Commit merge: pakai judul PR, bukan "Merge pull request #27 from ..."
  ($commit.commit.message | split("\n") | map(select(. != ""))) as $m
  | (if ($m[0] | test("^Merge pull request #")) and $m[1] then "\($m[1]) (\($m[0] | capture("(?<n>#[0-9]+)").n))" else $m[0] end) as $judul
  | (if $gagal == "true" and $rollback == "success" then ["❌", "GAGAL, sudah kembali ke versi sebelumnya", 15548997]
     elif $gagal == "true" and $rollback == "failure" then ["🚨", "GAGAL dan rollback juga gagal, cek server sekarang", 15548997]
     elif $gagal == "true" then ["❌", "GAGAL", 15548997]
     elif $alasan != "" then ["⚠️", "berhasil, ada catatan", 16705372]
     else ["✅", "berhasil", 5763719] end) as [$i, $status, $warna]
  | {content: (if $gagal == "true" then $ping else "" end), allowed_mentions: {parse: ["roles"]},
     embeds: [{
       author: {name: ($commit.author.login // $commit.commit.author.name), icon_url: ($commit.author.avatar_url // "https://github.com/github.png")},
       title: "\($i) \($nama) \($status)", url: $run.html_url, color: $warna,
       description: "**\($judul[0:200])**\n[`\($commit.sha[0:7])`](\($commit.html_url)) di `\($run.head_branch)`",
       fields: ([
         {name: "Hasil", value: ([if $langkah != "" then $jobs[].steps[] | select((.name | test($langkah)) and .conclusion != "skipped") else $jobs[] end
                                  | "\(.conclusion | ikon) \(.name)\(durasi)"] | join("\n") | .[0:1000])},
         (if $alasan != "" then {name: "Penyebab", value: $alasan[0:1000]} else empty end),
         (if $lama != "" and $lama != $commit.sha then
            if $rollback == "success" then {name: "Yang jalan sekarang", value: "[`\($lama[0:7])`](\($repo)/commit/\($lama))"}
            elif $gagal != "true" then {name: "Kalau ternyata bermasalah", value: "[Buka halaman rollback](\($repo)/actions/workflows/deploy.yml) → **Run workflow** → isi `\($lama[0:7])`"}
            else empty end else empty end),
         {name: "Total waktu", value: (now - ($run.run_started_at | fromdateiso8601) | floor | lama), inline: true},
         (if $situs != "" then {name: "Website", value: "[Buka](\($situs))", inline: true} else empty end)
       ] | map(select(.value != ""))),
       footer: {text: "SawitKU · \($run.name) #\($run.run_number)"}, timestamp: (now | todateiso8601)
     }]}' \
  | kirim