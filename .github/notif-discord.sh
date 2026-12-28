#!/usr/bin/env bash
# Kirim hasil workflow ini ke Discord dalam bentuk kartu. Dipanggil dari job terakhir di ci.yml dan deploy.yml.
# Butuh env: GH_TOKEN, DISCORD (URL webhook), NAMA (mis. "Deploy"), GAGAL (true/false), COMMIT
# Opsional: LANGKAH (regex; yang ditampilkan langkahnya, bukan job-nya), SITUS (tautan), PING (mis. "<@&123>", hanya saat gagal)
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

jq -n --argjson run "$run" --argjson commit "$commit" --argjson jobs "$jobs" --arg alasan "$alasan" \
      --arg nama "$NAMA" --arg gagal "$GAGAL" --arg langkah "${LANGKAH:-}" --arg situs "${SITUS:-}" --arg ping "${PING:-}" '
  def ikon: {success: "✅", failure: "❌", skipped: "⏭️"}[. // ""] // "⚪";
  def lama: if . >= 60 then "\(. / 60 | floor) mnt \(. % 60) dtk" else "\(.) dtk" end;
  def durasi: if .conclusion != "skipped" and .started_at and .completed_at
              then " · " + ((.completed_at | fromdateiso8601) - (.started_at | fromdateiso8601) | lama) else "" end;
  # Commit merge: pakai judul PR, bukan "Merge pull request #27 from ..."
  ($commit.commit.message | split("\n") | map(select(. != ""))) as $m
  | (if ($m[0] | test("^Merge pull request #")) and $m[1] then "\($m[1]) (\($m[0] | capture("(?<n>#[0-9]+)").n))" else $m[0] end) as $judul
  | (if $gagal == "true" then ["❌", "GAGAL", 15548997]
     elif $alasan != "" then ["⚠️", "berhasil, ada catatan", 16705372]
     else ["✅", "berhasil", 5763719] end) as [$i, $status, $warna]
  | {content: (if $gagal == "true" then $ping else "" end), allowed_mentions: {parse: ["roles"]},
     embeds: [{
       author: {name: ($commit.author.login // $commit.commit.author.name), icon_url: ($commit.author.avatar_url // "https://github.com/github.png")},
       title: "\($i) \($nama) \($status)", url: $run.html_url, color: $warna,
       description: "**\($judul[0:200])**\n[`\($commit.sha[0:7])`](\($commit.html_url)) di `\($run.head_branch)`",
       fields: ([
         {name: "Hasil", value: ([if $langkah != "" then $jobs[].steps[] | select(.name | test($langkah)) else $jobs[] end
                                  | "\(.conclusion | ikon) \(.name)\(durasi)"] | join("\n") | .[0:1000])},
         (if $alasan != "" then {name: "Penyebab", value: $alasan[0:1000]} else empty end),
         {name: "Total waktu", value: (now - ($run.run_started_at | fromdateiso8601) | floor | lama), inline: true},
         (if $situs != "" then {name: "Website", value: "[Buka](\($situs))", inline: true} else empty end)
       ] | map(select(.value != ""))),
       footer: {text: "SawitKU · \($run.name) #\($run.run_number)"}, timestamp: (now | todateiso8601)
     }]}' \
  | curl -fsS --retry 3 -H 'Content-Type: application/json' -d @- "$DISCORD"