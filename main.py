import asyncio
import logging
import os
import re
import sqlite3
from datetime import datetime, timezone
from html import escape

from telegram import Update
from telegram.constants import ParseMode
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
    ConversationHandler,
    MessageHandler,
    filters,
)

BOT_TOKEN = os.getenv("BOT_TOKEN")
DB_PATH = os.getenv("DB_PATH", "xwin_h2h.db")

HOME_TEAM, AWAY_TEAM, SCORE, H2H_TEAMS = range(4)

logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger("xwin-h2h")


def connect_db():
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    return connection


def init_db():
    with connect_db() as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS matches (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                home_team TEXT NOT NULL COLLATE NOCASE,
                away_team TEXT NOT NULL COLLATE NOCASE,
                home_score INTEGER NOT NULL,
                away_score INTEGER NOT NULL,
                played_at TEXT NOT NULL,
                submitted_by INTEGER
            )
        """)
        db.execute("CREATE INDEX IF NOT EXISTS idx_matches_teams ON matches(home_team, away_team)")


def clean_team_name(value: str) -> str:
    name = " ".join(value.strip().split())
    if len(name) < 2 or len(name) > 40:
        raise ValueError("Team names must be between 2 and 40 characters.")
    if not re.fullmatch(r"[\wÀ-ÿ .&'()\-]+", name, flags=re.UNICODE):
        raise ValueError("Please use a normal team name with letters or numbers.")
    return name


def save_match(home: str, away: str, home_score: int, away_score: int, user_id: int):
    played_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with connect_db() as db:
        db.execute(
            """INSERT INTO matches
               (home_team, away_team, home_score, away_score, played_at, submitted_by)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (home, away, home_score, away_score, played_at, user_id),
        )


def find_matches(team_a: str, team_b: str):
    with connect_db() as db:
        return db.execute(
            """SELECT * FROM matches
               WHERE (home_team = ? COLLATE NOCASE AND away_team = ? COLLATE NOCASE)
                  OR (home_team = ? COLLATE NOCASE AND away_team = ? COLLATE NOCASE)
               ORDER BY played_at DESC, id DESC""",
            (team_a, team_b, team_b, team_a),
        ).fetchall()


def team_results(team: str, limit: int = 5):
    with connect_db() as db:
        return db.execute(
            """SELECT * FROM matches
               WHERE home_team = ? COLLATE NOCASE OR away_team = ? COLLATE NOCASE
               ORDER BY played_at DESC, id DESC LIMIT ?""",
            (team, team, limit),
        ).fetchall()


def all_teams():
    with connect_db() as db:
        rows = db.execute(
            """SELECT team FROM (
                   SELECT home_team AS team FROM matches
                   UNION
                   SELECT away_team AS team FROM matches
               ) ORDER BY team COLLATE NOCASE"""
        ).fetchall()
    return [row["team"] for row in rows]


def form_for(team: str, matches) -> str:
    form = []
    for match in matches:
        if match["home_team"].casefold() == team.casefold():
            scored, conceded = match["home_score"], match["away_score"]
        else:
            scored, conceded = match["away_score"], match["home_score"]
        form.append("W" if scored > conceded else "D" if scored == conceded else "L")
    return " · ".join(form) if form else "No recorded matches"


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "⚽ <b>WELCOME TO XWIN H2H</b>\n\n"
        "Your football head-to-head comparison hub.\n\n"
        "📊 Compare two teams using match records saved in this bot.\n"
        "📝 Add match scores to build the community record.\n"
        "📈 View wins, draws, goals and recent form.\n\n"
        "Choose a command:\n"
        "/h2h — Compare two teams\n"
        "/addmatch — Record a match result\n"
        "/teams — View teams in the database\n"
        "/matches — View the latest recorded matches\n"
        "/help — How to use XWIN H2H",
        parse_mode=ParseMode.HTML,
    )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "⚽ <b>HOW XWIN H2H WORKS</b>\n\n"
        "This bot works with its own match database. It does not connect to "
        "football APIs or fetch live scores.\n\n"
        "📝 <b>Add a result</b>\n"
        "Use /addmatch and follow the steps to enter both teams and the final score.\n\n"
        "📊 <b>Compare teams</b>\n"
        "Use /h2h and enter two team names separated by a | character.\n"
        "Example: <code>Arsenal | Chelsea</code>\n\n"
        "All users contribute to the same database. Records are user-submitted "
        "and are not independently verified.\n\n"
        "/cancel — Cancel an unfinished action",
        parse_mode=ParseMode.HTML,
    )


async def addmatch_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.pop("new_match", None)
    await update.message.reply_text(
        "📝 <b>RECORD A MATCH</b>\n\nEnter the home team name:",
        parse_mode=ParseMode.HTML,
    )
    return HOME_TEAM


async def receive_home(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        home = clean_team_name(update.message.text)
    except ValueError as exc:
        await update.message.reply_text(str(exc))
        return HOME_TEAM
    context.user_data["new_match"] = {"home": home}
    await update.message.reply_text("Now enter the away team name:")
    return AWAY_TEAM


async def receive_away(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        away = clean_team_name(update.message.text)
    except ValueError as exc:
        await update.message.reply_text(str(exc))
        return AWAY_TEAM
    home = context.user_data["new_match"]["home"]
    if home.casefold() == away.casefold():
        await update.message.reply_text("The two teams must be different. Enter another away team:")
        return AWAY_TEAM
    context.user_data["new_match"]["away"] = away
    await update.message.reply_text(
        f"Enter the full-time score for {home} vs {away}.\n\n"
        "Use this format: <code>2-1</code>",
        parse_mode=ParseMode.HTML,
    )
    return SCORE


async def receive_score(update: Update, context: ContextTypes.DEFAULT_TYPE):
    match = re.fullmatch(r"\s*(\d{1,2})\s*[-:]\s*(\d{1,2})\s*", update.message.text)
    if not match:
        await update.message.reply_text("Invalid score. Please use a format like 2-1 or 0:0.")
        return SCORE

    home_score, away_score = map(int, match.groups())
    data = context.user_data.pop("new_match")
    try:
        save_match(data["home"], data["away"], home_score, away_score, update.effective_user.id)
    except sqlite3.Error:
        logger.exception("Could not save match")
        await update.message.reply_text("Sorry, I couldn't save that result. Please try again.")
        return ConversationHandler.END

    outcome = (
        f'{data["home"]} won'
        if home_score > away_score
        else f'{data["away"]} won'
        if away_score > home_score
        else "The match ended in a draw"
    )
    await update.message.reply_text(
        "✅ <b>MATCH RESULT SAVED</b>\n\n"
        f'<b>{escape(data["home"])}</b> {home_score} - {away_score} '
        f'<b>{escape(data["away"])}</b>\n\n'
        f"{escape(outcome)}.\n\n"
        "This result is now included in XWIN H2H comparisons.",
        parse_mode=ParseMode.HTML,
    )
    return ConversationHandler.END


async def h2h_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if context.args:
        raw = " ".join(context.args)
        return await show_h2h_from_text(update, raw)
    await update.message.reply_text(
        "📊 <b>TEAM COMPARISON</b>\n\n"
        "Enter the two team names separated by |.\n"
        "Example: <code>Arsenal | Chelsea</code>",
        parse_mode=ParseMode.HTML,
    )
    return H2H_TEAMS


async def h2h_receive(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await show_h2h_from_text(update, update.message.text)
    return ConversationHandler.END


async def show_h2h_from_text(update: Update, raw: str):
    if "|" not in raw:
        await update.effective_message.reply_text(
            "Please separate the two team names with |. Example: Arsenal | Chelsea"
        )
        return H2H_TEAMS
    left, right = raw.split("|", 1)
    try:
        team_a, team_b = clean_team_name(left), clean_team_name(right)
    except ValueError as exc:
        await update.effective_message.reply_text(str(exc))
        return H2H_TEAMS
    if team_a.casefold() == team_b.casefold():
        await update.effective_message.reply_text("Please enter two different teams.")
        return H2H_TEAMS

    try:
        matches = find_matches(team_a, team_b)
    except sqlite3.Error:
        logger.exception("Could not read match records")
        await update.effective_message.reply_text("Sorry, the match database is unavailable right now.")
        return ConversationHandler.END

    if not matches:
        await update.effective_message.reply_text(
            f"⚽ <b>{escape(team_a)} vs {escape(team_b)}</b>\n\n"
            "No head-to-head records have been added yet.\n\n"
            "Use /addmatch to record a previous result, then compare again.",
            parse_mode=ParseMode.HTML,
        )
        return ConversationHandler.END

    wins_a = wins_b = draws = goals_a = goals_b = 0
    history = []
    for row in matches:
        if row["home_team"].casefold() == team_a.casefold():
            score_a, score_b = row["home_score"], row["away_score"]
        else:
            score_a, score_b = row["away_score"], row["home_score"]
        goals_a += score_a
        goals_b += score_b
        if score_a > score_b:
            wins_a += 1
        elif score_b > score_a:
            wins_b += 1
        else:
            draws += 1
        date = row["played_at"][:10]
        history.append(
            f'• {date}  <b>{score_a} - {score_b}</b>  '
            f'{escape(team_a)} vs {escape(team_b)}'
        )

    form_a = form_for(team_a, team_results(team_a))
    form_b = form_for(team_b, team_results(team_b))
    response = [
        "⚽ <b>XWIN H2H | COMPARISON</b>",
        "",
        f"<b>{escape(team_a)}</b>  vs  <b>{escape(team_b)}</b>",
        "",
        "📊 <b>HEAD-TO-HEAD RECORD</b>",
        f"🟢 {escape(team_a)}: <b>{wins_a} wins</b>",
        f"⚪ Draws: <b>{draws}</b>",
        f"🔵 {escape(team_b)}: <b>{wins_b} wins</b>",
        "",
        "🥅 <b>GOALS SCORED</b>",
        f"{escape(team_a)}: <b>{goals_a}</b>  |  {escape(team_b)}: <b>{goals_b}</b>",
        f"📅 Total recorded meetings: <b>{len(matches)}</b>",
        "",
        "📈 <b>RECENT FORM (LATEST 5 RECORDED)</b>",
        f"{escape(team_a)}: <code>{form_a}</code>",
        f"{escape(team_b)}: <code>{form_b}</code>",
        "",
        "🕘 <b>RECORDED HEAD-TO-HEAD HISTORY</b>",
        *history[:10],
        "",
        "<i>Based on user-submitted records stored in XWIN H2H. "
        "Results are not independently verified.</i>",
    ]
    await update.effective_message.reply_text("\n".join(response), parse_mode=ParseMode.HTML)


async def teams_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    teams = all_teams()
    if not teams:
        await update.message.reply_text("No teams have been added yet. Use /addmatch to get started.")
        return
    body = "\n".join(f"• {escape(team)}" for team in teams[:100])
    suffix = f"\n\nShowing first 100 of {len(teams)} teams." if len(teams) > 100 else ""
    await update.message.reply_text(
        f"⚽ <b>TEAMS IN XWIN H2H</b>\n\n{body}{suffix}",
        parse_mode=ParseMode.HTML,
    )


async def matches_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    with connect_db() as db:
        rows = db.execute(
            "SELECT * FROM matches ORDER BY played_at DESC, id DESC LIMIT 10"
        ).fetchall()
    if not rows:
        await update.message.reply_text("No match results have been recorded yet. Use /addmatch.")
        return
    lines = ["🕘 <b>LATEST RECORDED MATCHES</b>", ""]
    for row in rows:
        lines.append(
            f'• {escape(row["home_team"])} '
            f'<b>{row["home_score"]} - {row["away_score"]}</b> '
            f'{escape(row["away_team"])}  <i>{row["played_at"][:10]}</i>'
        )
    await update.message.reply_text("\n".join(lines), parse_mode=ParseMode.HTML)


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.pop("new_match", None)
    await update.message.reply_text("Cancelled. You can start again whenever you like.")
    return ConversationHandler.END


async def post_init(application: Application):
    await application.bot.set_my_commands([
        ("start", "Open XWIN H2H"),
        ("h2h", "Compare two football teams"),
        ("addmatch", "Record a match result"),
        ("teams", "List teams in the database"),
        ("matches", "Show latest recorded matches"),
        ("help", "How to use the bot"),
        ("cancel", "Cancel the current action"),
    ])


def main():
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN is missing. Set your Telegram bot token in the environment.")
    init_db()

    application = (
        Application.builder()
        .token(BOT_TOKEN)
        .post_init(post_init)
        .build()
    )

    add_match = ConversationHandler(
        entry_points=[CommandHandler("addmatch", addmatch_start)],
        states={
            HOME_TEAM: [MessageHandler(filters.TEXT & ~filters.COMMAND, receive_home)],
            AWAY_TEAM: [MessageHandler(filters.TEXT & ~filters.COMMAND, receive_away)],
            SCORE: [MessageHandler(filters.TEXT & ~filters.COMMAND, receive_score)],
        },
        fallbacks=[CommandHandler("cancel", cancel)],
        allow_reentry=True,
    )
    compare = ConversationHandler(
        entry_points=[CommandHandler("h2h", h2h_start)],
        states={
            H2H_TEAMS: [MessageHandler(filters.TEXT & ~filters.COMMAND, h2h_receive)],
        },
        fallbacks=[CommandHandler("cancel", cancel)],
        allow_reentry=True,
    )

    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("help", help_command))
    application.add_handler(CommandHandler("teams", teams_command))
    application.add_handler(CommandHandler("matches", matches_command))
    application.add_handler(add_match)
    application.add_handler(compare)

    logger.info("Starting XWIN H2H without external football APIs")
    # Python 3.14 no longer creates a default event loop automatically.
    # Set one explicitly for python-telegram-bot 21.x run_polling().
    try:
        asyncio.get_event_loop()
    except RuntimeError:
        asyncio.set_event_loop(asyncio.new_event_loop())
    application.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
