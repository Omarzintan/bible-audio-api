#!/usr/bin/env bash
# scripts/check_quota.sh — Query remaining ElevenLabs character quota
#
# Usage:
#   ./scripts/check_quota.sh              # loads ELEVENLABS_API_KEY from environment or .env
#   ./scripts/check_quota.sh <API_KEY>    # explicit API key

set -euo pipefail

API_KEY="${1:-${ELEVENLABS_API_KEY:-}}"

if [ -z "$API_KEY" ] && [ -f .env ]; then
    API_KEY=$(grep -E '^ELEVENLABS_API_KEY=' .env | cut -d '=' -f2- | tr -d '"'\'' ' || true)
fi

if [ -z "$API_KEY" ]; then
    echo "❌ Error: ELEVENLABS_API_KEY is not set."
    echo "Usage: ./scripts/check_quota.sh [API_KEY]"
    exit 1
fi

RESPONSE=$(curl -s -w "\n%{http_code}" -H "xi-api-key: $API_KEY" "https://api.elevenlabs.io/v1/user/subscription")
HTTP_STATUS=$(echo "$RESPONSE" | tail -n1)
BODY=$(echo "$RESPONSE" | sed '$d')

if [ "$HTTP_STATUS" != "200" ]; then
    echo "❌ ElevenLabs API error (HTTP $HTTP_STATUS):"
    echo "$BODY"
    exit 1
fi

TIER=$(echo "$BODY" | jq -r '.tier // "unknown"')
USED=$(echo "$BODY" | jq -r '.character_count // 0')
LIMIT=$(echo "$BODY" | jq -r '.character_limit // 0')
STATUS=$(echo "$BODY" | jq -r '.status // "unknown"')
RESET_UNIX=$(echo "$BODY" | jq -r '.next_character_count_reset_unix // empty')
REMAINING=$((LIMIT - USED))

if [ "$LIMIT" -gt 0 ]; then
    PERCENT=$(awk "BEGIN {printf \"%.1f\", ($USED / $LIMIT) * 100}")
else
    PERCENT="0.0"
fi

if [ -n "$RESET_UNIX" ]; then
    # Works on both macOS and Linux/Raspberry Pi
    RESET_DATE=$(date -r "$RESET_UNIX" "+%Y-%m-%d %H:%M:%S" 2>/dev/null || date -d "@$RESET_UNIX" "+%Y-%m-%d %H:%M:%S" 2>/dev/null || echo "Unix timestamp: $RESET_UNIX")
else
    RESET_DATE="Unknown"
fi

echo "========================================"
echo "🎙️  ElevenLabs Quota Status"
echo "========================================"
echo "  Status            : $STATUS"
echo "  Subscription Tier : $TIER"
echo "  Used Characters   : $(printf "%'d" "$USED") (${PERCENT}%)"
echo "  Total Limit       : $(printf "%'d" "$LIMIT")"
echo "  Remaining         : $(printf "%'d" "$REMAINING")"
echo "  Quota Resets On   : $RESET_DATE"
echo "========================================"
