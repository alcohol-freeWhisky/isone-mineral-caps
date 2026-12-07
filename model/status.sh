#!/bin/bash
# Progress of a task list: bash model/status.sh [tasks/tasks_all.txt]
L=${1:-$ISONE_WORK/tasks/tasks_all.txt}
timeout 30 squeue -h -u $USER -n isone_macro -o "%P %T" 2>/dev/null | sort | uniq -c || echo "squeue failed"
opt=0; fail=0; lock=0; tot=0
while read c; do tot=$((tot+1)); if grep -qs '"OPTIMAL"' $c/run_status.json; then opt=$((opt+1)); elif [ -f $c/.failed ]; then fail=$((fail+1)); elif [ -d $c/.lock ]; then lock=$((lock+1)); fi; done < $L
echo "total=$tot optimal=$opt failed=$fail running=$lock remaining=$((tot-opt-fail-lock))"
