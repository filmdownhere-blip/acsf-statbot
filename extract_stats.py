import glob
import json
import os
import re
import subprocess
import time
from difflib import get_close_matches

import gspread
import yt_dlp
from google import genai
from google.genai import types
from google.oauth2.service_account import Credentials
from pydantic import BaseModel
from unidecode import unidecode

# ==============================================================================
# 1. CONFIGURATION & SOURCES
# ==============================================================================
ROSTER_DB_ID = "1ROrjdF3MCoOifuzHcdYro_heeiDpVH50ocQPyh0aNPg"
PLAYER_NAME_COL = 1  # Column A in Roster Database

MAX_VIDEOS_PER_PLAYLIST = 5
MAX_VIDEOS_PER_RUN = 15

SOURCES = [
    # --------------------------------------------------------------------------
    # Sheet 1: 14oYJVnkb_r_PKOF4VC9XJ5wWF2VN7n4bwJttkWVY_pQ (2026-27)
    # --------------------------------------------------------------------------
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
    {
        "label": "26/27 Carabao Cup",
        "competition": "Carabao Cup",
        "playlist_url": "https://www.youtube.com/playlist?list=PLbGdOANB4wY8",
        "sheet_id": "14oYJVnkb_r_PKOF4VC9XJ5wWF2VN7n4bwJttkWVY_pQ",
        "active": True,
    },

    # --------------------------------------------------------------------------
    # Sheet 2: 1UZOSvDCDdBuZdOAs1DTRx-FmmBF8NrDFpMKftZ-PXAo (2025-26)
    # --------------------------------------------------------------------------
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
    {
        "label": "25/26 Carabao Cup",
        "competition": "Carabao Cup",
        "playlist_url": "https://www.youtube.com/playlist?list=PLCzgyy0UakXM",
        "sheet_id": "1UZOSvDCDdBuZdOAs1DTRx-FmmBF8NrDFpMKftZ-PXAo",
        "active": True,
    },
    {
        "label": "25/26 FA Cup",
        "competition": "FA Cup",
        "playlist_url": "https://www.youtube.com/playlist?list=PLK9bVSQf1e1U",
        "sheet_id": "1UZOSvDCDdBuZdOAs1DTRx-FmmBF8NrDFpMKftZ-PXAo",
        "active": True,
    },
    {
        "label": "25/26 Copa del Rey",
        "competition": "Copa del Rey",
        "playlist_url": "https://www.youtube.com/playlist?list=PLT17jV0Emcf8",
        "sheet_id": "1UZOSvDCDdBuZdOAs1DTRx-FmmBF8NrDFpMKftZ-PXAo",
        "active": True,
    },

    # --------------------------------------------------------------------------
    # Sheet 3: 1VLr_rUijC01Gj6cjjwlZ4Llxilg2Mzlajqc2DRrKA0o (2024-25)
    # --------------------------------------------------------------------------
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
    {
        "label": "24/25 Carabao Cup",
        "competition": "Carabao Cup",
        "playlist_url": "https://www.youtube.com/playlist?list=PLHRH7-ihVmBs",
        "sheet_id": "1VLr_rUijC01Gj6cjjwlZ4Llxilg2Mzlajqc2DRrKA0o",
        "active": True,
    },
    {
        "label": "24/25 FA Cup",
        "competition": "FA Cup",
        "playlist_url": "https://www.youtube.com/playlist?list=PLC_ZWbIAusUQ",
        "sheet_id": "1VLr_rUijC01Gj6cjjwlZ4Llxilg2Mzlajqc2DRrKA0o",
        "active": True,
    },
    {
        "label": "24/25 Copa del Rey",
        "competition": "Copa del Rey",
        "playlist_url": "https://www.youtube.com/playlist?list=PLVfXobZoQd0c",
        "sheet_id": "1VLr_rUijC01Gj6cjjwlZ4Llxilg2Mzlajqc2DRrKA0o",
        "active": True,
    },

    # --------------------------------------------------------------------------
    # Sheet 4: 1q-RVpFK-9jdZ0brBA-D3V9yMQH_tP0hvebApouJZdd8 (2023-24)
    # --------------------------------------------------------------------------
    {
        "label": "Sheet 4 - UEFA Champions League",
        "competition": "UEFA Champions League",
        "playlist_url": "https://www.youtube.com/playlist?list=PLR8HwsHbYfaI",
        "sheet_id": "1q-RVpFK-9jdZ0brBA-D3V9yMQH_tP0hvebApouJZdd8",
        "active": True,
    },
    {
        "label": "23/24 Carabao Cup",
        "competition": "Carabao Cup",
        "playlist_url": "https://www.youtube.com/playlist?list=PLCa5VZis3m_U",
        "sheet_id": "1q-RVpFK-9jdZ0brBA-D3V9yMQH_tP0hvebApouJZdd8",
        "active": True,
    },
]

# ==============================================================================
# 2. TEAM ALIASES & ROSTER TAB MAPPING
# ==============================================================================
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

ROSTER_TAB_MAP = {
    "AFC Bournemouth": "Bournemouth",
    "Brighton": "Brighton & Hove Albion",
    "Leeds United": "Leeds",
    "Tottenham": "Tottenham Hotspur",
    "West Ham": "West Ham United",
    "Athletic Club": "Athletic Bilbao",
    "Atletico de Madrid": "Atlético Madrid",
    "Celta": "Celta Vigo",
    "Cordoba CF": "Cordoba",
    "Elche CF": "Elche",
    "FC Barcelona": "Barcelona",
    "Getafe CF": "Getafe",
    "Girona FC": "Girona",
    "Levante UD": "Levante",
    "RC Deportivo": "Deportivo",
    "RCD Espanyol": "Espanyol",
    "RCD Mallorca": "Mallorca",
    "CA Osasuna": "Osasuna",
    "Sevilla FC": "Sevilla",
    "UD Las Palmas": "Las Palmas",
    "Valencia CF": "Valencia",
    "Villarreal CF": "Villarreal",
    "Bayern Munich": "Baryern Munich",
    "Eintracht Frankfurt": "Eintract Frankfurt",
    "FC Augsburg": "FC Ausburg",
}

_roster_cache = {}


# ==============================================================================
# 3. NAME NORMALIZATION & ROSTER LOOKUP
# ==============================================================================
def normalize_team(name: str) -> str:
    if not name:
        return ""
    key = unidecode(name).strip().lower()
    return TEAM_ALIASES.get(key, unidecode(name).strip())


def get_team_roster(roster_spreadsheet, canonical_team: str) -> list[str]:
    """Fetches and caches a team's player list from Column A, Row 3 down to INELIGIBLE."""
    if canonical_team in _roster_cache:
        return _roster_cache[canonical_team]

    tab_name = ROSTER_TAB_MAP.get(canonical_team, canonical_team)
    try:
        ws = roster_spreadsheet.worksheet(tab_name)
        raw_names = ws.col_values(PLAYER_NAME_COL)

        players = []
        for cell in raw_names[2:]:  # Row 3 is index 2
            clean = cell.strip()
            if clean.upper().startswith("INELIGIBLE"):
                break
            if clean:
                players.append(clean)

        _roster_cache[canonical_team] = players
        return players
    except Exception as e:
        print(f"Warning: Could not load roster tab '{tab_name}': {e}")
        _roster_cache[canonical_team] = []
        return []


def resolve_player_from_roster(raw_name: str, canonical_team: str, roster_spreadsheet) -> str:
    """Matches abbreviated ('A. Adli') or misspelled ('Antonio Ailva') names to the live roster."""
    clean = raw_name.strip()
    if not clean:
        return clean

    roster = get_team_roster(roster_spreadsheet, canonical_team)
    if not roster:
        return clean

    norm_map = {unidecode(p).lower(): p for p in roster}
    clean_norm = unidecode(clean).lower()

    # 1. Exact match (accent-insensitive)
    if clean_norm in norm_map:
        return norm_map[clean_norm]

    # 2. First-initial match (e.g., "A. Adli" -> "Amine Adli")
    initial_match = re.match(r"^([a-z])\.?\s+(.+)$", clean_norm)
    if initial_match:
        initial, last_name = initial_match.group(1), initial_match.group(2)
        candidates = [
            full for norm, full in norm_map.items()
            if norm.startswith(initial) and norm.endswith(" " + last_name)
        ]
        if len(candidates) == 1:
            return candidates[0]

    # 3. Single last-name match (e.g., "Adli" -> "Amine Adli", if unique on team)
    if " " not in clean_norm:
        candidates = [
            full for norm, full in norm_map.items()
            if norm.endswith(" " + clean_norm)
        ]
        if len(candidates) == 1:
            return candidates[0]

    # 4. Fuzzy typo match (e.g., "Antonio Ailva" -> "Antonio Silva")
    close = get_close_matches(clean_norm, list(norm_map.keys()), n=1, cutoff=0.82)
    if close:
        return norm_map[close[0]]

    return clean


# ==============================================================================
# 4. GOOGLE SHEETS & YOUTUBE HELPERS
# ==============================================================================
def connect_google_sheets():
    creds_json = os.environ["GOOGLE_CREDENTIALS_JSON"]
    creds_dict = json.loads(creds_json)
    scopes = ["https://www.googleapis.com/auth/spreadsheets"]
    creds = Credentials.from_service_account_info(creds_dict, scopes=scopes)
    return gspread.authorize(creds)


def get_playlist_videos(playlist_url: str) -> list[dict]:
    ydl_opts = {
        "extract_flat": True,
        "quiet": True,
        "no_warnings": True,
    }
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(playlist_url, download=False)
        return info.get("entries", []) if info else []


def extract_end_frames(video_url: str, output_dir: str = "/tmp/frames") -> list[str]:
    """Downloads the last 90 seconds at 1080p and saves 1 crisp PNG every 2 seconds."""
    os.makedirs(output_dir, exist_ok=True)
    for f in glob.glob(f"{output_dir}/*"):
        os.remove(f)

    video_path = f"{output_dir}/end_clip.mp4"

    ydl_opts = {
        "format": "bestvideo[height<=1080][ext=mp4]/best[height<=1080][ext=mp4]",
        "outtmpl": video_path,
        "download_ranges": yt_dlp.utils.download_range_func(
            None, [(float("-inf"), None)]
        ),
        "external_downloader": "ffmpeg",
        "external_downloader_args": {"ffmpeg_i": ["-sseof", "-90"]},
        "quiet": True,
    }
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        ydl.download([video_url])

    subprocess.run(
        ["ffmpeg", "-i", video_path, "-vf", "fps=0.5", f"{output_dir}/frame_%03d.png"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=True,
    )
    return sorted(glob.glob(f"{output_dir}/frame_*.png"))


# ==============================================================================
# 5. GEMINI EXTRACTION & VALIDATION
# ==============================================================================
class TeamStat(BaseModel):
    team: str
    goals: int
    possession: int
    shots: int
    shots_on_target: int
    xg: float
    passes: int
    tackles: int
    pass_accuracy: int


class PlayerStat(BaseModel):
    player_name: str
    team: str
    match_rating: float
    minutes_played: int
    shots: int
    goals: int
    shot_accuracy: int
    passes: int
    assists: int
    pass_accuracy: int


class MatchStats(BaseModel):
    teams: list[TeamStat]
    players: list[PlayerStat]


EXTRACTION_PROMPT = """
Watch the end-of-match stats screens (usually in the final 60–90 seconds) of this football/soccer video game match and extract:
1. Team stats for both teams.
2. Individual player stats for every player shown across both teams (deduplicate if the same player appears across multiple screens).

Rules:
- Read every row and column carefully so numbers do not shift across columns.
- Output full official club names (e.g., "Nottingham Forest" instead of "Nott'm Forest", "Newcastle United" instead of "Newcastle Utd", "Tottenham" instead of "Spurs").
- Whenever a player's full first and last name is visible or unambiguous, output the full name instead of a first initial (e.g., "Amine Adli" instead of "A. Adli").
"""


def extract_stats_from_video(client: genai.Client, video_url: str) -> dict:
    response = client.models.generate_content(
        model="gemini-3.8-flash",  # <-- Updated from retired gemini-2.5-pro
        contents=types.Content(
            parts=[
                types.Part(file_data=types.FileData(file_uri=video_url)),
                types.Part(text=EXTRACTION_PROMPT),
            ]
        ),
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=MatchStats,
            media_resolution="MEDIA_RESOLUTION_HIGH",
            temperature=0.0,
            thinking_config=types.ThinkingConfig(thinking_budget=2048),
        ),
    )
    return json.loads(response.text)


def validate_match_data(data: dict, video_url: str) -> list[str]:
    """Returns a list of warning strings if any extracted stats look impossible."""
    warnings = []
    teams = data.get("teams", [])
    players = data.get("players", [])

    # 1. Check team count & possession total
    if len(teams) != 2:
        warnings.append(f"Expected 2 teams, got {len(teams)}")
    else:
        poss_sum = sum(t.get("possession", 0) for t in teams)
        if not (99 <= poss_sum <= 101):
            warnings.append(f"Possession sum is {poss_sum}% (expected ~100%)")

    # 2. Check team shot/goal logic
    team_goals_map = {}
    for t in teams:
        t_name = normalize_team(t.get("team", ""))
        goals = t.get("goals", 0)
        sot = t.get("shots_on_target", 0)
        shots = t.get("shots", 0)
        team_goals_map[t_name] = goals

        if sot > shots:
            warnings.append(f"{t_name}: shots_on_target ({sot}) > shots ({shots})")
        if goals > sot:
            warnings.append(f"{t_name}: goals ({goals}) > shots_on_target ({sot})")

    # 3. Check player bounds and goal totals per team
    player_goals_by_team = {}
    for p in players:
        p_name = p.get("player_name", "Unknown")
        p_team = normalize_team(p.get("team", ""))
        rating = p.get("match_rating", 0.0)
        mins = p.get("minutes_played", 0)
        p_goals = p.get("goals", 0)

        if not (0.0 <= rating <= 10.0):
            warnings.append(f"{p_name}: invalid rating {rating}")
        if not (0 <= mins <= 130):
            warnings.append(f"{p_name}: invalid minutes {mins}")
        for pct_field in ("shot_accuracy", "pass_accuracy"):
            val = p.get(pct_field, 0)
            if not (0 <= val <= 100):
                warnings.append(f"{p_name}: invalid {pct_field} ({val}%)")

        player_goals_by_team[p_team] = player_goals_by_team.get(p_team, 0) + p_goals

    for t_name, p_goal_sum in player_goals_by_team.items():
        if t_name in team_goals_map and p_goal_sum > team_goals_map[t_name]:
            warnings.append(
                f"{t_name}: sum of player goals ({p_goal_sum}) > team goals ({team_goals_map[t_name]})"
            )

    if warnings:
        print(f"  [!] VALIDATION WARNINGS for {video_url}:")
        for w in warnings:
            print(f"      - {w}")

    return warnings


# ==============================================================================
# 6. MAIN RUNNER
# ==============================================================================
def main():
    gc = connect_google_sheets()
    roster_db = gc.open_by_key(ROSTER_DB_ID)
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])

    # Cache opened sheets so each sheet_id is only fetched once per run
    sheet_cache = {}
    total_processed = 0

    for source in SOURCES:
        if not source.get("active", True):
            continue

        if total_processed >= MAX_VIDEOS_PER_RUN:
            print(f"Reached per-run cap ({MAX_VIDEOS_PER_RUN}). Stopping.")
            break

        sheet_id = source["sheet_id"]
        label = source["label"]
        competition = source["competition"]
        playlist_url = source["playlist_url"]

        if sheet_id not in sheet_cache:
            try:
                ss = gc.open_by_key(sheet_id)
                t_log = ss.worksheet("Team Stat Log")
                p_log = ss.worksheet("Individual Player Log")
                existing_rows = t_log.get_all_values()
                proc_urls = {
                    row[-1].strip()
                    for row in existing_rows[1:]
                    if row and row[-1].strip()
                }
                sheet_cache[sheet_id] = (t_log, p_log, proc_urls)
            except Exception as e:
                print(f"Error opening sheet '{sheet_id}' for '{label}': {e}")
                sheet_cache[sheet_id] = None

        cached = sheet_cache[sheet_id]
        if cached is None:
            continue

        team_log, player_log, processed_urls = cached

        print(f"\nChecking playlist: {label} ({competition})")
        try:
            entries = get_playlist_videos(playlist_url)
        except Exception as e:
            print(f"  Error reading playlist '{label}': {e}")
            continue

        playlist_count = 0

        for entry in entries:
            if playlist_count >= MAX_VIDEOS_PER_PLAYLIST or total_processed >= MAX_VIDEOS_PER_RUN:
                break

            video_id = entry.get("id")
            if not video_id:
                continue
            video_url = f"https://www.youtube.com/watch?v={video_id}"

            if video_url in processed_urls:
                continue

            print(f"  Processing: {entry.get('title', video_id)} ({video_url})")
            try:
                data = extract_stats_from_video(client, video_url)
                validate_match_data(data, video_url)

                # --- Write Team Stat Log rows ---
                team_rows = []
                for t in data.get("teams", []):
                    clean_team = normalize_team(t.get("team", ""))
                    team_rows.append([
                        clean_team,
                        competition,
                        t.get("goals", 0),
                        t.get("possession", 0),
                        t.get("shots", 0),
                        t.get("shots_on_target", 0),
                        t.get("xg", 0.0),
                        t.get("passes", 0),
                        t.get("tackles", 0),
                        t.get("pass_accuracy", 0),
                        video_url,
                    ])
                if team_rows:
                    team_log.append_rows(team_rows, value_input_option="USER_ENTERED")

                # --- Write Individual Player Log rows ---
                player_rows = []
                for p in data.get("players", []):
                    clean_team = normalize_team(p.get("team", ""))
                    clean_player = resolve_player_from_roster(
                        p.get("player_name", ""), clean_team, roster_db
                    )
                    player_rows.append([
                        clean_player,
                        clean_team,
                        competition,
                        p.get("match_rating", 0.0),
                        p.get("minutes_played", 0),
                        p.get("shots", 0),
                        p.get("goals", 0),
                        p.get("shot_accuracy", 0),
                        p.get("passes", 0),
                        p.get("assists", 0),
                        p.get("pass_accuracy", 0),
                        video_url,
                    ])
                if player_rows:
                    player_log.append_rows(player_rows, value_input_option="USER_ENTERED")

                processed_urls.add(video_url)
                playlist_count += 1
                total_processed += 1
                print(f"  Done! Added {len(team_rows)} teams and {len(player_rows)} players.")
                time.sleep(13)

            except Exception as e:
                err_msg = str(e)
                print(f"  Error processing {video_url}: {err_msg}")
                if "429" in err_msg or "RESOURCE_EXHAUSTED" in err_msg:
                    print("Daily Gemini API quota reached. Stopping run cleanly until midnight PT (3:00 AM ET) reset.")
                    return

    print(f"\nRun complete. Total new videos processed: {total_processed}")


if __name__ == "__main__":
    main()
