import json
import os
import re
import time
from difflib import get_close_matches

import gspread
import yt_dlp
from google import genai
from google.genai import types
from google.oauth2.service_account import Credentials
from unidecode import unidecode

# ==============================================================================
# 1. CONFIGURATION (COPY YOUR EXISTING ID & PLAYLISTS HERE)
# ==============================================================================
SPREADSHEET_ID = "PASTE_YOUR_STATS_SPREADSHEET_ID_HERE"
ROSTER_DB_ID = "1ROrjdF3MCoOifuzHcdYro_heeiDpVH50ocQPyh0aNPg"

# Format: {"Competition Name": "https://www.youtube.com/playlist?list=..."}
PLAYLISTS = {
    "26/27 Premier League": "PASTE_PLAYLIST_URL_HERE",
    # Add your other active playlists here
}

MAX_VIDEOS_PER_PLAYLIST = 5
MAX_VIDEOS_PER_RUN = 15
PLAYER_NAME_COL = 1  # Column A in Roster Database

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


# ==============================================================================
# 5. GEMINI EXTRACTION
# ==============================================================================
EXTRACTION_PROMPT = """
Watch the end-of-match stats screens in this football/soccer video game match and extract:
1. Team stats for both teams.
2. Individual player stats for every player shown.

Rules:
- Always output full official club names (e.g., "Nottingham Forest" instead of "Nott'm Forest", "Newcastle United" instead of "Newcastle Utd", "Tottenham" instead of "Spurs").
- Whenever a player's full first and last name is visible or unambiguous, output the full name instead of a first initial (e.g., "Amine Adli" instead of "A. Adli").
- Return ONLY valid JSON matching this exact schema:
{
  "teams": [
    {
      "team": "Team Name",
      "goals": 0,
      "possession": 50,
      "shots": 0,
      "shots_on_target": 0,
      "xg": 0.0,
      "passes": 0,
      "tackles": 0,
      "pass_accuracy": 0
    }
  ],
  "players": [
    {
      "player_name": "Full Name",
      "team": "Team Name",
      "match_rating": 0.0,
      "minutes_played": 90,
      "shots": 0,
      "goals": 0,
      "shot_accuracy": 0,
      "passes": 0,
      "assists": 0,
      "pass_accuracy": 0
    }
  ]
}
"""


def extract_stats_from_video(client: genai.Client, video_url: str) -> dict:
    response = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=types.Content(
            parts=[
                types.Part(file_data=types.FileData(file_uri=video_url)),
                types.Part(text=EXTRACTION_PROMPT),
            ]
        ),
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            temperature=0.1,
        ),
    )
    return json.loads(response.text)


# ==============================================================================
# 6. MAIN RUNNER
# ==============================================================================
def main():
    gc = connect_google_sheets()
    stats_sheet = gc.open_by_key(SPREADSHEET_ID)
    roster_db = gc.open_by_key(ROSTER_DB_ID)

    team_log = stats_sheet.worksheet("Team Stat Log")
    player_log = stats_sheet.worksheet("Individual Player Log")

    # Track already-processed video URLs from the last column of Team Stat Log
    existing_rows = team_log.get_all_values()
    processed_urls = {row[-1].strip() for row in existing_rows[1:] if row and row[-1].strip()}

    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    total_processed = 0

    for competition, playlist_url in PLAYLISTS.items():
        if total_processed >= MAX_VIDEOS_PER_RUN:
            print(f"Reached per-run cap ({MAX_VIDEOS_PER_RUN}). Stopping.")
            break

        print(f"Checking playlist: {competition}")
        entries = get_playlist_videos(playlist_url)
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
                time.sleep(2)

            except Exception as e:
                print(f"  Error processing {video_url}: {e}")

    print(f"Run complete. Total new videos processed: {total_processed}")


if __name__ == "__main__":
    main()
