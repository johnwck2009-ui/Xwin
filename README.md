# XWIN H2H — Standalone Telegram Football Utility Bot

XWIN H2H runs using only a Telegram bot token. It does not use external football APIs, external IDs, or third-party data services.

## What it does

- Record football match results from Telegram with \`/addmatch\`.
- Compare two teams with \`/h2h\`.
- Calculate wins, draws, losses and goals from saved records.
- Show each team's latest five recorded results.
- Browse registered teams with \`/teams\`.
- View the latest saved scores with \`/matches\`.

## Important data note

The bot does not automatically know real-world fixtures, live scores, or historical results. Users enter match scores themselves. All users share the same database, and submitted scores are not independently verified.

## Requirements

- Python 3.10+
- A Telegram bot token from [@BotFather](https://t.me/BotFather)

## Run locally

\`\`\`bash
pip install -r requirements.txt
export BOT_TOKEN="your_telegram_bot_token"
python main.py
\`\`\`

On Windows PowerShell:

\`\`\`powershell
$env:BOT_TOKEN="your_telegram_bot_token"
python main.py
\`\`\`

The bot creates a local SQLite database named \`xwin_h2h.db\` automatically. Set \`DB_PATH\` to change its location.

## Commands

- \`/start\` — Welcome screen
- \`/h2h\` — Compare teams; enter names as \`Arsenal | Chelsea\`
- \`/addmatch\` — Record a match by entering home team, away team and score
- \`/teams\` — List teams in the database
- \`/matches\` — Show the latest recorded results
- \`/help\` — Instructions
- \`/cancel\` — Cancel an unfinished action

## Render deployment

Create a Background Worker connected to this repository.

- Build command: \`pip install -r requirements.txt\`
- Start command: \`python main.py\`
- Environment variable: \`BOT_TOKEN\`

The SQLite database is stored on the worker's local filesystem. On hosting platforms with ephemeral filesystems, records may be lost when the service is redeployed or its instance is replaced. Attach persistent storage and set \`DB_PATH\` to a path on that disk if you need records to survive restarts. No external database is required by the bot code.
