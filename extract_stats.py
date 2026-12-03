import glob
import json
import os
import shutil
import subprocess
import tempfile
from datetime import datetime, timezone

import gspread
from google import genai
from google.genai import types
from google.oauth2.service_account import Credentials
from PIL import Image, ImageChops, ImageStat
from unidecode import unidecode

# --- CONFIGURATION ---
PLAYLISTS = {
    "Premier League": "https://www.youtube.com/playlist?list=PLKfiOy8tEK8M",
    "La Liga": "https://www.youtube.com/playlist?list=PLcOLUPfqT1cE",
}

MAX_VIDEOS_PER_RUN = 10  # Caps each run to avoid Gemini API rate limits while catching up

GEMINI_MODEL = "gemini-2.5-flash"
CLIP_TAIL_SECONDS = 240  # Last 4 minutes of each video
FRAME_INTERVAL_SECONDS = 2  # 1 frame every 2 seconds
MAX_FRAMES_TO_SEND = 45  # Cap unique frames sent to Gemini per video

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
        ws.append_row(["Video ID", "League", "Title", "Processed At (UTC)"])
    return ws


def fetch_playlist_videos(playlist_url):
    """Fetches all video IDs and titles from a YouTube playlist."""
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
                "url": f"https://www.youtube.com/watch?v={vid_id}",
            })
        except json.JSONDecodeError:
            continue
    return videos


def download_tail_and_extract_frames(video_url, work_dir):
    cookies_args = []
    cookies_text = os.environ.get("YOUTUBE_COOKIES", "").strip()
    if cookies_text:
        cookies_path = os.path.join(work_dir, "cookies.txt")
        with open(cookies_path, "w", encoding="utf-8") as f:
            f.write(cookies_text)
        cookies_args = ["--cookies", cookies_path]

    dur_cmd = ["yt-dlp", "--no-warnings", *cookies_args, "--print", "duration", video_url]
    dur_res = subprocess.run(dur_cmd, capture_output=True, text=True)
    if dur_res.returncode != 0:
        raise RuntimeError(dur_res.stderr.strip() or "yt-dlp failed to get duration")

    duration = int(float(dur_res.stdout.strip()))
    start_sec = max(0, duration - CLIP_TAIL_SECONDS)

    clip_path = os.path.join(work_dir, "clip.mp4")
    dl_cmd = [
        "yt-dlp",
        "--no-warnings",
        *cookies_args,
        "--download-sections", f"*{start_sec}-inf",
        "-f", "bestvideo[height<=720][ext=mp4]/best[height<=720]",
        "-o", clip_path,
        video_url,
    ]
    dl_res = subprocess.run(dl_cmd, capture_output=True, text=True)
    if dl_res.returncode != 0:
        raise RuntimeError(dl_res.stderr.strip() or "yt-dlp failed to download clip")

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
        rows.append([
            clean_str(p.get("player_name")),
            clean_str(p.get("team")),
            league,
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
    ws.append_rows(rows, value_input_option="USER_ENTERED")


def append_team_log(ws, teams):
    if not teams:
        return
    rows = []
    for t in teams:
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

    processed_this_run = 0

    for league, playlist_url in PLAYLISTS.items():
        if processed_this_run >= MAX_VIDEOS_PER_RUN:
            break

        videos = fetch_playlist_videos(playlist_url)
        print(f"Found {len(videos)} videos in {league} playlist.")

        for video in videos:
            if processed_this_run >= MAX_VIDEOS_PER_RUN:
                print(f"Reached cap of {MAX_VIDEOS_PER_RUN} videos for this run. Remaining videos will process next run.")
                break

            video_id = video["id"]
            title = video["title"]
            video_url = video["url"]

            if video_id in processed_ids:
                print(f"Already processed ({league}): {title}")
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
                processed_this_run += 1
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
