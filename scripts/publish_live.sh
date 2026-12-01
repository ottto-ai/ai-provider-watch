#!/usr/bin/env bash
# SPDX-FileCopyrightText: AI Provider Watch maintainers
# SPDX-License-Identifier: Apache-2.0
set -euo pipefail
directory=$1
endpoint="https://${APW_R2_ACCOUNT_ID}.r2.cloudflarestorage.com"
put() {
  aws s3api put-object --endpoint-url "$endpoint" --bucket "$APW_R2_BUCKET" \
    --key "$1" --body "$directory/$2" --content-type "$3" \
    --cache-control "public, max-age=60" >/dev/null
}
for name in index.html latest.json events.json events.ndjson feed.json rss.xml atom.xml source-catalog.json health.json provenance.json; do
  case "$name" in
    feed.json) type=application/feed+json ;;
    *.json) type=application/json ;;
    *.ndjson) type=application/x-ndjson ;;
    *.xml) type=application/xml ;;
    *.html) type='text/html; charset=utf-8' ;;
  esac
  # Preserve the MIME inference previously used by s3 sync for versioned keys.
  aws s3 cp "$directory/$name" "s3://${APW_R2_BUCKET}/v1/$name" \
    --endpoint-url "$endpoint" --cache-control "public, max-age=60" --only-show-errors
  put "$name" "$name" "$type"
done
put v1 index.html 'text/html; charset=utf-8'
put v1/ index.html 'text/html; charset=utf-8'
