#!/usr/bin/env bash
input=$(cat)

cwd_raw=$(echo "$input" | jq -r '.cwd // empty')

# Mirrors starship [directory]: start at the repo root when inside one,
# swap ~ for the home icon, keep the last 3 segments.
compress_path() {
  local p="$1" top
  top=$(git -C "$p" rev-parse --show-toplevel 2>/dev/null)
  if [ -n "$top" ] && [[ "$p/" == "$top/"* ]]; then
    p="${top##*/}${p#"$top"}"
  elif [[ "$p/" == "$HOME/"* ]]; then
    p="󰋜${p#"$HOME"}"
  fi
  local parts n
  IFS='/' read -ra parts <<< "$p"
  n="${#parts[@]}"
  if [ "$n" -gt 3 ]; then
    p="…/${parts[n-3]}/${parts[n-2]}/${parts[n-1]}"
  fi
  echo "$p"
}
cwd=$(compress_path "$cwd_raw")
used_pct=$(echo "$input" | jq -r '.context_window.used_percentage // 0')
# Calculate actual context tokens: uncached + cache_creation + cache_read
ctx_tokens=$(echo "$input" | jq -r '
  .context_window.current_usage |
  if . then
    ((.input_tokens // 0) + (.cache_creation_input_tokens // 0) + (.cache_read_input_tokens // 0))
  else 0 end
')
ctx_window_size=$(echo "$input" | jq -r '.context_window.context_window_size // empty')
five_hour_pct=$(echo "$input" | jq -r '.rate_limits.five_hour.used_percentage // empty')
five_hour_resets=$(echo "$input" | jq -r '.rate_limits.five_hour.resets_at // empty')
model=$(echo "$input" | jq -r '.model.display_name // empty')

# --- Claude process uptime (walk up to the claude ancestor) ---
now_ts=$(date +%s)
pid=$PPID
while [ "${pid:-0}" -gt 1 ] && [ "$(ps -o comm= -p "$pid")" != claude ]; do
  pid=$(ps -o ppid= -p "$pid" | tr -d ' ')
done
[ "${pid:-0}" -gt 1 ] || pid=$PPID
elapsed=$(ps -o etimes= -p "$pid" | tr -d ' ')
w=$(( elapsed / 604800 )) d=$(( elapsed % 604800 / 86400 )) h=$(( elapsed % 86400 / 3600 ))
session_dur="$(( elapsed % 3600 / 60 ))M"
[ "$elapsed" -ge 3600 ] && session_dur="${h}H $session_dur"
[ "$elapsed" -ge 86400 ] && session_dur="${d}D $session_dur"
[ "$w" -gt 0 ] && session_dur="${w}W $session_dur"

# Color helpers
RESET='\033[00m'
BOLD='\033[01m'
DIM='\033[02m'
GREEN='\033[01;32m'
BLUE='\033[01;34m'
YELLOW='\033[01;33m'
CYAN='\033[01;36m'
MAGENTA='\033[01;35m'
RED='\033[01;31m'
WHITE='\033[01;37m'

SEP="${DIM} | ${RESET}"

# --- Section 1: uptime, redder per day (green, yellow, orange, red) ---
case $(( elapsed / 86400 )) in
  0) up_color="$GREEN" ;;
  1) up_color="$YELLOW" ;;
  2) up_color='\033[01;38;5;208m' ;;
  *) up_color="$RED" ;;
esac
printf "${up_color}%s${RESET}" "$session_dur"

# Restart hint: the installed binary is not the version this session runs.
running=$(echo "$input" | jq -r '.version // empty')
installed=$(basename "$(readlink -f "$HOME/.local/bin/claude")")
if [ -n "$running" ] && [[ "$installed" =~ ^[0-9]+\. ]] && [ "$running" != "$installed" ]; then
  printf "${SEP}${BLUE}⟳ restart to update${RESET}"
fi

# --- Section 2: working directory ---
if [ -n "$cwd" ]; then
  printf "${SEP}${BLUE}%s${RESET}" "$cwd"
fi

# --- Section 3: model name, colored by family (256-color) ---
if [ -n "$model" ]; then
  case "${model,,}" in
    *fable*)  model_color='\033[01;38;5;196m' ;; # red
    *opus*)   model_color='\033[01;38;5;208m' ;; # orange
    *sonnet*) model_color='\033[01;38;5;220m' ;; # yellow
    *haiku*)  model_color='\033[01;38;5;157m' ;; # light green
    *)        model_color="$WHITE" ;;
  esac
  printf "${SEP}${model_color}%s${RESET}" "$model"
fi

# --- Section 4: language versions (only when relevant files exist in cwd) ---
if [ -n "$cwd_raw" ]; then
  lang_parts=""

  # Node.js
  if [ -f "$cwd_raw/package.json" ] || [ -f "$cwd_raw/.nvmrc" ] || [ -f "$cwd_raw/.node-version" ]; then
    node_ver=$(node --version 2>/dev/null | sed 's/^v//')
    [ -n "$node_ver" ] && lang_parts="${lang_parts} ${CYAN}\ued0d ${node_ver}${RESET}"
  fi

  # Python
  if [ -f "$cwd_raw/pyproject.toml" ] || [ -f "$cwd_raw/setup.py" ] || [ -f "$cwd_raw/requirements.txt" ] || [ -f "$cwd_raw/Pipfile" ]; then
    py_ver=$(python3 --version 2>/dev/null | awk '{print $2}')
    venv=""
    [ -n "$VIRTUAL_ENV" ] && venv=" ($(basename "$VIRTUAL_ENV"))"
    [ -n "$py_ver" ] && lang_parts="${lang_parts} ${CYAN}\ue235 ${py_ver}${venv}${RESET}"
  fi

  # Rust
  if [ -f "$cwd_raw/Cargo.toml" ]; then
    rs_ver=$(rustc --version 2>/dev/null | awk '{print $2}')
    [ -n "$rs_ver" ] && lang_parts="${lang_parts} ${CYAN}\ue68b ${rs_ver}${RESET}"
  fi

  # Go
  if [ -f "$cwd_raw/go.mod" ]; then
    go_ver=$(go version 2>/dev/null | awk '{print $3}' | sed 's/^go//')
    [ -n "$go_ver" ] && lang_parts="${lang_parts} ${CYAN}\ue627 ${go_ver}${RESET}"
  fi

  if [ -n "$lang_parts" ]; then
    printf "${SEP}%b" "${lang_parts# }"
  fi
fi

# --- Section 5: docker context (skip default) ---
docker_ctx=$(docker context show 2>/dev/null)
if [ -n "$docker_ctx" ] && [ "$docker_ctx" != "default" ]; then
  printf "${SEP}${CYAN}\uf308 %s${RESET}" "$docker_ctx"
fi

# --- Section 6: ProtonVPN (reuse cache file, same as starship) ---
proton_cache="$HOME/.cache/Proton/VPN/connection/connection_persistence.json"
if [ -f "$proton_cache" ]; then
  proton_city=$(python3 -c "
import json, os
conn_file = os.path.expanduser('~/.cache/Proton/VPN/connection/connection_persistence.json')
srv_file = os.path.expanduser('~/.cache/Proton/VPN/serverlist.json')
try:
  with open(conn_file) as f: conn = json.load(f)
  with open(srv_file) as f: sl = json.load(f)
  servers = {s['Name']: s for s in sl.get('LogicalServers', [])}
  sv = servers.get(conn['server']['server_name'], {})
  print(sv.get('City', '') or sv.get('ExitCountry', ''))
except: pass
" 2>/dev/null)
  [ -n "$proton_city" ] && printf "${SEP}${MAGENTA}󰦝 %s${RESET}" "$proton_city"
fi

# --- Section 8: context window usage ---
if [ -n "$used_pct" ]; then
  if awk "BEGIN{exit !($used_pct >= 80)}"; then
    ctx_color="$RED"
  elif awk "BEGIN{exit !($used_pct >= 50)}"; then
    ctx_color="$YELLOW"
  else
    ctx_color="$CYAN"
  fi
  token_str=""
  if [ -n "$ctx_window_size" ]; then
    if [ -n "$ctx_tokens" ] && [ "$ctx_tokens" -gt 0 ] 2>/dev/null; then
      used_k=$(awk "BEGIN{printf \"%.0f\", $ctx_tokens / 1000}")
    else
      used_k=$(awk "BEGIN{printf \"%.0f\", ($used_pct / 100) * $ctx_window_size / 1000}")
    fi
    # Auto-compact fires at roughly window - 33k (20k output reserve + 13k buffer).
    # The window is the configured cap, never more than the model's own size.
    window=${CLAUDE_CODE_AUTO_COMPACT_WINDOW:-$(jq -r '.autoCompactWindow // empty' "$HOME/.claude/settings.json" 2>/dev/null)}
    [ "$window" = auto ] && window=400000  # auto compacts near 400k on 1M models
    [[ "$window" =~ ^[0-9]+$ ]] && [ "$window" -lt "$ctx_window_size" ] || window=$ctx_window_size
    left_k=$(( (window - 33000) / 1000 - used_k ))
    [ "$left_k" -lt 0 ] && left_k=0
    token_str=" ${GREEN}${used_k}k/~${left_k}k${RESET}"
  fi
  printf "${SEP}${ctx_color}ctx:%.0f%%${RESET}%b" "$used_pct" "$token_str"
fi

# --- Section 9: 5-hour rate limit (only shown at >= 80%) ---
if [ -n "$five_hour_pct" ] && awk "BEGIN{exit !($five_hour_pct >= 80)}"; then
  reset_str=""
  if [ -n "$five_hour_resets" ]; then
    now=$(date +%s)
    secs_left=$(( five_hour_resets - now ))
    if [ "$secs_left" -gt 0 ]; then
      hrs=$(( secs_left / 3600 ))
      mins=$(( (secs_left % 3600) / 60 ))
      if [ "$hrs" -gt 0 ]; then
        reset_str=" (resets ${hrs}h${mins}m)"
      else
        reset_str=" (resets ${mins}m)"
      fi
    fi
  fi
  printf "${SEP}${RED}limit:%.0f%%%s${RESET}" "$five_hour_pct" "$reset_str"
fi

# --- Section 10: weekly rate limit (always shown) ---
# Claude Code sends no rate_limits until the first API response, so cache the
# newest "resets_at pct" seen by any session; later reset, then higher pct, wins.
week_cache="${WEEK_CACHE:-$HOME/.claude/week-limit-last}"
week_live=$(echo "$input" | jq -r '.rate_limits.seven_day | select(.used_percentage != null) | "\(.resets_at // 0) \(.used_percentage)"')
week_best=$(printf '%s\n' "$week_live" "$(cat "$week_cache" 2>/dev/null)" | grep . | sort -k1,1n -k2,2g | tail -1)
read -r week_resets week_pct <<< "$week_best"
[ -n "$week_best" ] && echo "$week_best" > "$week_cache.$$" && mv "$week_cache.$$" "$week_cache"
# Cached window already reset: nothing used in the new one yet.
if [ "${week_resets:-0}" -gt 0 ] && [ "$week_resets" -le "$now_ts" ]; then
  week_pct=0 week_resets=
fi
[ "$week_resets" = 0 ] && week_resets=
if [ -n "$week_pct" ]; then
  if awk "BEGIN{exit !($week_pct >= 80)}"; then
    week_color="$RED"
  elif awk "BEGIN{exit !($week_pct >= 50)}"; then
    week_color="$YELLOW"
  else
    week_color="$CYAN"
  fi
  printf "${SEP}${week_color}week:%.0f%%${RESET}" "$week_pct"
  # Projection from past weeks' shape, see statusline-week-proj.py.
  proj=$([ -n "$week_resets" ] && python3 "$HOME/.claude/statusline-week-proj.py" "$week_pct" "$week_resets" 2>/dev/null)
  if [ -n "$proj" ]; then
    proj_color="$DIM"; [ "$proj" -ge 100 ] && proj_color="$RED"
    printf " ${proj_color}~%s%%${RESET}" "$proj"
  fi
else
  printf "${SEP}${DIM}week:?${RESET}"
fi

# --- Section 11: load average + available RAM, each green/yellow/red ---
read -r load1 _ < /proc/loadavg
free_g=$(awk '/^MemAvailable:/{printf "%.1f", $2/1048576}' /proc/meminfo)
# load: yellow at half the cores, red at all of them. RAM: yellow under 8G, red under 4G.
read -r l_lvl f_lvl < <(awk -v l="$load1" -v c="$(nproc)" -v f="$free_g" 'BEGIN{print (l>=c?2:l>=c/2?1:0), (f<4?2:f<8?1:0)}')
levels=("$GREEN" "$YELLOW" "$RED")
printf "${SEP}${CYAN}load:${levels[$l_lvl]}%s${RESET}${DIM} · ${RESET}${CYAN}free:${levels[$f_lvl]}%sG${RESET}" "$load1" "$free_g"
