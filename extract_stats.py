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

PL_TEAMS = {
    "arsenal", "aston villa", "birmingham city", "bournemouth", "brentford",
    "brighton", "chelsea", "coventry city", "crystal palace", "fulham",
    "leeds united", "leicester city", "liverpool", "manchester city",
    "manchester united", "newcastle united", "nottingham forest",
    "southampton", "tottenham", "west ham"
}

LALIGA_TEAMS = {
    "athletic club", "athletic bilbao", "atletico madrid", "barcelona",
    "celta vigo", "cordoba", "deportivo", "elche", "espanyol", "getafe",
    "girona", "las palmas", "levante", "mallorca", "osasuna", "real betis",
    "real madrid", "real sociedad", "sevilla", "valencia", "villarreal"
}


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
    if "#shorts" in text or "shorts" in text:
        return None
    if "premier league" in text:
        return "PL"
    if "la liga" in text or "laliga" in text:
        return "LALIGA"

    # Fallback: match against team names in the title
    title_clean = unidecode(title).lower()
    if any(team in title_clean for team in PL_TEAMS):
        return "PL"
    if any(team in title_clean for team in LALIGA_TEAMS):
        return "LALIGA"
    return None


def parse_matchday(title, summary):
    match = re.search(r"\b(MD\s*\d+)\b", f"{title} {summary}", re.IGNORECASE)
    return match.group(1).upper() if match else ""


def download_tail_and_extract_frames(video_url, work_dir):
    # 1. Get video duration
    dur_cmd = ["yt-dlp", "--no-warnings", "--print", "duration", video_url]
