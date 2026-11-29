import asyncio
import logging
import os
from datetime import datetime
from html import escape

import httpx
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ParseMode
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    ConversationHandler,
    MessageHandler,
    filters,
)

BOT_TOKEN = os.getenv("BOT_TOKEN")
API_FOOTBALL_KEY = os.getenv("API_FOOTBALL_KEY")
API_BASE_URL = "https://v3.football.api-sports.io"
HOME_SEARCH, HOME_PICK, AWAY_SEARCH, AWAY_PICK = range(4)

logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger("xwin-h2h")


class FootballAPIError(Exception):
    pass


async def api_get(endpoint: str, params: dict) -> dict:
    if not API_FOOTBALL_KEY:
        raise FootballAPIError(
            "The football data API key has not been configured yet. "
            "Add API_FOOTBALL_KEY in your hosting environment."
        )

    headers = {"x-apisports-key": API_FOOTBALL_KEY}
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            response = await client.get(
                f"{API_BASE_URL}/{endpoint}",
                headers=headers,
                params=params,
            )
            response.raise_for_status()
            payload = response.json()
    except httpx.HTTPStatusError as exc:
        logger.warning("Football API returned HTTP %s", exc.response.status_code)
        if exc.response.status_code in (401, 403):
            raise FootballAPIError("The football data API key is invalid or not authorized.") from exc
        raise FootballAPIError("The football data service is temporarily unavailable.") from exc
    except (httpx.HTTPError, ValueError) as exc:
        logger.exception("Football API request failed")
        raise FootballAPIError("I couldn't reach the football data service. Please try again.") from exc

    errors = payload.get("errors")
    if errors:
        logger.warning("Football API errors: %s", errors)
        raise FootballAPIError("The football data service returned an error. Check the API key and try again.")

    return payload


async def search_teams(query: str) -> list[dict]:
    payload = await api_get("teams", {"search": query})
    teams = payload.get("response", [])
    return [
        item for item in teams[:6]
        if item.get("team", {}).get("id") and item.get("team", {}).get("name")
    ]


async def team_search(update: Update, context: ContextTypes.DEFAULT_TYPE, side: str, query: str) -> int:
    try:
        results = await search_teams(query.strip())
    except FootballAPIError as exc:
        await update.effective_message.reply_text(str(exc))
        return HOME_SEARCH if side == "home" else AWAY_SEARCH

    if not results:
        await update.effective_message.reply_text(
            "I couldn't find that team. Try its full official name."
        )
        return HOME_SEARCH if side == "home" else AWAY_SEARCH

    context.user_data["team_candidates"] = {
        str(item["team"]["id"]): item["team"]
        for item in results
    }
    keyboard = [
        [InlineKeyboardButton(
            f'{item["team"]["name"]} ({item.get("country") or "Unknown country"})',
            callback_data=f'pick:{side}:{item["team"]["id"]}',
        )]
        for item in results
    ]
    await update.effective_message.reply_text(
        f"Choose the {side} team:",
        reply_markup=InlineKeyboardMarkup(keyboard),
    )
    return HOME_PICK if side == "home" else AWAY_PICK


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(
        "⚽ <b>Welcome to XWIN H2H</b>\n\n"
        "Compare two football teams using their previous meetings, "
        "head-to-head record, goals and recent form.\n\n"
        "Tap /h2h to start a comparison.\n"
        "Tap /help to see how the bot works.",
        parse_mode=ParseMode.HTML,
    )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(
        "⚽ <b>XWIN H2H Help</b>\n\n"
        "/h2h — Compare two football teams\n"
        "/cancel — Cancel the current comparison\n"
        "/start — Open the welcome message\n\n"
        "Choose each team from the search results. XWIN H2H then "
        "shows their previous meetings, wins, draws, goals and recent form.\n\n"
        "<i>Statistics are supplied by API-FOOTBALL and depend on its coverage.</i>",
        parse_mode=ParseMode.HTML,
    )


async def h2h_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data.pop("home_team", None)
    context.user_data.pop("away_team", None)
    await update.message.reply_text(
        "🏟 <b>Let's compare two teams.</b>\n\n"
        "First, send the name of the <b>home team</b>.",
        parse_mode=ParseMode.HTML,
    )
    return HOME_SEARCH


async def receive_home(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    return await team_search(update, context, "home", update.message.text)


async def receive_away(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    return await team_search(update, context, "away", update.message.text)


async def choose_home(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await query.answer()
    team_id = query.data.split(":")[-1]
    team = context.user_data.get("team_candidates", {}).get(team_id)
    if not team:
        await query.edit_message_text("That selection expired. Please start again with /h2h.")
        return ConversationHandler.END

    context.user_data["home_team"] = team
    await query.edit_message_text(
        f'Home team: <b>{escape(team["name"])}</b>\n\n'
        "Now send the name of the <b>away team</b>.",
        parse_mode=ParseMode.HTML,
    )
    return AWAY_SEARCH


async def choose_away(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await query.answer()
    team_id = query.data.split(":")[-1]
    team = context.user_data.get("team_candidates", {}).get(team_id)
    if not team:
        await query.edit_message_text("That selection expired. Please start again with /h2h.")
        return ConversationHandler.END

    home = context.user_data.get("home_team")
    if not home:
        await query.edit_message_text("Please start a new comparison with /h2h.")
        return ConversationHandler.END
    if int(home["id"]) == int(team["id"]):
        await query.edit_message_text("Please choose a different away team. Send its name again.")
        return AWAY_SEARCH

    context.user_data["away_team"] = team
    await query.edit_message_text(
        f'Comparing <b>{escape(home["name"])}</b> vs <b>{escape(team["name"])}</b>…',
        parse_mode=ParseMode.HTML,
    )
    await send_comparison(query, context, home, team)
    return ConversationHandler.END


def team_form(fixtures: list[dict], team_id: int) -> str:
    outcomes = []
    for fixture in fixtures:
        teams = fixture.get("teams", {})
        goals = fixture.get("goals", {})
        home_id = teams.get("home", {}).get("id")
        away_id = teams.get("away", {}).get("id")
        home_goals, away_goals = goals.get("home"), goals.get("away")
        if home_goals is None or away_goals is None:
            continue
        if home_id == team_id:
            result = "W" if home_goals > away_goals else "D" if home_goals == away_goals else "L"
        elif away_id == team_id:
            result = "W" if away_goals > home_goals else "D" if away_goals == home_goals else "L"
        else:
            continue
        outcomes.append(result)
    return " · ".join(outcomes) if outcomes else "No recent results available"


def format_date(value: str) -> str:
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).strftime("%d %b %Y")
    except (ValueError, TypeError):
        return "Date unavailable"


async def send_comparison(message_or_query, context, home: dict, away: dict) -> None:
    home_id, away_id = int(home["id"]), int(away["id"])
    try:
        h2h_data, home_form_data, away_form_data = await asyncio.gather(
            api_get("fixtures/headtohead", {"h2h": f"{home_id}-{away_id}", "last": 10}),
            api_get("fixtures", {"team": home_id, "last": 5}),
            api_get("fixtures", {"team": away_id, "last": 5}),
        )
    except FootballAPIError as exc:
        await message_or_query.message.reply_text(f"⚠️ {escape(str(exc))}")
        return

    meetings = h2h_data.get("response", [])
    home_wins = away_wins = draws = home_goals = away_goals = 0
    for fixture in meetings:
        teams, goals = fixture.get("teams", {}), fixture.get("goals", {})
        hg, ag = goals.get("home"), goals.get("away")
        if hg is None or ag is None:
            continue
        h_id, a_id = teams.get("home", {}).get("id"), teams.get("away", {}).get("id")
        if h_id == home_id:
            home_score, away_score = hg, ag
        elif a_id == home_id:
            home_score, away_score = ag, hg
        else:
            continue
        home_goals += home_score
        away_goals += away_score
        if home_score > away_score:
            home_wins += 1
        elif away_score > home_score:
            away_wins += 1
        else:
            draws += 1

    home_name, away_name = escape(home["name"]), escape(away["name"])
    lines = [
        "⚽ <b>XWIN H2H | TEAM COMPARISON</b>",
        "",
        f"<b>{home_name}</b>  vs  <b>{away_name}</b>",
        "",
        "📊 <b>HEAD-TO-HEAD RECORD</b>",
        f"🟢 {home_name}: <b>{home_wins} wins</b>",
        f"⚪ Draws: <b>{draws}</b>",
        f"🔵 {away_name}: <b>{away_wins} wins</b>",
        "",
        "🥅 <b>GOALS IN THESE MEETINGS</b>",
        f"{home_name}: <b>{home_goals}</b>  |  {away_name}: <b>{away_goals}</b>",
        f"📅 Meetings found: <b>{len(meetings)}</b>",
        "",
        "📈 <b>RECENT FORM</b>",
        f"{home_name}: <code>{team_form(home_form_data.get('response', []), home_id)}</code>",
        f"{away_name}: <code>{team_form(away_form_data.get('response', []), away_id)}</code>",
        "",
        "🕘 <b>RECENT HEAD-TO-HEAD MEETINGS</b>",
    ]

    if meetings:
        for fixture in meetings[:5]:
            teams, goals = fixture.get("teams", {}), fixture.get("goals", {})
            home_label = escape(teams.get("home", {}).get("name", "Home"))
            away_label = escape(teams.get("away", {}).get("name", "Away"))
            score_home = goals.get("home")
            score_away = goals.get("away")
            score = f"{score_home} - {score_away}" if score_home is not None and score_away is not None else "vs"
            competition = escape(fixture.get("league", {}).get("name", ""))
            lines.append(
                f"• {format_date(fixture.get('fixture', {}).get('date'))}\n"
                f"  {home_label} <b>{score}</b> {away_label}\n"
                f"  <i>{competition}</i>"
            )
    else:
        lines.append("No previous meetings were found in the available data.")

    lines.extend([
        "",
        "<i>Data provided by API-FOOTBALL. Coverage and historical records may vary by competition.</i>",
        "ℹ️ Statistics are informational, not predictions or guarantees.",
    ])
    text = "\n".join(lines)
    await message_or_query.message.reply_text(text, parse_mode=ParseMode.HTML)


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    await update.message.reply_text("Comparison cancelled. Use /h2h whenever you're ready.")
    return ConversationHandler.END


async def post_init(application: Application) -> None:
    await application.bot.set_my_commands([
        ("start", "Open XWIN H2H"),
        ("h2h", "Compare two football teams"),
        ("help", "How to use the bot"),
        ("cancel", "Cancel the current comparison"),
    ])


def main() -> None:
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN is missing. Add it to your environment variables.")

    application = (
        Application.builder()
        .token(BOT_TOKEN)
        .post_init(post_init)
        .build()
    )

    conversation = ConversationHandler(
        entry_points=[CommandHandler("h2h", h2h_start)],
        states={
            HOME_SEARCH: [MessageHandler(filters.TEXT & ~filters.COMMAND, receive_home)],
            HOME_PICK: [CallbackQueryHandler(choose_home, pattern=r"^pick:home:\d+$")],
            AWAY_SEARCH: [MessageHandler(filters.TEXT & ~filters.COMMAND, receive_away)],
            AWAY_PICK: [CallbackQueryHandler(choose_away, pattern=r"^pick:away:\d+$")],
        },
        fallbacks=[CommandHandler("cancel", cancel), CommandHandler("h2h", h2h_start)],
        allow_reentry=True,
    )
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("help", help_command))
    application.add_handler(conversation)
    logger.info("Starting XWIN H2H bot")
    application.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
