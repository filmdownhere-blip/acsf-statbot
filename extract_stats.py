import glob
import json
import os
import re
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
CLIP_TAIL_SECONDS = 180  # Only download the last 3 minutes of each video
FRAME_INTERVAL_SECONDS = 3  # Extract 1 frame every 3 seconds
MAX_FRAMES_TO_SEND = 25  # Cap unique frames sent to Gemini per video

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
        ws = spreadsheet.add_worksheet(title="Processed Videos", rows=500, cols=3)
        ws.append_row(["Video ID", "Title", "Processed At (UTC)"])
    return ws


def detect_league(title, summary):
    text = unidecode(f"{title} {summary}").lower()

    # 1. Immediately block cups, European competitions, MLS, and Shorts
    if any(keyword in text for keyword in EXCLUDED_COMPETITIONS):
        return None

    # 2. Only accept videos that explicitly mention Premier League or La Liga
    if "premier league" in text:
        return "PL"
    if "la liga" in text or "laliga" in text:
        return "LALIGA"

    return None


def parse_matchday(title, summary):
    match = re.search(r"\b(MD\s*\d+)\b", f"{title} {summary}", re.IGNORECASE)
    return match.group(1).upper() if match else ""


def download_tail_and_extract_frames(video_url, work_dir):
    # 1. Get video duration
    dur_cmd = ["yt-dlp", "--no-warnings", "--print", "duration", video_url]
    dur_res = subprocess.run(dur_cmd, capture_output=True, text=True, check=True)
    duration = int(float(dur_res.stdout.strip()))
    start_sec = max(0, duration - CLIP_TAIL_SECONDS)

    # 2. Download only the last 3 minutes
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

    # 3. Extract frames with ffmpeg
    frame_pattern = os.path.join(work_dir, "frame_%03d.jpg")
    ff_cmd = [
        "ffmpeg", "-loglevel", "error",
        "-i", clip_path,
        "-vf", f"fps=1/{FRAME_INTERVAL_SECONDS}",
        frame_pattern,
    ]
    subprocess.run(ff_cmd, check=True)

    # 4. Keep only visually distinct frames (avoids sending duplicate static screens)
    frame_files = sorted(glob.glob(os.path.join(work_dir, "frame_*.jpg")))
    unique_images = []
    prev_thumb = None

    for path in frame_files:
        img = Image.open(path).convert("RGB")
        thumb = img.resize((64, 36)).convert("L")
        if prev_thumb is not None:
            diff = ImageChops.difference(thumb, prev_thumb)
            mean_diff = ImageStat.Stat(diff).mean[0]
            if mean_diff < 2.5:  # Almost identical frame; skip
                continue
        prev_thumb = thumb
        unique_images.append(img)
        if len(unique_images) >= MAX_FRAMES_TO_SEND:
            break

    return unique_images


def extract_stats_with_gemini(client, images, title):
    prompt = f"""
You are extracting post-match soccer video game stats from screenshots at the end of a YouTube match video titled: "{title}".

Inspect all provided screenshots carefully (Match Facts, Player Ratings, Goalscorers, Assists, Yellow/Red Cards).
Return ONLY a valid JSON object matching this exact schema:

{{
  "home_team": "string",
  "away_team": "string",
  "home_score": 0,
  "away_score": 0,
  "goals": [{{"player": "Full Name", "team": "Team Name", "count": 1}}],
  "assists": [{{"player": "Full Name", "team": "Team Name", "count": 1}}],
  "yellow_cards": [{{"player": "Full Name", "team": "Team Name", "count": 1}}],
  "red_cards": [{{"player": "Full Name", "team": "Team Name", "count": 1}}],
  "ratings": [
    {{"player": "Full Name", "position": "ST", "rating": 7.5, "team": "Team Name"}}
  ]
}}

Rules:
- Remove accents/diacritics from player and team names (e.g., "Martin Odegaard", "Atletico Madrid").
- Only include players who actually appeared in the match stats screens.
- If a stat category has no events, return an empty list [].
- Ensure every player in "ratings" has a numeric rating (e.g., 7.2) and standard position (GK, CB, LB, RB, CDM, CM, CAM, LM, RM, LW, RW, ST).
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


def clean_name(name):
    return unidecode(str(name or "")).strip()


def upsert_cumulative_tab(ws, entries):
    """Increments Player Name / Count / Team rows and keeps the tab sorted A-Z."""
    if not entries:
        return

    all_rows = ws.get_all_values()
    header = all_rows[0] if all_rows else ["Player Name", "Count", "Team"]
    data_rows = all_rows[1:] if len(all_rows) > 1 else []

    table = {}
    for row in data_rows:
        if len(row) < 2 or not row[0].strip():
            continue
        p_name = clean_name(row[0])
        try:
            count = int(float(row[1]))
        except ValueError:
            count = 0
        team = clean_name(row[2]) if len(row) > 2 else ""
        table[p_name.lower()] = [p_name, count, team]

    for item in entries:
        p_name = clean_name(item.get("player"))
        team = clean_name(item.get("team"))
        add_count = int(item.get("count", 1))
        if not p_name or add_count <= 0:
            continue
        key = p_name.lower()
        if key in table:
            table[key][1] += add_count
            if team:
                table[key][2] = team
        else:
            table[key] = [p_name, add_count, team]

    sorted_rows = sorted(table.values(), key=lambda r: r[0].lower())
    ws.clear()
    ws.update("A1", [header] + sorted_rows, value_input_option="USER_ENTERED")


def append_ratings_log(ws, ratings, matchday):
    if not ratings:
        return
    rows_to_add = []
    for idx, r in enumerate(ratings):
        row = [
            clean_name(r.get("player")),
            clean_name(r.get("position")).upper(),
            r.get("rating", ""),
            clean_name(r.get("team")),
        ]
        if idx == 0 and matchday:
            row.append(matchday)
        rows_to_add.append(row)
    ws.append_rows(rows_to_add, value_input_option="USER_ENTERED")


def derive_clean_sheets(stats):
    cs_entries = []
    home_team = clean_name(stats.get("home_team"))
    away_team = clean_name(stats.get("away_team"))
    home_score = stats.get("home_score")
    away_score = stats.get("away_score")
    ratings = stats.get("ratings", [])

    def find_gk(target_team):
        for r in ratings:
            if clean_name(r.get("position")).upper() == "GK":
                if clean_name(r.get("team")).lower() == target_team.lower():
                    return clean_name(r.get("player"))
        return None

    if away_score == 0 and home_team:
        gk = find_gk(home_team)
        if gk:
            cs_entries.append({"player": gk, "team": home_team, "count": 1})

    if home_score == 0 and away_team:
        gk = find_gk(away_team)
        if gk:
            cs_entries.append({"player": gk, "team": away_team, "count": 1})

    return cs_entries


def main():
    gc = get_gspread_client()
    gemini_client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])

    sheets = {
        "PL": gc.open_by_key(os.environ["PL_SHEET_ID"]),
        "LALIGA": gc.open_by_key(os.environ["LALIGA_SHEET_ID"]),
    }

    processed_tabs = {k: get_or_create_processed_tab(s) for k, s in sheets.items()}
    processed_ids = {
        k: set(tab.col_values(1)[1:]) for k, tab in processed_tabs.items()
    }

    feed = feedparser.parse(RSS_URL)
    print(f"Found {len(feed.entries)} recent videos in RSS feed.")

    for entry in reversed(feed.entries):
        # Skip anything uploaded before the 2026-27 season started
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

        if video_id in processed_ids[league]:
            print(f"Already processed ({league}): {title}")
            continue

        print(f"Processing [{league}] {title} ({video_id})...")
        work_dir = tempfile.mkdtemp(prefix="asf_")
        try:
            images = download_tail_and_extract_frames(video_url, work_dir)
            if not images:
                print(f"  No frames extracted for {title}, skipping.")
                continue

            stats = extract_stats_with_gemini(gemini_client, images, title)
            ss = sheets[league]
            matchday = parse_matchday(title, summary)

            upsert_cumulative_tab(ss.worksheet("Goals"), stats.get("goals", []))
            upsert_cumulative_tab(ss.worksheet("Assists"), stats.get("assists", []))
            upsert_cumulative_tab(ss.worksheet("YC"), stats.get("yellow_cards", []))
            upsert_cumulative_tab(ss.worksheet("RC"), stats.get("red_cards", []))
            upsert_cumulative_tab(ss.worksheet("CS"), derive_clean_sheets(stats))
            append_ratings_log(ss.worksheet("Ratings Log"), stats.get("ratings", []), matchday)

            now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
            processed_tabs[league].append_row([video_id, title, now_utc])
            processed_ids[league].add(video_id)
            print(f"  Successfully updated {league} spreadsheet for: {title}")

        except Exception as exc:
            print(f"  ERROR processing {title}: {exc}")
        finally:
            shutil.rmtree(work_dir, ignore_errors=True)


if __name__ == "__main__":
    main()
