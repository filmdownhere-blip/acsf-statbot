import glob
import json
import os
import shutil
import subprocess
import tempfile
from datetime import datetime, timezone

import feedparser
import gspread
from google import genai
from google.genai import types
from google.oauth2.service_account import Credentials
from PIL import Image, ImageChops, ImageStat
from unidecode import unidecode

# --- CONFIGURATION ---
CHANNEL_ID = "UCCjgQDXRfWW_FWuyPX6GmSw"  # @ArmchairSoccerFederation
RSS_URL = f"https://www.youtube.com/feeds/videos.xml?channel_id={CHANNEL_ID}"
GEMINI_MODEL = "gemini-2.5-flash"

# Extended tail + faster sampling to catch scrolling Player Performance screens
CLIP_TAIL_SECONDS = 240  # Last 4 minutes of each video
FRAME_INTERVAL_SECONDS = 2  # 1 frame every 2 seconds
MAX_FRAMES_TO_SEND = 45  # Cap unique frames sent to Gemini per video

PLAYER_TAB_NAME = "Individual Player Log"
TEAM_TAB_NAME = "Team Stat Log"

# Adjust this date to whenever the 2026-27 season started on the channel
SEASON_START_DATE = datetime(2026, 8, 1, tzinfo=timezone.utc)

EXCLUDED_COMPETITIONS = [
    "ucl", "champions league",
    "uel", "europa league",
    "uecl", "conference league",
    "fa cup", "carabao", "efl cup", "league cup",
    "copa del rey", "supercopa", "super cup", "community shield",
    "mls", "friendly", "pre-season", "preseason", "#shorts", "shorts"
]

PL_TEAMS = [
    "arsenal", "aston villa", "birmingham", "bournemouth", "brentford",
    "brighton", "chelsea", "coventry", "crystal palace", "fulham",
    "leeds", "leicester", "liverpool", "manchester city", "man city",
    "manchester united", "man united", "man utd", "newcastle",
    "nottingham forest", "southampton", "tottenham", "spurs", "west ham"
]

LALIGA_TEAMS = [
    "athletic club", "athletic bilbao", "atletico madrid", "atletico",
    "barcelona", "barca", "celta vigo", "celta", "cordoba", "deportivo",
    "elche", "espanyol", "getafe", "girona", "las palmas", "levante",
    "mallorca", "osasuna", "real betis", "betis", "real madrid",
    "real sociedad", "sevilla", "valencia", "villarreal"
]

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
        ws.append_row(["Video ID", "League", "Title", "Processed At (UTC)"])
    return ws


def detect_league(title, summary):
    text = unidecode(f"{title} {summary}").lower()

    # 1. Block cups, European competitions, MLS, and Shorts first
    if any(keyword in text for keyword in EXCLUDED_COMPETITIONS):
        return None

    # 2. Check explicit league names and common abbreviations
    if any(tag in text for tag in ["premier league", "epl", " pl "]):
        return "Premier League"
    if any(tag in text for tag in ["la liga", "laliga"]):
        return "La Liga"

    # 3. Safe fallback: match if 2+ clubs from the same league appear in the title
    title_clean = unidecode(title).lower()
    pl_matches = sum(1 for team in PL_TEAMS if team in title_clean)
    if pl_matches >= 2:
        return "Premier League"

    laliga_matches = sum(1 for team in LALIGA_TEAMS if team in title_clean)
    if laliga_matches >= 2:
        return "La Liga"

    return None


def download_tail_and_extract_frames(video_url, work_dir):
    dur_cmd = ["yt-dlp", "--no-warnings", "--print", "duration", video_url]
    dur_res = subprocess.run(dur_cmd, capture_output=True, text=True, check=True)
    duration = int(float(dur_res.stdout.strip()))
    start_sec = max(0, duration - CLIP_TAIL_SECONDS)

    clip_path = os.path.join(work_dir, "clip.mp4")
    dl_cmd = [
        "yt-dlp",
        "--no-warnings",
        "--download-sections", f"*{start_sec}-inf",
        "-f", "bestvideo[height<=720][ext=mp4]/best[height<=720]",
        "-o", clip_path,
        video_url,
    ]
    subprocess.run(dl_cmd, check=True)

    frame_pattern = os.path.join(work_dir, "frame_%03d.jpg")
    ff_cmd = [
        "ffmpeg", "-loglevel", "error",
        "-i", clip_path,
        "-vf", f"fps=1/{FRAME_INTERVAL_SECONDS}",
        frame_pattern,
    ]
    subprocess.run(ff_cmd, check=True)

    frame_files = sorted(glob.glob(os.path.join(work_dir, "frame_*.jpg")))
    unique_images = []
    prev_thumb = None

    for path in frame_files:
        img = Image.open(path).convert("RGB")
        thumb = img.resize((64, 36)).convert("L")
        if prev_thumb is not None:
            diff = ImageChops.difference(thumb, prev_thumb)
            mean_diff = ImageStat.Stat(diff).mean[0]
            if mean_diff < 2.0:
                continue
        prev_thumb = thumb
        unique_images.append(img)
        if len(unique_images) >= MAX_FRAMES_TO_SEND:
            break

    return unique_images


def extract_stats_with_gemini(client, images, title, league):
    prompt = f"""
You are extracting detailed post-match soccer video game stats from screenshots at the end of a YouTube match video.
Video Title: "{title}"
League: "{league}"

Inspect all provided screenshots carefully (Match Facts / Team Stats AND Player Performance screens).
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
- "team_stats" should contain 2 entries: one for the home team (with away team as opponent) and one for the away team (with home team as opponent).
- For any numeric stat NOT visible anywhere in the screenshots, return null (do NOT guess or invent numbers).
- Strip "%" or "km" units from numeric values (e.g., return 88 instead of "88%", and 10.2 instead of "10.2 km").
- Combine stats for the same player if they appear across multiple screenshots rather than creating duplicate player entries.
"""
    contents = [prompt] + images
    response = client.models.generate_content(
        model=GEMINI_MODEL,
        contents=contents,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            temperature=0.1,
        ),
    )
    return json.loads(response.text)


def clean_str(val):
    return unidecode(str(val or "")).strip()


def clean_num(val):
    if val is None or val == "":
        return ""
    return val


def append_player_log(ws, players, league):
    if not players:
        return
    rows = []
    for p in players:
        # Exact column order for "Individual Player Log" (24 columns)
        rows.append([
            clean_str(p.get("player_name")),
            clean_str(p.get("team")),
            league,
            clean_str(p.get("opponent")),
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
    ws.append_rows(rows, value_input_option="USER_ENTERED")


def append_team_log(ws, teams):
    if not teams:
        return
    rows = []
    for t in teams:
        # Exact column order for "Team Stat Log" (10 columns)
        rows.append([
            clean_str(t.get("team")),
            clean_str(t.get("opponent")),
            clean_num(t.get("possession")),
            clean_num(t.get("ball_recovery_time_seconds")),
            clean_num(t.get("shots")),
            clean_num(t.get("expected_goals")),
            clean_num(t.get("passes")),
            clean_num(t.get("penalty_kicks")),
            clean_num(t.get("avg_team_distance_covered_km")),
            clean_num(t.get("avg_team_distance_sprinted_km")),
        ])
    ws.append_rows(rows, value_input_option="USER_ENTERED")


def main():
    gc = get_gspread_client()
    gemini_client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])

    spreadsheet = gc.open_by_key(os.environ["MASTER_SHEET_ID"])
    player_ws = spreadsheet.worksheet(PLAYER_TAB_NAME)
    team_ws = spreadsheet.worksheet(TEAM_TAB_NAME)
    processed_ws = get_or_create_processed_tab(spreadsheet)
    processed_ids = set(processed_ws.col_values(1)[1:])

    feed = feedparser.parse(RSS_URL)
    print(f"Found {len(feed.entries)} recent videos in RSS feed.")

    for entry in reversed(feed.entries):
        if hasattr(entry, "published_parsed") and entry.published_parsed:
            published_dt = datetime(*entry.published_parsed[:6], tzinfo=timezone.utc)
            if published_dt < SEASON_START_DATE:
                print(f"Skipping pre-26/27 video: {entry.title}")
                continue

        video_id = entry.yt_videoid
        title = entry.title
        summary = getattr(entry, "summary", "")
        video_url = entry.link

        league = detect_league(title, summary)
        if not league:
            print(f"Skipping non-PL/La Liga video: {title}")
            continue

        if video_id in processed_ids:
            print(f"Already processed: {title}")
            continue

        print(f"Processing [{league}] {title} ({video_id})...")
        work_dir = tempfile.mkdtemp(prefix="asf_")
        try:
            images = download_tail_and_extract_frames(video_url, work_dir)
            if not images:
                print(f"  No frames extracted for {title}, skipping.")
                continue

            stats = extract_stats_with_gemini(gemini_client, images, title, league)
            append_player_log(player_ws, stats.get("player_stats", []), league)
            append_team_log(team_ws, stats.get("team_stats", []))

            now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
            processed_ws.append_row([video_id, league, title, now_utc])
            processed_ids.add(video_id)
            print(
                f"  Done! Added {len(stats.get('player_stats', []))} players "
                f"and {len(stats.get('team_stats', []))} team rows."
            )

        except Exception as exc:
            print(f"  ERROR processing {title}: {exc}")
        finally:
            shutil.rmtree(work_dir, ignore_errors=True)


if __name__ == "__main__":
    main()
