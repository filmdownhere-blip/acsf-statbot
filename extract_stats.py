import json
import os
import subprocess
import time
from datetime import datetime, timezone

import gspread
from google import genai
from google.genai import types
from google.oauth2.service_account import Credentials
from unidecode import unidecode

# --- CONFIGURATION ---
SOURCES = [
    # Sheet 1: 14oYJVnkb_r_PKOF4VC9XJ5wWF2VN7n4bwJttkWVY_pQ (2026-27)
    {
        "label": "26/27 Premier League",
        "competition": "Premier League",
        "playlist_url": "https://www.youtube.com/playlist?list=PLKfiOy8tEK8M",
        "sheet_id": "14oYJVnkb_r_PKOF4VC9XJ5wWF2VN7n4bwJttkWVY_pQ",
        "active": True,
    },
    {
        "label": "26/27 La Liga",
        "competition": "La Liga",
        "playlist_url": "https://www.youtube.com/playlist?list=PLcOLUPfqT1cE",
        "sheet_id": "14oYJVnkb_r_PKOF4VC9XJ5wWF2VN7n4bwJttkWVY_pQ",
        "active": True,
    },
    {
        "label": "26/27 UEFA Champions League",
        "competition": "UEFA Champions League",
        "playlist_url": "https://www.youtube.com/playlist?list=PLNZNtJzc_fnY",
        "sheet_id": "14oYJVnkb_r_PKOF4VC9XJ5wWF2VN7n4bwJttkWVY_pQ",
        "active": True,
    },
    {
        "label": "26/27 UEFA Europa League",
        "competition": "UEFA Europa League",
        "playlist_url": "https://www.youtube.com/playlist?list=PLQe4JtPjFAYI",
        "sheet_id": "14oYJVnkb_r_PKOF4VC9XJ5wWF2VN7n4bwJttkWVY_pQ",
        "active": True,
    },
    {
        "label": "26/27 UEFA Conference League",
        "competition": "UEFA Conference League",
        "playlist_url": "https://www.youtube.com/playlist?list=PLRwmMtgHUFGo",
        "sheet_id": "14oYJVnkb_r_PKOF4VC9XJ5wWF2VN7n4bwJttkWVY_pQ",
        "active": True,
    },
    # Sheet 2: 1UZOSvDCDdBuZdOAs1DTRx-FmmBF8NrDFpMKftZ-PXAo
    {
        "label": "Sheet 2 - Premier League",
        "competition": "Premier League",
        "playlist_url": "https://www.youtube.com/playlist?list=PLZB-UL3wRqnA",
        "sheet_id": "1UZOSvDCDdBuZdOAs1DTRx-FmmBF8NrDFpMKftZ-PXAo",
        "active": True,
    },
    {
        "label": "Sheet 2 - La Liga",
        "competition": "La Liga",
        "playlist_url": "https://www.youtube.com/playlist?list=PLUo2L7kMV5Fs",
        "sheet_id": "1UZOSvDCDdBuZdOAs1DTRx-FmmBF8NrDFpMKftZ-PXAo",
        "active": True,
    },
    {
        "label": "Sheet 2 - UEFA Champions League",
        "competition": "UEFA Champions League",
        "playlist_url": "https://www.youtube.com/playlist?list=PLPCl8I-LpgRI",
        "sheet_id": "1UZOSvDCDdBuZdOAs1DTRx-FmmBF8NrDFpMKftZ-PXAo",
        "active": True,
    },
    {
        "label": "Sheet 2 - UEFA Europa League",
        "competition": "UEFA Europa League",
        "playlist_url": "https://www.youtube.com/playlist?list=PLcEPBJHnBoso",
        "sheet_id": "1UZOSvDCDdBuZdOAs1DTRx-FmmBF8NrDFpMKftZ-PXAo",
        "active": True,
    },
    {
        "label": "Sheet 2 - UEFA Conference League",
        "competition": "UEFA Conference League",
        "playlist_url": "https://www.youtube.com/playlist?list=PLPOS3XXhuhsM",
        "sheet_id": "1UZOSvDCDdBuZdOAs1DTRx-FmmBF8NrDFpMKftZ-PXAo",
        "active": True,
    },
    # Sheet 3: 1VLr_rUijC01Gj6cjjwlZ4Llxilg2Mzlajqc2DRrKA0o
    {
        "label": "Sheet 3 - Premier League",
        "competition": "Premier League",
        "playlist_url": "https://www.youtube.com/playlist?list=PLNMvGVSAWqUE",
        "sheet_id": "1VLr_rUijC01Gj6cjjwlZ4Llxilg2Mzlajqc2DRrKA0o",
        "active": True,
    },
    {
        "label": "Sheet 3 - La Liga",
        "competition": "La Liga",
        "playlist_url": "https://www.youtube.com/playlist?list=PLRvvZjjrAhgk",
        "sheet_id": "1VLr_rUijC01Gj6cjjwlZ4Llxilg2Mzlajqc2DRrKA0o",
        "active": True,
    },
    {
        "label": "Sheet 3 - UEFA Champions League",
        "competition": "UEFA Champions League",
        "playlist_url": "https://www.youtube.com/playlist?list=PLPataS_aEHMs",
        "sheet_id": "1VLr_rUijC01Gj6cjjwlZ4Llxilg2Mzlajqc2DRrKA0o",
        "active": True,
    },
    {
        "label": "Sheet 3 - UEFA Europa League",
        "competition": "UEFA Europa League",
        "playlist_url": "https://www.youtube.com/playlist?list=PLVrEBAZh5m1k",
        "sheet_id": "1VLr_rUijC01Gj6cjjwlZ4Llxilg2Mzlajqc2DRrKA0o",
        "active": True,
    },
    {
        "label": "Sheet 3 - UEFA Conference League",
        "competition": "UEFA Conference League",
        "playlist_url": "https://www.youtube.com/playlist?list=PLFBCYGGqvZbY",
        "sheet_id": "1VLr_rUijC01Gj6cjjwlZ4Llxilg2Mzlajqc2DRrKA0o",
        "active": True,
    },
    # Sheet 4: 1q-RVpFK-9jdZ0brBA-D3V9yMQH_tP0hvebApouJZdd8
    {
        "label": "Sheet 4 - UEFA Champions League",
        "competition": "UEFA Champions League",
        "playlist_url": "https://www.youtube.com/playlist?list=PLR8HwsHbYfaI",
        "sheet_id": "1q-RVpFK-9jdZ0brBA-D3V9yMQH_tP0hvebApouJZdd8",
        "active": True,
    },
]

MAX_VIDEOS_PER_RUN = 25     # Total matches per run
MAX_VIDEOS_PER_SOURCE = 5   # Max matches per playlist per run so all leagues get turns
GEMINI_MODEL = "gemini-3.5-flash-lite"
CLIP_TAIL_SECONDS = 240  # Only analyze the last 4 minutes of each match when duration is known

PLAYER_TAB_NAME = "Individual Player Log"
TEAM_TAB_NAME = "Team Stat Log"


def get_gspread_client():
    creds_json = os.environ["GOOGLE_CREDENTIALS_JSON"]
    creds_dict = json.loads(creds_json)
    scopes = [
        "https://www.googleapis.com/auth/spreadsheets",
        "https://www.googleapis.com/auth/drive",
    ]
    creds = Credentials.from_service_account_info(creds_dict, scopes=scopes)
    return gspread.authorize(creds)


def get_or_create_processed_tab(spreadsheet):
    try:
        ws = spreadsheet.worksheet("Processed Videos")
    except gspread.WorksheetNotFound:
        ws = spreadsheet.add_worksheet(title="Processed Videos", rows=500, cols=4)
        ws.append_row(["Video ID", "Competition", "Title", "Processed At (UTC)"])
    return ws


def fetch_playlist_videos(playlist_url):
    """Fetches video IDs, titles, and durations from a YouTube playlist without downloading."""
    cmd = [
        "yt-dlp",
        "--no-warnings",
        "--ignore-errors",
        "--flat-playlist",
        "--dump-json",
        playlist_url,
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    videos = []
    for line in res.stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            data = json.loads(line)
            vid_id = data.get("id", "")
            if not vid_id:
                continue
            videos.append({
                "id": vid_id,
                "title": data.get("title", "Untitled"),
                "duration": data.get("duration"),
                "url": f"https://www.youtube.com/watch?v={vid_id}",
            })
        except json.JSONDecodeError:
            continue
    return videos

from unidecode import unidecode

TEAM_ALIASES = {
    # --- England ---
    "bournemouth": "AFC Bournemouth",
    "afc bournemouth": "AFC Bournemouth",
    "arsenal": "Arsenal",
    "arsenal fc": "Arsenal",
    "aston villa": "Aston Villa",
    "villa": "Aston Villa",
    "birmingham": "Birmingham City",
    "birmingham city": "Birmingham City",
    "brentford": "Brentford",
    "brentford fc": "Brentford",
    "brighton": "Brighton",
    "brighton & hove albion": "Brighton",
    "brighton and hove albion": "Brighton",
    "chelsea": "Chelsea",
    "chelsea fc": "Chelsea",
    "coventry": "Coventry City",
    "coventry city": "Coventry City",
    "crystal palace": "Crystal Palace",
    "palace": "Crystal Palace",
    "fulham": "Fulham",
    "fulham fc": "Fulham",
    "leeds": "Leeds United",
    "leeds utd": "Leeds United",
    "leeds united": "Leeds United",
    "leicester": "Leicester City",
    "leicester city": "Leicester City",
    "liverpool": "Liverpool",
    "liverpool fc": "Liverpool",
    "man city": "Manchester City",
    "manchester city": "Manchester City",
    "man utd": "Manchester United",
    "man united": "Manchester United",
    "manchester utd": "Manchester United",
    "manchester united": "Manchester United",
    "newcastle": "Newcastle United",
    "newcastle utd": "Newcastle United",
    "newcastle united": "Newcastle United",
    "n'm forest": "Nottingham Forest",
    "nott'm forest": "Nottingham Forest",
    "nottm forest": "Nottingham Forest",
    "nottingham forest": "Nottingham Forest",
    "southampton": "Southampton",
    "southampton fc": "Southampton",
    "spurs": "Tottenham",
    "tottenham": "Tottenham",
    "tottenham hotspur": "Tottenham",
    "west ham": "West Ham",
    "west ham utd": "West Ham",
    "west ham united": "West Ham",

    # --- Spain ---
    "athletic bilbao": "Athletic Club",
    "athletic club": "Athletic Club",
    "athletic club bilbao": "Athletic Club",
    "atletico madrid": "Atletico de Madrid",
    "atletico de madrid": "Atletico de Madrid",
    "atleti": "Atletico de Madrid",
    "osasuna": "CA Osasuna",
    "ca osasuna": "CA Osasuna",
    "celta": "Celta",
    "celta vigo": "Celta",
    "rc celta": "Celta",
    "rc celta de vigo": "Celta",
    "cordoba": "Cordoba CF",
    "cordoba cf": "Cordoba CF",
    "elche": "Elche CF",
    "elche cf": "Elche CF",
    "barcelona": "FC Barcelona",
    "fc barcelona": "FC Barcelona",
    "barca": "FC Barcelona",
    "getafe": "Getafe CF",
    "getafe cf": "Getafe CF",
    "girona": "Girona FC",
    "girona fc": "Girona FC",
    "levante": "Levante UD",
    "levante ud": "Levante UD",
    "deportivo": "RC Deportivo",
    "deportivo la coruna": "RC Deportivo",
    "deportivo de la coruna": "RC Deportivo",
    "rc deportivo": "RC Deportivo",
    "espanyol": "RCD Espanyol",
    "rcd espanyol": "RCD Espanyol",
    "mallorca": "RCD Mallorca",
    "rcd mallorca": "RCD Mallorca",
    "betis": "Real Betis",
    "real betis": "Real Betis",
    "real betis balompie": "Real Betis",
    "real madrid": "Real Madrid",
    "real madrid cf": "Real Madrid",
    "real sociedad": "Real Sociedad",
    "sevilla": "Sevilla FC",
    "sevilla fc": "Sevilla FC",
    "las palmas": "UD Las Palmas",
    "ud las palmas": "UD Las Palmas",
    "valencia": "Valencia CF",
    "valencia cf": "Valencia CF",
    "villarreal": "Villarreal CF",
    "villarreal cf": "Villarreal CF",

    # --- Germany ---
    "koln": "1. FC Koln",
    "fc koln": "1. FC Koln",
    "1. fc koln": "1. FC Koln",
    "cologne": "1. FC Koln",
    "fc cologne": "1. FC Koln",
    "bayern": "Bayern Munich",
    "bayern munich": "Bayern Munich",
    "fc bayern": "Bayern Munich",
    "fc bayern munich": "Bayern Munich",
    "bayern munchen": "Bayern Munich",
    "fc bayern munchen": "Bayern Munich",
    "baryern munich": "Bayern Munich",
    "leverkusen": "Bayer Leverkusen",
    "bayer leverkusen": "Bayer Leverkusen",
    "bayer 04 leverkusen": "Bayer Leverkusen",
    "dortmund": "Borussia Dortmund",
    "bvb": "Borussia Dortmund",
    "borussia dortmund": "Borussia Dortmund",
    "gladbach": "Borussia Monchengladbach",
    "monchengladbach": "Borussia Monchengladbach",
    "m'gladbach": "Borussia Monchengladbach",
    "borussia m'gladbach": "Borussia Monchengladbach",
    "borussia monchengladbach": "Borussia Monchengladbach",
    "frankfurt": "Eintracht Frankfurt",
    "eintracht frankfurt": "Eintracht Frankfurt",
    "eintract frankfurt": "Eintracht Frankfurt",
    "augsburg": "FC Augsburg",
    "fc augsburg": "FC Augsburg",
    "fc ausburg": "FC Augsburg",
    "hamburg": "Hamburger SV",
    "hsv": "Hamburger SV",
    "hamburger sv": "Hamburger SV",
    "mainz": "Mainz 05",
    "mainz 05": "Mainz 05",
    "1. fsv mainz 05": "Mainz 05",
    "fsv mainz 05": "Mainz 05",
    "leipzig": "RB Leipzig",
    "rb leipzig": "RB Leipzig",
    "freiburg": "SC Freiburg",
    "sc freiburg": "SC Freiburg",
    "paderborn": "SC Paderborn",
    "sc paderborn": "SC Paderborn",
    "sc paderborn 07": "SC Paderborn",
    "schalke": "Schalke 04",
    "schalke 04": "Schalke 04",
    "fc schalke 04": "Schalke 04",
    "elversberg": "SV Elversberg",
    "sv elversberg": "SV Elversberg",
    "hoffenheim": "TSG Hoffenheim",
    "tsg hoffenheim": "TSG Hoffenheim",
    "tsg 1899 hoffenheim": "TSG Hoffenheim",
    "union berlin": "Union Berlin",
    "1. fc union berlin": "Union Berlin",
    "fc union berlin": "Union Berlin",
    "stuttgart": "VfB Stuttgart",
    "vfb stuttgart": "VfB Stuttgart",
    "werder bremen": "Werder Bremen",
    "sv werder bremen": "Werder Bremen",
    "bremen": "Werder Bremen",
}


def normalize_team(name: str) -> str:
    if not name:
        return ""
    key = unidecode(name).strip().lower()
    return TEAM_ALIASES.get(key, unidecode(name).strip())

def extract_stats_with_gemini(client, video_url, duration, title, competition):
    prompt = f"""
You are extracting detailed post-match soccer video game stats from the end of this YouTube match video.
Video Title: "{title}"
Competition: "{competition}"

Focus strictly on the post-match summary screens at the end of the video (Match Facts / Team Stats AND Player Performance screens).
Return ONLY a valid JSON object matching this exact schema:

{{
  "team_stats": [
    {{
      "team": "Team Name",
      "opponent": "Opponent Team Name",
      "possession": 54,
      "ball_recovery_time_seconds": 12.4,
      "shots": 14,
      "expected_goals": 2.1,
      "expected_goals_against": 1.3,
      "passes": 148,
      "penalty_kicks": 0,
      "avg_team_distance_covered_km": 9.8,
      "avg_team_distance_sprinted_km": 1.4
    }}
  ],
  "player_stats": [
    {{
      "player_name": "Full Name",
      "team": "Team Name",
      "opponent": "Opponent Team Name",
      "match_rating": 7.5,
      "minutes_played": 90,
      "shots": 3,
      "goals": 1,
      "shot_accuracy_pct": 67,
      "passes": 32,
      "assists": 0,
      "pass_accuracy_pct": 88,
      "dribbles": 5,
      "dribble_success_rate_pct": 80,
      "tackles": 2,
      "tackle_success_rate_pct": 50,
      "offsides": 0,
      "fouls_committed": 1,
      "possession_won": 4,
      "possession_lost": 6,
      "distance_covered_km": 10.2,
      "distance_sprinted_km": 1.6,
      "saves": 0,
      "yellow_cards": 0,
      "red_cards": 0
    }}
  ]
}}

Rules:
- Remove accents/diacritics from player and team names (e.g., "Martin Odegaard", "Atletico Madrid").
- "team_stats" should contain 2 entries: one for each side in the match. Set "expected_goals_against" to the opponent's expected goals if visible.
- For any numeric stat NOT visible anywhere in the post-match screens, return null (do NOT guess or invent numbers).
- Strip "%" or "km" units from numeric values (e.g., return 88 instead of "88%", and 10.2 instead of "10.2 km").
- Combine stats for the same player if they appear across multiple screens rather than creating duplicate player entries.
"""

    video_meta = None
    if duration and float(duration) > CLIP_TAIL_SECONDS:
        start_sec = int(float(duration)) - CLIP_TAIL_SECONDS
        end_sec = int(float(duration))
        video_meta = types.VideoMetadata(
            start_offset=f"{start_sec}s",
            end_offset=f"{end_sec}s",
        )

    video_part = types.Part(
        file_data=types.FileData(
            file_uri=video_url,
            mime_type="video/mp4",
        ),
        video_metadata=video_meta,
    )

    last_err = None
    for attempt in range(1, 5):
        try:
            response = client.models.generate_content(
                model=GEMINI_MODEL,
                contents=[video_part, types.Part.from_text(text=prompt)],
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    temperature=0.1,
                ),
            )
            data = json.loads(response.text)
            if isinstance(data, list):
                data = data[0] if data else {}
            if not isinstance(data, dict):
                return {}
            return data
        except Exception as exc:
            last_err = exc
            wait_sec = 15 * (2 ** (attempt - 1))  # 15s, 30s, 60s, 120s
            print(f"    Attempt {attempt}/4 failed ({exc}). Retrying in {wait_sec}s...")
            time.sleep(wait_sec)

    raise RuntimeError(f"Gemini failed after 4 attempts: {last_err}")


def clean_str(val):
    return unidecode(str(val or "")).strip()


def clean_num(val):
    if val is None or val == "":
        return ""
    return val


def append_player_log(ws, players, competition):
    if not players or not isinstance(players, list):
        return
    rows = []
    for p in players:
        if not isinstance(p, dict):
            continue
        rows.append([
            clean_str(p.get("player_name")),
            clean_str(p.get("team")),
            competition,
            clean_str(p.get("opponent")),
            clean_num(p.get("match_rating")),
            clean_num(p.get("minutes_played")),
            clean_num(p.get("shots")),
            clean_num(p.get("goals")),
            clean_num(p.get("shot_accuracy_pct")),
            clean_num(p.get("passes")),
            clean_num(p.get("assists")),
            clean_num(p.get("pass_accuracy_pct")),
            clean_num(p.get("dribbles")),
            clean_num(p.get("dribble_success_rate_pct")),
            clean_num(p.get("tackles")),
            clean_num(p.get("tackle_success_rate_pct")),
            clean_num(p.get("offsides")),
            clean_num(p.get("fouls_committed")),
            clean_num(p.get("possession_won")),
            clean_num(p.get("possession_lost")),
            clean_num(p.get("distance_covered_km")),
            clean_num(p.get("distance_sprinted_km")),
            clean_num(p.get("saves")),
            clean_num(p.get("yellow_cards")),
            clean_num(p.get("red_cards")),
        ])
    if rows:
        ws.append_rows(rows, value_input_option="USER_ENTERED")


def append_team_log(ws, teams, competition):
    if not teams or not isinstance(teams, list):
        return

    # Build a lookup of each team's xG so we can populate Expected Goals Against if omitted
    xg_by_team = {}
    for t in teams:
        if isinstance(t, dict):
            t_name = clean_str(t.get("team")).lower()
            xg_val = t.get("expected_goals")
            if t_name and xg_val is not None and xg_val != "":
                xg_by_team[t_name] = xg_val

    rows = []
    for t in teams:
        if not isinstance(t, dict):
            continue
        opp_key = clean_str(t.get("opponent")).lower()
        xga_val = t.get("expected_goals_against")
        if (xga_val is None or xga_val == "") and opp_key in xg_by_team:
            xga_val = xg_by_team[opp_key]

        rows.append([
            clean_str(t.get("team")),
            clean_str(t.get("opponent")),
            competition,
            clean_num(t.get("possession")),
            clean_num(t.get("ball_recovery_time_seconds")),
            clean_num(t.get("shots")),
            clean_num(t.get("expected_goals")),
            clean_num(xga_val),
            clean_num(t.get("passes")),
            clean_num(t.get("penalty_kicks")),
            clean_num(t.get("avg_team_distance_covered_km")),
            clean_num(t.get("avg_team_distance_sprinted_km")),
        ])
    if rows:
        ws.append_rows(rows, value_input_option="USER_ENTERED")


def main():
    gc = get_gspread_client()
    gemini_client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])

    sheet_cache = {}
    processed_this_run = 0

    for source in SOURCES:
        if not source.get("active", True):
            continue
        if processed_this_run >= MAX_VIDEOS_PER_RUN:
            break

        label = source["label"]
        competition = source["competition"]
        playlist_url = source["playlist_url"]
        sheet_id = source["sheet_id"]

        if sheet_id not in sheet_cache:
            ss = gc.open_by_key(sheet_id)
            processed_ws = get_or_create_processed_tab(ss)
            sheet_cache[sheet_id] = {
                "player_ws": ss.worksheet(PLAYER_TAB_NAME),
                "team_ws": ss.worksheet(TEAM_TAB_NAME),
                "processed_ws": processed_ws,
                "processed_ids": set(processed_ws.col_values(1)[1:]),
            }

        target = sheet_cache[sheet_id]
        videos = fetch_playlist_videos(playlist_url)
        print(f"[{label}] Found {len(videos)} videos in playlist.")

        processed_this_source = 0
        for video in videos:
            if processed_this_run >= MAX_VIDEOS_PER_RUN:
                print(
                    f"Reached cap of {MAX_VIDEOS_PER_RUN} videos for this run. "
                    "Remaining videos will process next run."
                )
                break
            if processed_this_source >= MAX_VIDEOS_PER_SOURCE:
                print(
                    f"  Reached per-playlist cap ({MAX_VIDEOS_PER_SOURCE}) for {label}, "
                    "moving to next playlist."
                )
                break

            video_id = video["id"]
            title = video["title"]
            duration = video["duration"]
            video_url = video["url"]

            if video_id in target["processed_ids"]:
                continue

            print(f"Processing [{label}] {title} ({video_id})...")
            try:
                stats = extract_stats_with_gemini(
                    gemini_client, video_url, duration, title, competition
                )
                players = stats.get("player_stats", []) if isinstance(stats, dict) else []
                teams = stats.get("team_stats", []) if isinstance(stats, dict) else []

                if not players and not teams:
                    print(f"  WARNING: Gemini returned empty stats for {title}, skipping.")
                    continue

                append_player_log(target["player_ws"], players, competition)
                append_team_log(target["team_ws"], teams, competition)

                now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
                target["processed_ws"].append_row([video_id, competition, title, now_utc])
                target["processed_ids"].add(video_id)
                processed_this_run += 1
                processed_this_source += 1
                print(f"  Done! Added {len(players)} players and {len(teams)} team rows.")

                time.sleep(4)

            except Exception as exc:
                print(f"  ERROR processing {title}: {exc}")


if __name__ == "__main__":
    main()
