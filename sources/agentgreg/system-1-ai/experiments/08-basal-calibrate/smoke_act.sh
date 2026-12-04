#!/bin/bash
# act with max_error 0.05 on basal-2.0-mini, served with the shipped CALIBRATION.json and with the fitted file
# (--strict-calibration): which types the server lets decide automatically. usage: bash smoke_act.sh
cd "$(dirname "$0")"
B=~/basal-bench-env/bin/basal-serve
REQ='{"state":"Klient: Paczka przyszła uszkodzona, chcę zwrotu pieniędzy.","questions":{
 "dzial":{"type":"act","instructions":"Do którego działu skierować sprawę?","criteria":{"zwroty":"Zwroty i reklamacje","faktury":"Faktury","techniczny":"Wsparcie techniczne"},"costs":{"do_zwrotow":{"zwroty":0,"faktury":10,"techniczny":10},"do_faktur":{"zwroty":10,"faktury":0,"techniczny":10},"human":{"zwroty":1,"faktury":1,"techniczny":1}},"max_error":0.05},
 "rekl":{"type":"act","instructions":"Czy klient składa reklamację?","criteria":{"true":"tak","false":"nie"},"costs":{"przyjmij":{"true":0,"false":10},"odrzuc":{"true":10,"false":0},"human":{"true":1,"false":1}},"max_error":0.05}}}'
for f in shipped custom; do
  X=(); [ $f = custom ] && X=(--calibration cal/CALIBRATION.custom_basal-2.0-mini.json --strict-calibration)
  $B --model Remek/basal-2.0-mini --mode mps "${X[@]}" --port 8009 --host 127.0.0.1 > log_serve_${f}_basal-2.0-mini.txt 2>&1 &
  S=$!
  for i in $(seq 1 90); do curl -sf http://127.0.0.1:8009/health >/dev/null && break; sleep 1; done
  echo "== $f"
  curl -s http://127.0.0.1:8009/v1/systemone -H 'Content-Type: application/json' -d "$REQ" > smoke_act_${f}_basal-2.0-mini.json
  python3 -c "
import json; r=json.load(open('smoke_act_${f}_basal-2.0-mini.json'))
for k,a in r.get('answers',{}).items(): print(' ',k, {x:a.get(x) for x in ['action','answer','confidence','deferred','refused','max_error','calibration']})
print(' ', r.get('error',''))"
  kill $S; wait $S 2>/dev/null
done
