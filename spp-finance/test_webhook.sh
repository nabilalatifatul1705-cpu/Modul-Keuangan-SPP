#!/usr/bin/env bash
# Uji webhook dengan curl.  Pemakaian:  ./test_webhook.sh <billing_id> <jumlah>
# Contoh:  ./test_webhook.sh 120 2000000
BASE="${BASE:-http://127.0.0.1:8000}"
SECRET="${WEBHOOK_SECRET:-demo-secret-key}"
BID="${1:?isi billing_id}"; AMT="${2:?isi jumlah}"
TRX="TRX-$(date +%s)"
BODY="{\"transaction_id\":\"$TRX\",\"billing_id\":$BID,\"amount\":$AMT,\"status\":\"success\",\"method\":\"VA_BCA\"}"
SIG=$(printf '%s' "$BODY" | openssl dgst -sha256 -hmac "$SECRET" | awk '{print $NF}')

echo "== 1. Signature SALAH -> harus 401"
curl -s -w "  [HTTP %{http_code}]\n" -X POST "$BASE/webhook/payment" -H "Content-Type: application/json" -H "X-Signature: salah" -d "$BODY"
echo "== 2. Signature BENAR -> 200, billing berubah, struk dikirim"
curl -s -w "  [HTTP %{http_code}]\n" -X POST "$BASE/webhook/payment" -H "Content-Type: application/json" -H "X-Signature: $SIG" -d "$BODY"
echo "== 3. Kirim ulang transaksi yang sama -> 200 duplicate (tidak dobel catat)"
curl -s -w "  [HTTP %{http_code}]\n" -X POST "$BASE/webhook/payment" -H "Content-Type: application/json" -H "X-Signature: $SIG" -d "$BODY"
