name: Daily ASF Stats Extractor

on:
  schedule:
    # Runs every day at 06:00 UTC (adjust as needed)
    - cron: '0 6 * * *'
  workflow_dispatch: # Allows you to trigger a run manually from the Actions tab

jobs:
  extract-and-update:
    runs-on: ubuntu-latest

    steps:
      - name: Checkout repository
        uses: actions/checkout@v4

      - name: Set up Python
        uses: actions/setup-python@v5
        with:
          python-version: '3.11'
          cache: 'pip'

      - name: Install FFmpeg
        run: |
          sudo apt-get update
          sudo apt-get install -y ffmpeg

      - name: Install Python dependencies
        run: pip install -r requirements.txt

      - name: Run stats extractor
        env:
          GEMINI_API_KEY: ${{ secrets.GEMINI_API_KEY }}
          GOOGLE_CREDENTIALS_JSON: ${{ secrets.GOOGLE_CREDENTIALS_JSON }}
          PL_SHEET_ID: '1aAWqOOP8kJqKFZh36ix_-0FbFKZqP8r6DxJoVu_TuOE'
          LALIGA_SHEET_ID: '1-Q_MVOXrPLfo2GC2XlGspYITi8GYBmDGP89I1htHf5I'
        run: python extract_stats.py
