# XWIN H2H — Telegram Football Utility Bot

XWIN H2H is a Telegram bot for comparing two football teams. It retrieves football data from API-FOOTBALL (API-Sports).

## Features

- Search for and select two football teams.
- Compare head-to-head wins, draws and losses (up to the latest 10 available meetings).
- Compare goals scored in those meetings.
- View each team's latest five results (W/D/L).
- Review the latest five head-to-head fixtures, with dates, scores and competitions.
- Simple Telegram commands and inline team selection.

> Statistics depend on API-FOOTBALL's competition coverage and subscription limits. The bot displays available data; it does not generate predictions or guarantee outcomes.

## Requirements

- Python 3.10+
- A Telegram bot token from [@BotFather](https://t.me/BotFather)
- An API-FOOTBALL key from [API-Sports](https://www.api-football.com/)

## Run locally

1. Clone this repository.
2. Install dependencies:

   \`\`\`bash
   pip install -r requirements.txt
   \`\`\`

3. Set the environment variables:

   **macOS/Linux**
   \`\`\`bash
   export BOT_TOKEN="your_telegram_bot_token"
   export API_FOOTBALL_KEY="your_api_football_key"
   \`\`\`

   **Windows PowerShell**
   \`\`\`powershell
   $env:BOT_TOKEN="your_telegram_bot_token"
   $env:API_FOOTBALL_KEY="your_api_football_key"
   \`\`\`

4. Start the bot:

   \`\`\`bash
   python main.py
   \`\`\`

## Telegram commands

- \`/start\` — Welcome message
- \`/h2h\` — Start a team comparison
- \`/help\` — Usage instructions
- \`/cancel\` — Cancel the current comparison

## Deploy on Render

1. Create a new **Background Worker** on Render and connect this repository.
2. Render will use the included \`render.yaml\` configuration.
3. Add \`BOT_TOKEN\` and \`API_FOOTBALL_KEY\` as environment variables in the Render service.
4. Deploy. The start command is \`python main.py\`.

Never commit real API keys or Telegram bot tokens to GitHub.
