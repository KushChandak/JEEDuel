import csv
import hmac
import io
import json
import math
import os
import random
import re
import secrets
import sqlite3
import statistics
import struct
import threading
import time
import unicodedata
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from functools import wraps

from flask import (Flask, Response, abort, flash, g, jsonify, redirect, render_template,
                   request, session, url_for)
from markupsafe import Markup
from authlib.integrations.flask_client import OAuth
from flask_bcrypt import Bcrypt
from flask_socketio import SocketIO, emit, join_room

import advanced                                        # JEE Advanced questions: answer types, grading, database upgrade
from skill_syllabus import SYLLABUS_JSON, TOPICS as SKILL_TOPICS, links_json     # the JEE Main + Advanced syllabus of the Skill Tree page

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "duel.db")

# ---------------------------------------------------------------- waitlist
# True  = WAITLIST MODE. The home page (/ and /q) is the waitlist page (templates/waitlist.html) and sign up / log in
#         are closed: they send every visitor back to the waitlist. Nobody can start a duel, see a question or
#         create an account. A player who is ALREADY logged in keeps their session and keeps playing.
# False = the normal app (landing page, sign up, log in). The emails collected stay in the waitlist table.
WAITLIST_MODE = True
# Your own way in while the waitlist is on. Set the environment variable WAITLIST_BYPASS_KEY to a long random
# string, then open  https://jee.duels.in/login?bypass=<that string>  once: this browser can then log in and
# sign up as usual (until you log out). Leave it unset and there is no way in except turning WAITLIST_MODE off.
WAITLIST_BYPASS_KEY = os.environ.get("WAITLIST_BYPASS_KEY", "")
WAITLIST_PER_IP_PER_DAY = 5       # emails one network (IP address) may add per day (stops a script filling the list)
WAITLIST_EMAIL_MAX = 254          # longest email address there is
WAITLIST_SHOW_COUNT_FROM = 25     # the page says "N players are waiting" only from this many on (a tiny number looks bad)
WAITLIST_CLOSED_ENDPOINTS = frozenset({"signup", "register", "login", "validatelogin",
                                       "google_start", "google_callback", "signup_complete"})
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

# ---------------------------------------------------------------- settings
COUNTDOWN_SECONDS = 14      # "get ready" before question 1. The V/S intro (static/js/vs-intro.js) needs 6s plus the 6s
                           # question-count reel and 3·2·1·Go; the extra 2s covers the page and socket loading.
REVEAL_SECONDS = 4         # pause after a question to show the answer
FORFEIT_SECONDS = 20       # a player who stops responding this long loses
# There is NO general time limit per question. A first wrong answer locks that player out
# and gives the opponent WRONG_ANSWER_LOCKOUT_SECONDS to solve; otherwise the question draws.
WRONG_ANSWER_GIVES_POINT_TO_OPPONENT = False  # legacy setting; wrong answers no longer award points
# Practice-bot duels do NOT use the lockout: there a wrong answer gives the point to the other side
# straight away (the bot's wrong answer gives it to the player; the player's wrong answer gives it to the bot).
WRONG_ANSWER_LOCKOUT_SECONDS = 30  # opponent's time to solve after a wrong answer
HOST_FRESH_SECONDS = 15    # only match with hosts that are still on the lobby page
SUBJECTS = ("math", "physics", "chemistry")
FORMULA_SECONDS = 20        # Formula rapid fire: every question has this many seconds, no option lock
FORMULA_MIN_QUESTIONS = 5   # ... and a random 5 to 10 questions per duel
FORMULA_MAX_QUESTIONS = 10
FORMULA_REWARD = 0.5         # rapid fire pays this share of what a normal duel pays (XP and daily goal progress)
FORMULA_STUB = "formula/"    # questions.image_path of a formula question is 'formula/<formula_questions.id>'
# Doubles (2v2 team duels, Special duels). A team answers with ONE voice: each teammate PICKS an option (it shows
# yellow to the two of them only) and the team's answer is locked only when both picked the same option.
DOUBLES_ID_BASE = 1_000_000_000   # popup invite ids from this number up are doubles invites (id - BASE = doubles_invites.id)
DOUBLES_QUEUE_FRESH = 90          # a queue entry whose waiting page was not seen for this long is dropped (browsers slow hidden tabs down a lot)
DOUBLES_INVITE_FRESH = 90         # same for a teammate invite whose sender left the waiting page
DOUBLES_MISMATCH_SECONDS = 1.6    # when teammates pick different options both stay yellow this long, then reset
DOUBLES_GONE_SECONDS = 15         # a teammate not heard from for this long is "gone": the other one answers for the team
DOUBLES_COUNTDOWN_SECONDS = 17    # a doubles countdown is longer than a 1v1 one (COUNTDOWN_SECONDS): the V/S film (x1.5) + count reel (x1.5) + 3 s
DOUBLES_CHAT_MAX = 200           # longest team chat message (characters)
DOUBLES_CHAT_BURST = 5            # at most this many messages from one player ...
DOUBLES_CHAT_WINDOW = 10          # ... in this many seconds
DOUBLES_CHAT_HISTORY = 50         # how many past messages a player gets when they open the match
DOUBLES_REWARD = 1.0              # share of a normal duel's DAILY-GOAL progress that doubles pays (1.0 = the same). XP: DOUBLES_XP_SHARE
DOUBLES_XP_SHARE = 0.75           # share of a normal duel's XP that doubles pays (before the repeat-opponent guard)
DOUBLES_ELO_MAX_GAIN = 30         # most rating points one doubles match can ADD to a player ...
DOUBLES_ELO_MAX_LOSS = 5          # ... and most it can TAKE away
AWAY_WIN_SHARE = 0.75             # ALL duels (1v1, doubles, formula): a question won because the rival left the tab pays this
                                  # share of what a normally won question pays (XP: XP_PER_CORRECT; Elo: the gain is scaled the same way)
DOUBLES_AWAY_XP_PENALTY = 15      # doubles: XP taken off a player for EVERY question they left the tab on (the total can go below 0)
DOUBLES_AWAY_ELO_PENALTY = 3      # doubles: rating points taken off for every such question, on top of the normal change (never below ELO_FLOOR)
DOUBLES_TEAMS = ("A", "B")
MIN_QUESTIONS = 3         # every duel gets a RANDOM number of questions from MIN to MAX.
MAX_QUESTIONS = 5         # Players never choose it: fewer settings = a bigger matchmaking pool.
MAX_SKIPS = 1              # skips allowed per duel. A skip needs BOTH players to press it.
# Question slots in a lobby = real questions + spares. A skipped question does not
# count, so the duel plays the spare(s) at the end and always has exactly
# num_questions real questions. (More than 1 skip also needs more columns in schema.sql.)
LOBBY_MAX_QUESTIONS = 10   # most REAL questions a lobby can hold (a friend challenge may ask for this many;
                           # random duels still draw MIN_QUESTIONS..MAX_QUESTIONS, so matchmaking is unchanged)
MAX_SLOTS = LOBBY_MAX_QUESTIONS + MAX_SKIPS      # 11 = the q1_id ... q11_id columns in schema.sql

# JEE Advanced. Every question is 'main' or 'advanced' and has an answer type (single / multiple / numerical).
# 1v1 duels (friend challenges and bot matches too) and solo practice use all types, about 1 Advanced in 3.
# Doubles, the daily challenge, the mistake notebook and tournaments only use plain A-D single answer questions.
# Set this to False if those modes should use Main questions only (no Advanced at all):
ADVANCED_IN_OTHER_MODES = True


def plain_sql(alias=""):
    """SQL for the questions the other modes may use: one letter A-D as the answer (and Main only,
    when ADVANCED_IN_OTHER_MODES is False)."""
    sql = advanced.single_sql(alias)
    if not ADVANCED_IN_OTHER_MODES:
        sql += f" AND {alias + '.' if alias else ''}level = 'main'"
    return "(" + sql + ")"


def is_plain_question(q):
    """The Python twin of plain_sql() for a question row."""
    return (q["answer_type"] == "single" and len(q["correct_option"]) == 1
            and (ADVANCED_IN_OTHER_MODES or q["level"] == "main"))
def review_marks(answer_type, key, choice):
    """What the review screens need to colour a question: was the answer right, the answer as typed,
    and which letters to light up green. The player's wrong letters are red, the right ones green."""
    answer_type = answer_type or "single"
    c = advanced.clean_choice(answer_type, choice) if choice not in (None, "") else None
    ok = bool(c is not None and advanced.is_correct(answer_type, key, c))
    letters = ""
    if answer_type != "numerical":
        alts = ["".join(sorted(set(a.lower()))) for a in str(key or "").split("|") if a]
        if ok:
            letters = c
        elif alts:
            letters = "".join(sorted(set("".join(alts)))) if answer_type == "single" else alts[0]
    return {"answered": c is not None, "ok": ok, "mine": c or "",
            "mine_text": advanced.pretty_choice(answer_type, c) if c is not None else "",
            "correct_letters": letters, "correct_text": advanced.pretty_key(answer_type, key)}


QUESTION_COLS = ", ".join(f"q{i}_id" for i in range(1, MAX_SLOTS + 1))   # "q1_id, q2_id, ... q11_id"
# Anti-cheating: a player whose tab is hidden for this many seconds while a question
# is open loses that question (the rival gets the point).
AWAY_SECONDS = 5
QUESTION_LOCK_SECONDS = 10      # duels only: the options stay locked this long when a question first appears
# Anti-cheating: answer-speed check (flag only, nobody is penalised). After each duel,
# a player's last SPEED_WINDOW correct answers are looked at (needs that many first):
#   fast_answers: at least FAST_SHARE of them took under FAST_SECONDS
#   steady_pace : the times vary by less than STEADY_CV of their average, and the average
#                 is under FAST_SECONDS (steady only matters when it is also fast)
SPEED_WINDOW = 10
FAST_SECONDS = 30
FAST_SHARE = 0.8
STEADY_CV = 0.25
# Syllabus of a lobby: "11" = class 11 only, "12" = class 12 only, "JE" = full JEE syllabus.
# These exact strings are what the home-page form must send in a field named "syllabus".
SYLLABI = ("11", "12", "JE")
DEFAULT_SYLLABUS = "JE"    # used only when the form sends no syllabus field at all

# XP, paid out once when a duel finishes
XP_WIN = 35                # for winning the duel
XP_DRAW = 18               # for a draw (both players finished it)
XP_PER_CORRECT = 12        # for EVERY question you answered correctly, even if you lose

# Repeat-opponent guard: two players can't trade wins to climb the leaderboard.
# Look at the duels between the SAME two players in the last REPEAT_WINDOW_HOURS hours:
# the first XP_REPEAT_FULL pay full XP, up to the XP_REPEAT_HALF-th pay half, then no XP.
XP_REPEAT_FULL = 3
XP_REPEAT_HALF = 6
REPEAT_WINDOW_HOURS = 24

# Elo ratings (one rating per player per subject, see apply_elo)
ELO_START = 600             # rating of a player with no rated duels yet
ELO_FLOOR = 100             # a rating never drops below this
ELO_K_NEW = 63              # how far one duel can move a rating, for a player's first duels ...
ELO_K = 38                  # ... and afterwards (both K values are bigger on purpose: bigger rating numbers)
ELO_GAIN_MULT = 2000 / 1800   # every rating GAIN is multiplied by this (same stretch as the tiers)
ELO_PROVISIONAL = 15        # rated duels that count as "first duels"
ELO_RANKED_AFTER = 5        # the rating number and tier are hidden until this many rated duels (early ratings jump around)
ELO_TIERS = ((2000, 5, "Master"), (1650, 4, "Expert"), (1400, 3, "Contender"),
             (1200, 2, "Challenger"), (0, 1, "Aspirant"))      # (lowest rating, tier number, name): names only, no separate queues
ELO_SHARE_FORMULA = 0.25    # Formula rapid fire moves a rating this share of what a normal duel does (gain AND loss)
ELO_WINDOW_START = 100      # quick match: a waiting host only takes a player within this many rating points ...
ELO_WINDOW_GROWTH = 10      # ... plus this many more for every second the host has waited

# Following (friends)
FOLLOW_LIMIT = 500         # most players one account can follow
FOLLOWS_PER_PAGE = 20      # rows per page on the followers / following lists

# Quick reactions (presets only, no free text). Keys must match data-react in duel.html.
REACTION_KEYS = {
    "thumbs", "fire", "cool", "wow", "sweat", "clap",
    "gg", "skip", "skipit", "nice", "know", "idea", "tough", "fast", "how", "bad",
    "yes", "no",
}
REACTION_COOLDOWN = 2        # seconds between reactions from one player
REACTION_MAX_PER_DUEL = 30   # per player, so nobody can spam a whole duel
REACTION_SHOW_SECONDS = 4    # a reaction is sent in /state for this long, then it is gone

# Squad streak: a small group keeps ONE shared streak. A squad day counts when the members the squad needs
# that day have each finished an activity (the same activity that keeps a personal streak alive).
SQUAD_MAX_MEMBERS = 10               # most players in one squad. Raise it here whenever you want bigger squads.
SQUAD_NAME_MAX = 24                  # longest squad name
SQUAD_MIN_MEMBERS_TO_COUNT = 2       # a squad streak only grows while at least this many members are required that day
SQUAD_DAILY_REQUIRED_FRACTION = 1.0  # 1.0 = every member must play. 0.8 = four out of five is enough, and so on.
SQUAD_INVITE_SECONDS = 3 * 24 * 3600 # an unanswered squad invite stops counting after this long
SQUAD_INVITES_PER_DAY = 30           # most squad invites one player can send in 24 hours

# Solo practice (against the clock). Marks follow the JEE Main pattern for single-answer MCQs.
PRACTICE_MAX_QUESTIONS = 30     # per run (schema.sql allows up to 50)
PRACTICE_MIN_SECONDS = 60       # shortest and longest TOTAL time a player can choose
PRACTICE_MAX_SECONDS = 10800    # (3 hours = a full JEE paper; schema.sql allows the same)
PRACTICE_MARKS_CORRECT = 4
PRACTICE_MARKS_WRONG = -1       # an unanswered question scores 0
PRACTICE_GRACE_SECONDS = 2      # an answer that reaches the server this long after the deadline still counts (network delay)
PRACTICE_HISTORY = 20           # runs shown in the history list

# Solo runs pay XP too, but less than a bot duel: only for correct answers (no win bonus), at
# 1.5 XP each (a bot match pays 2.5 per correct plus its win bonus). A 24-hour cap stops short
# runs from being repeated to farm it. Like bot matches, it counts for the weekly league.
PRACTICE_XP_PER_CORRECT = 1.75
PRACTICE_XP_DAILY_CAP = 200

# Mistakes notebook: a player bookmarks a question while playing and practises it later.
# The notebook gives NO XP and does not count for the goal meters or the activity calendar
# (it is not a practice_sessions run), so re-solving known questions can't be farmed.
NOTEBOOK_MASTER_STREAK = 3      # this many right answers IN A ROW and the entry becomes "mastered"
NOTEBOOK_MAX_ENTRIES = 500      # most questions one player can keep (active + mastered)
NOTEBOOK_NOTE_MAX = 300         # longest note (schema.sql has the same limit)
NOTEBOOK_MAX_NOTEBOOKS = 20     # named notebooks one player can make
NOTEBOOK_NAME_MAX = 40          # longest notebook name
DEFAULT_NOTEBOOK_NAME = "My notebook"
NOTEBOOK_SOURCES = ("duel", "bot", "solo", "daily")   # where a question was saved from (schema.sql has no CHECK on this)

# Skill Tree (profile -> View skill tree): a PRIVATE self-reported tracker, like a journal. A player unlocks the topics
# they have studied and types how many questions they did and how well they know it. Nothing here is checked against
# duels or practice, it gives no XP and no other player can see it. The syllabus itself is in skill_syllabus.py.
SKILL_LEVELS = ("basic", "intermediate", "mastered")   # schema.sql has the same CHECK
SKILL_QUESTIONS_MAX = 99999     # most questions a player can type for one topic (schema.sql has the same limit)

# Community tab: posts like "X just beat Y in a duel!" from the players you follow (and your own),
# each with a congratulations button and comments. Practice-bot matches never make a post.
FEED_KINDS = ("duel_win", "league_up")   # kinds of post (schema.sql has no CHECK on this)
FEED_PAGE = 20                  # posts sent per request
FEED_KEEP_DAYS = 30             # older posts (with their cheers and comments) are deleted
FEED_COMMENT_MAX = 300          # longest comment (schema.sql has the same limit)
FEED_COMMENT_COOLDOWN = 3       # least seconds between two comments from one player
FEED_COMMENTS_PER_HOUR = 30     # most comments one player can write in an hour
FEED_COMMENTS_SHOWN = 100       # newest comments loaded under one post
FEED_NOTIFICATIONS = 30         # notifications listed

# Community tab, "players to follow": shown to a player who follows nobody yet. The suggestions are the
# most ACTIVE players: most duels in the last SUGGEST_DAYS days (against real players, not the bot),
# then whoever was seen most recently. A random SUGGEST_COUNT of the top SUGGEST_POOL are shown, so
# every newcomer isn't sent to the same few players.
SUGGEST_COUNT = 8
SUGGEST_POOL = 20
SUGGEST_DAYS = 7
SUGGEST_SEEN_DAYS = 30          # a player with no recent duel still counts if seen this recently

# Practice bot ("Vs. Bot" mode on the practice page): a computer opponent. Before each question
# it decides what it will answer and when; the answer is only submitted when somebody polls
# the duel (see advance), so nothing runs in the background. Its pace and accuracy follow
# the player's own history in that subject (bot_profile).
BOT_USERNAME = "PracticeBot"    # the one fixed row in users (is_bot = 1), made by schema.sql
BOT_MIN_SECONDS = QUESTION_LOCK_SECONDS + 2   # the bot never answers faster than this (after the duel lock) ...
BOT_MAX_SECONDS = 120           # ... or slower than this (a duel has no time limit per question)
BOT_DEFAULT_MEAN = 40           # pace (seconds, average and spread) for a player with too little history
BOT_DEFAULT_SD = 15
BOT_MIN_SAMPLES = 5             # answers needed before the player's own pace is used
BOT_PRIOR_ACCURACY = 0.5        # with little history the accuracy is pulled toward this, as if the
BOT_PRIOR_WEIGHT = 6            # player had already answered this many questions at that rate
BOT_PRACTICE_WEIGHT = 0.5       # a solo-practice answer counts half as much as a duel answer
BOT_MIN_P = 0.15                # the bot is never hopeless and never perfect
BOT_MAX_P = 0.95
BOT_QUESTION_WEIGHT = 0.6       # how strongly a question that is hard / easy for everybody moves the bot
BOT_QUESTION_MIN_ATTEMPTS = 10  # answers a question needs in solo practice before that counts
BOT_ELO_FACTOR = 0.25           # a bot match moves your rating by this share of what the same result would move it in a normal duel
BOT_ELO_DAILY_CAP = 50          # most rating points bot matches can ADD for one player in any 24 hours (stops rating farming; losses always count)
BOT_FORM_STEP = 0.05            # stronger / weaker after the player won / lost 2 of the last 3 bot duels

# Daily goal meters (home = online duels, practice page = solo practice) and the green activity
# calendars on the profile. Both count QUESTIONS SOLVED (answered correctly), and the two sources
# are counted separately. The day changes at midnight India time, like the daily challenge.
GOAL_STEPS = 10                 # milestones on the meter
GOAL_DUEL = 15                  # questions solved in duels per day to fill the home meter
GOAL_PRACTICE = 30              # questions solved in solo practice per day to fill the practice meter
# XP paid ONCE per day when a goal stage is reached: stage 1 (target/3), stage 2 (2*target/3) and
# stage 3 (the goal itself). Each list goes small -> big. It counts for the all-time and the weekly
# league XP. The most a player can get per day is the sum: duel 100, solo 65.
GOAL_STAGE_XP = {"duel": (23, 35, 69), "practice": (18, 23, 35)}
HEAT_WEEKS = 53                 # columns of the activity calendar (about one year)

# Daily challenge: one question a day, the same for every player. The day changes at
# midnight INDIA time. One attempt per player per day (schema.sql enforces it).
DAILY_XP = 58                   # XP for answering today's question correctly
DAILY_NO_REPEAT_DAYS = 365      # a question is not picked again within this many days
IST = timezone(timedelta(hours=5, minutes=30))   # India has no daylight saving: a fixed offset is enough

# Presence ("Online" / "Offline" on profiles and the leaderboard). A player is online if the
# site has heard from them in the last ONLINE_SECONDS. The time is saved at most every
# PRESENCE_WRITE_SECONDS, so the duel pages that poll every second don't write to the
# database every second. The pages ping every 30 seconds while the tab is visible.
ONLINE_SECONDS = 90
PRESENCE_WRITE_SECONDS = 30

# Duel invites (the "X is inviting you to a duel" popup). An invite is a row in duel_invites
# PLUS a private lobby (lobbies.invited = the invited player). Nothing runs in the background:
# every request that looks at an invite first settles it (ran out of time, or its lobby is gone).
INVITE_SECONDS = 90            # a pending invite stops counting after this long
INVITE_COOLDOWN_SECONDS = 3    # least time between two invites from one player (double clicks)
INVITE_DECLINE_LIMIT = 3       # this many of your invites declined in a row ...
INVITE_LOCK_SECONDS = 60       # ... and you can't send invites for this long
INVITE_POLL_MAX = 3            # most popups one poll returns (the newest ones)
INVITE_KEEP_DAYS = 3           # answered invites older than this are deleted (they are only history)

# No-login challenge links ("Get a challenge link" on the Challenge players page). A friend opens
# /c/<token>, types a short name and plays ONE duel as a temporary guest, with no account.
# Guest duels never pay XP, rating, streaks or feed posts to anybody (the host included), and the guest
# row (users.is_guest = 1) is deleted after GUEST_KEEP_HOURS. See the "challenge links" section of app.py.
GUEST_LINK_MINUTES = 30          # a link stops working this long after it was made (if nobody used it)
GUEST_NAME_MIN = 2               # the name a guest types: letters, numbers and _ only
GUEST_NAME_MAX = 12              # (the real username adds "_g" + 2 characters, so it stays under 20)
GUEST_DUELS_PER_BROWSER = 3      # how many guest duels one browser may start before it must sign up
GUEST_DUELS_PER_IP_PER_DAY = 10  # and how many one network (IP address) may start per day. Kept generous:
                                 # a school or a mobile network shares one address between many students
GUEST_KEEP_HOURS = 24            # guest rows older than this are deleted
GUEST_PROXIES = int(os.environ.get("GUEST_PROXIES", "0"))   # how many reverse proxies (nginx, Caddy...) sit in front of the app.
                                 # 0 = none: the IP is the connection's address. Set 1 behind nginx,
                                 # or every visitor looks like the same IP and the daily limit hits everybody
GUEST_RESERVED = ("admin", "moderator", "staff", "support", "practicebot", "jdual", "official")
# The ONLY pages a guest may open (Flask endpoint names = the function names below). Everything else
# sends the guest to the sign-up page, so a guest can't reach profiles, squads, the notebook, etc.
GUEST_ENDPOINTS = frozenset({
    "static", "guest_page", "guest_wait", "guest_status",
    "duel", "duel_state", "duel_answer", "duel_skip", "duel_report", "duel_react", "result",
    "avatar_image", "ping", "logout", "signup", "register", "login", "validatelogin", "index", "q",
    "google_start", "google_callback", "signup_complete", "privacy"})

# Referrals: a player shares /signup?ref=<their username>. When somebody signs up through it,
# BOTH get REFERRAL_XP. Referral XP counts for the all-time XP (leaderboard) but NOT for the
# weekly league XP: the league is for XP earned by playing, and this is the easiest XP to farm.
REFERRAL_XP = 87
REFERRAL_CAP = 10              # a player is paid for at most this many referrals; later ones are
                               # still recorded, but the inviter gets 0 XP (the new player still gets theirs)

# Leagues: Bronze to Diamond (tiers 1 to 5). Players move up or down once a week, by the XP
# they earned THAT week (users.league_xp). The week ends on Monday 00:00 India time.
# An admin opens the leagues one by one; nobody can move into a league that is closed,
# so the top OPEN league has nothing above it and its players simply stay.
LEAGUE_PROMOTE_SHARE = 0.20    # the top 20% of a league's active players move up ...
LEAGUE_DEMOTE_SHARE = 0.20     # ... and the bottom 20% move down
LEAGUE_MIN_ACTIVE = 5          # a league only moves anybody when this many players earned XP that week
LEAGUE_ORDER = "league_xp DESC, xp DESC, username"   # ties: more all-time XP first, then name
USERNAME_RE = re.compile(r"^[A-Za-z0-9_]{3,20}$")
# bcrypt only reads the first 72 BYTES of a password, and the bcrypt library now raises an error
# for anything longer (that would be a 500 page on signup and login). So longer ones are refused.
PASSWORD_MAX_BYTES = 72
# The only values the signup form may send in the "class" field. They must be the same as the
# option values in signup.html (profile.html also uses these three names).
GRADES = ("class11", "class12", "dropper")


def load_secret_key():
    """Secret key from the SECRET_KEY env var, else from a local .secret_key file."""
    key = os.environ.get("SECRET_KEY")
    if key:
        return key
    path = os.path.join(BASE_DIR, ".secret_key")
    if not os.path.exists(path):
        with open(path, "w") as f:
            f.write(os.urandom(32).hex())
    with open(path) as f:
        return f.read().strip()


app = Flask(__name__)
app.secret_key = load_secret_key()
# the session cookie is not sent along with requests started by other sites (helps
# against forged admin actions; the admin forms also carry a CSRF token)
app.config.update(SESSION_COOKIE_SAMESITE="Lax", SESSION_COOKIE_HTTPONLY=True,
                  SESSION_COOKIE_SECURE=os.environ.get("SESSION_COOKIE_SECURE", "0") == "1")
bcrypt = Bcrypt(app)

# "Continue with Google". Off (no button) until both environment variables are set.
GOOGLE_CLIENT_ID = os.environ.get("GOOGLE_CLIENT_ID", "")
GOOGLE_CLIENT_SECRET = os.environ.get("GOOGLE_CLIENT_SECRET", "")
GOOGLE_ENABLED = bool(GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET)
GOOGLE_PENDING_SECONDS = 15 * 60   # time to pick a username and class after Google sign-in
oauth = OAuth(app)
if GOOGLE_ENABLED:
    # sign-in only needs "openid" (Google's permanent id). The waitlist asks for "email" too, see waitlist_google.
    oauth.register("google", client_id=GOOGLE_CLIENT_ID, client_secret=GOOGLE_CLIENT_SECRET,
                   server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
                   client_kwargs={"scope": "openid"})
# One Socket.IO connection per open page replaces the old polling loops. The game state is
# still owned by the database: the server pushes a fresh snapshot when something changes.
# "threading" keeps the normal Flask/Werkzeug setup (no eventlet/gevent needed).
# ping_interval / ping_timeout: how fast a dead connection (closed app, lost signal) is noticed. The defaults
# (25 s + 20 s) left the opponent waiting about a minute before a forfeit; 8 s + 8 s notices within 16 s.
socketio = SocketIO(app, async_mode="threading", manage_session=True,
                    ping_interval=8, ping_timeout=8)


@app.before_request
def make_session_permanent():
    session.permanent = True


# The three colour themes: Default (the original dark slate with the yellow accent), Light (modern blue & white)
# and Night (modern black & white). A player cycles through them with the round button in the top bar. The
# colours themselves live in static/css/game.css ([data-theme="..."]); this list only says which names are
# allowed. A saved theme that is not listed is treated as Default, see check_account(), except the old cream
# Day key, which is mapped to Light (LEGACY_THEMES).
THEME_CHOICES = (
    ("default", "Default"),
    ("modern-blue-white", "Light"),
    ("modern-night", "Night"),
)
THEMES = {key for key, _ in THEME_CHOICES}
LEGACY_THEMES = {"modern-blue-cream": "modern-blue-white"}   # the old cream Day theme became blue & white
DEFAULT_THEME = "default"


def add_theme_column(conn):
    """Adds users.theme if the table does not have it yet (safe to call again)."""
    cols = [r["name"] for r in conn.execute("PRAGMA table_info(users)")]
    if "theme" not in cols:
        conn.execute("ALTER TABLE users ADD COLUMN theme TEXT NOT NULL DEFAULT 'default'")


AVATAR_SQL = ("CREATE TABLE IF NOT EXISTS avatar_images ("
              "username TEXT PRIMARY KEY, data BLOB NOT NULL, updated_at REAL NOT NULL)")


def add_avatar_schema(conn):
    """Profile pictures: users.avatar ('' = default picture, 'p:<slug>' = one of the ready-made
    pictures, 'c' = the player's own upload), users.avatar_v (goes up on every change, so browsers
    reload the new picture) and the table that holds the uploaded pictures. Safe to call again."""
    cols = [r["name"] for r in conn.execute("PRAGMA table_info(users)")]
    if "avatar" not in cols:
        conn.execute("ALTER TABLE users ADD COLUMN avatar TEXT NOT NULL DEFAULT ''")
    if "avatar_v" not in cols:
        conn.execute("ALTER TABLE users ADD COLUMN avatar_v INTEGER NOT NULL DEFAULT 0")
    conn.execute(AVATAR_SQL)


# No-login challenge links. guest_links: one row per link (token, host, the private lobby it opens, who took it).
# guest_usage: how many guest duels one network started today (the daily limit; the key is a hash, never the IP).
GUEST_LINKS_SQL = ("CREATE TABLE IF NOT EXISTS guest_links ("
                   "token TEXT PRIMARY KEY, host TEXT NOT NULL, lobby_id INTEGER NOT NULL, code TEXT NOT NULL, "
                   "created_at REAL NOT NULL, expires_at REAL NOT NULL, guest TEXT, used_at REAL)")
GUEST_USAGE_SQL = ("CREATE TABLE IF NOT EXISTS guest_usage ("
                   "ip_hash TEXT NOT NULL, day TEXT NOT NULL, count INTEGER NOT NULL DEFAULT 0, "
                   "PRIMARY KEY (ip_hash, day))")


def add_guest_schema(conn):
    """users.is_guest + the two guest tables. Safe to call again (check_schema and check_account both do)."""
    cols = [r["name"] for r in conn.execute("PRAGMA table_info(users)")]
    if cols and "is_guest" not in cols:
        conn.execute("ALTER TABLE users ADD COLUMN is_guest INTEGER NOT NULL DEFAULT 0")
    conn.execute(GUEST_LINKS_SQL)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_guest_links_lobby ON guest_links(lobby_id)")
    conn.execute(GUEST_USAGE_SQL)


@app.before_request
def check_account():
    """A banned or deleted account is logged out on its very next request. Also
    remembers (for this request only) whether the user is an admin and which theme they use."""
    g.is_admin = False
    g.is_guest = False
    g.theme = DEFAULT_THEME
    me = session.get("username")
    if not me or request.endpoint == "static":
        return
    now = time.time()
    with db() as conn:
        query = "SELECT banned, is_admin, is_guest, last_seen, theme FROM users WHERE username = ?"
        try:
            row = conn.execute(query, (me,)).fetchone()
        except sqlite3.OperationalError:          # users.theme / users.is_guest is missing (a fresh init_db.py ran): add it once
            add_theme_column(conn)
            add_guest_schema(conn)
            row = conn.execute(query, (me,)).fetchone()
        if row is not None and not row["banned"]:
            if row["last_seen"] is None or now - row["last_seen"] >= PRESENCE_WRITE_SECONDS:
                conn.execute("UPDATE users SET last_seen = ? WHERE username = ?", (now, me))
    if row is None or row["banned"]:
        session.clear()
        return
    g.is_admin = bool(row["is_admin"])
    g.is_guest = bool(row["is_guest"])
    saved = LEGACY_THEMES.get(row["theme"], row["theme"])
    g.theme = saved if saved in THEMES else DEFAULT_THEME


@app.context_processor
def inject_admin():
    """Templates get is_admin (show the Admin link only to admins), csrf_token(), and the
    player's colour theme (the pages write it on <html data-theme="...">)."""
    return {"is_admin": g.get("is_admin", False), "csrf_token": csrf_token,
            "theme": g.get("theme", DEFAULT_THEME), "theme_choices": THEME_CHOICES,
            "nav_tier": nav_tier, "google_enabled": GOOGLE_ENABLED}


def nav_tier():
    """Called by _nav.html (so only pages that show the menu pay for the lookup): the tier line
    in the top bar next to the player's name. See nav_tier_info."""
    username = session.get("username")
    if not username:
        return {"ranked": False}
    with db() as conn:
        return nav_tier_info(conn, username)


@app.context_processor
def inject_streak():
    """Templates get the logged-in user's streak (current, longest, active_today).
    Only runs for logged-in users; adds one query per request (not per template)."""
    username = session.get("username")
    if not username:
        return {"streak": None}
    with db() as conn:
        current, longest, active_today = get_streak(conn, username)
    return {"streak": {"current": current, "longest": longest, "active_today": active_today}}


@app.context_processor
def inject_streak():
    """Templates get the logged-in user's streak (current, longest, active_today).
    Only runs for logged-in users; adds one query per request (not per template)."""
    username = session.get("username")
    if not username:
        return {"streak": None}
    with db() as conn:
        current, longest, active_today = get_streak(conn, username)
    return {"streak": {"current": current, "longest": longest, "active_today": active_today}}


# ---------------------------------------------------------------- database
@contextmanager
def db():
    """Use as:  with db() as conn: ...
    Commits when the block ends normally, rolls back on an error,
    and ALWAYS closes the connection."""
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# Squad streak tables. activity_days = one row per player per day they finished an activity (it feeds the
# week calendar and the squad check). Members joined "before today" are the ones a squad needs today, so
# somebody who joins late in the day can't turn a finished day back into an unfinished one.
ACTIVITY_DAYS_SQL = ("CREATE TABLE IF NOT EXISTS activity_days ("
                     "username TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE, "
                     "day TEXT NOT NULL, PRIMARY KEY (username, day))")
SQUADS_SQL = ("CREATE TABLE IF NOT EXISTS squads ("
              "id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, created_by TEXT NOT NULL, "
              "current_streak INTEGER NOT NULL DEFAULT 0, longest_streak INTEGER NOT NULL DEFAULT 0, "
              "last_complete_date TEXT, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)")
SQUAD_MEMBERS_SQL = ("CREATE TABLE IF NOT EXISTS squad_members ("
                     "squad_id INTEGER NOT NULL REFERENCES squads(id) ON DELETE CASCADE, "
                     "username TEXT NOT NULL UNIQUE REFERENCES users(username) ON DELETE CASCADE, "
                     "joined_date TEXT NOT NULL, PRIMARY KEY (squad_id, username))")
SQUAD_INVITES_SQL = ("CREATE TABLE IF NOT EXISTS squad_invites ("
                     "id INTEGER PRIMARY KEY AUTOINCREMENT, "
                     "squad_id INTEGER NOT NULL REFERENCES squads(id) ON DELETE CASCADE, "
                     "from_user TEXT NOT NULL, "
                     "to_user TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE, "
                     "status TEXT NOT NULL DEFAULT 'pending' "
                     "CHECK (status IN ('pending', 'accepted', 'declined', 'expired')), "
                     "created_at REAL NOT NULL, responded_at REAL)")

BOT_ELO_SQL = ("CREATE TABLE IF NOT EXISTS bot_elo ("
               "id INTEGER PRIMARY KEY AUTOINCREMENT, lobby_id INTEGER NOT NULL UNIQUE, "
               "username TEXT NOT NULL, subject TEXT NOT NULL, rating_before REAL NOT NULL, "
               "rating_after REAL NOT NULL, delta_full INTEGER NOT NULL DEFAULT 0, "
               "finished_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)")

BOT_XP_SQL = ("CREATE TABLE IF NOT EXISTS bot_xp ("
              "id INTEGER PRIMARY KEY AUTOINCREMENT, lobby_id INTEGER NOT NULL UNIQUE, "
              "username TEXT NOT NULL, xp INTEGER NOT NULL DEFAULT 0 CHECK (xp >= 0), "
              "xp_full INTEGER NOT NULL DEFAULT 0 CHECK (xp_full >= 0), "
              "finished_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)")

PRACTICE_XP_SQL = ("CREATE TABLE IF NOT EXISTS practice_xp ("
                   "id INTEGER PRIMARY KEY AUTOINCREMENT, "
                   "session_id INTEGER NOT NULL UNIQUE REFERENCES practice_sessions(id) ON DELETE CASCADE, "
                   "username TEXT NOT NULL, xp INTEGER NOT NULL DEFAULT 0 CHECK (xp >= 0), "
                   "xp_full INTEGER NOT NULL DEFAULT 0 CHECK (xp_full >= 0), "
                   "finished_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)")

# "Clear all" on the profile's recent-runs list: the runs are NOT deleted (their XP rows, the charts, the
# activity calendar and the daily XP cap all depend on them), they are only hidden from the list.
# One row per player: every finished run with an id up to session_id is hidden.
PRACTICE_CLEARED_SQL = ("CREATE TABLE IF NOT EXISTS practice_history_cleared ("
                        "username TEXT PRIMARY KEY, session_id INTEGER NOT NULL)")

# Same for the "Clear all" on the recent duels list: one row per player, every duel with an id up to
# duel_id is hidden from THEIR list only (the duel itself, its XP, Elo and the charts stay).
DUEL_CLEARED_SQL = ("CREATE TABLE IF NOT EXISTS duel_history_cleared ("
                    "username TEXT PRIMARY KEY, duel_id INTEGER NOT NULL)")

# One row per goal stage paid. UNIQUE (username, kind, day, stage) is what stops a stage from being
# paid twice, even if two requests finish a duel / run at the same moment.
GOAL_REWARD_SQL = ("CREATE TABLE IF NOT EXISTS goal_rewards ("
                   "id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT NOT NULL, "
                   "kind TEXT NOT NULL CHECK (kind IN ('duel', 'practice')), "
                   "day TEXT NOT NULL, stage INTEGER NOT NULL CHECK (stage BETWEEN 1 AND 3), "
                   "xp INTEGER NOT NULL CHECK (xp >= 0), "
                   "paid_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, "
                   "UNIQUE (username, kind, day, stage))")
# `seen` = 1 once the reward window ("Goal reached") was shown for that stage, so it pops up only the FIRST time.
GOAL_REWARD_SEEN_SQL = "ALTER TABLE goal_rewards ADD COLUMN seen INTEGER NOT NULL DEFAULT 0"

# The red flag on the result page: a player says a question (usually its answer key) is wrong.
# Created here by itself like bot_xp / practice_xp, and also in database/schema.sql for init_db.py.
QUESTION_REPORTS_SQL = ("CREATE TABLE IF NOT EXISTS question_reports ("
                        "id INTEGER PRIMARY KEY AUTOINCREMENT, "
                        "question_id INTEGER NOT NULL REFERENCES questions(id) ON DELETE CASCADE, "
                        "username TEXT NOT NULL, "
                        "status TEXT NOT NULL DEFAULT 'new' CHECK (status IN ('new', 'reviewed', 'dismissed')), "
                        "reviewed_by TEXT, reviewed_at TEXT, "
                        "created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, "
                        "UNIQUE (question_id, username))")

# The waitlist: one row per email (NOCASE: A@x.com and a@x.com are the same person). ip_hash is the same
# unreadable hash the guest limit uses, never the address itself. Also created on first use, see waitlist_db().
WAITLIST_SQL = ("CREATE TABLE IF NOT EXISTS waitlist ("
                "id INTEGER PRIMARY KEY AUTOINCREMENT, "
                "email TEXT NOT NULL UNIQUE COLLATE NOCASE, "
                "grade TEXT, ip_hash TEXT, "
                "created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)")


def add_notebooks_schema(conn):
    """Named notebooks: a notebooks table and notebook_entries.notebook_id. Added here by itself,
    no init_db.py needed. Old entries (no notebook yet) land in each player's first notebook."""
    conn.execute("CREATE TABLE IF NOT EXISTS notebooks ("
                 "id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT NOT NULL, name TEXT NOT NULL, "
                 "created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, UNIQUE (username, name))")
    ecols = [r["name"] for r in conn.execute("PRAGMA table_info(notebook_entries)")]
    if ecols and "notebook_id" not in ecols:
        conn.execute("ALTER TABLE notebook_entries ADD COLUMN notebook_id INTEGER")


def _slot_plan(raw):
    """What the one-time 'lobbies hold up to LOBBY_MAX_QUESTIONS questions' upgrade still has to do:
    (tables whose CHECK must be widened [(name, new CREATE sql)], columns to add {table: [defs]}).
    Both empty = the database is already up to date (or too old: check_schema says so)."""
    tables = {r["name"]: (r["sql"] or "") for r in raw.execute("SELECT name, sql FROM sqlite_master WHERE type = 'table'")}
    if "lobbies" not in tables:
        return [], {}, tables
    lcols = [r["name"] for r in raw.execute("PRAGMA table_info(lobbies)")]
    if "q6_id" not in lcols or "cur_q" not in lcols:
        return [], {}, tables                        # an old table: check_schema tells the owner to run init_db.py
    count_pat = r"(num_questions\s+BETWEEN\s+1\s+AND\s+)(\d+)"
    slot_pat = r"(q_no\s+BETWEEN\s+1\s+AND\s+)(\d+)"
    todo = []
    for name, pat, limit in (("lobbies", count_pat, LOBBY_MAX_QUESTIONS), ("duel_invites", count_pat, LOBBY_MAX_QUESTIONS),
                             ("answers", slot_pat, MAX_SLOTS), ("bot_plans", slot_pat, MAX_SLOTS)):
        sql = tables.get(name)
        m = re.search(pat, sql, re.I) if sql else None
        if m and int(m.group(2)) != limit:
            todo.append((name, re.sub(pat, lambda mm: mm.group(1) + str(limit), sql, count=1, flags=re.I)))
    add = {}
    have = set(lcols)
    defs = []
    for i in range(7, MAX_SLOTS + 1):
        defs += [(f"q{i}_id", f"q{i}_id INTEGER REFERENCES questions(id)"),
                 (f"w{i}_id", f"w{i}_id TEXT REFERENCES users(username) ON DELETE SET NULL"),
                 (f"sk{i}", f"sk{i} INTEGER NOT NULL DEFAULT 0")]
    defs.append(("mode", "mode TEXT NOT NULL DEFAULT 'normal'"))      # 'normal' (image questions) or 'formula' (Formula rapid fire)
    defs.append(("chapters", "chapters TEXT"))        # chosen chapters (JSON list); NULL = settings were not chosen by a player
    add["lobbies"] = [d for c, d in defs if c not in have]
    if "duel_invites" in tables:
        icols = {r["name"] for r in raw.execute("PRAGMA table_info(duel_invites)")}
        add["duel_invites"] = [] if "chapters" in icols else ["chapters TEXT"]
    add = {t: v for t, v in add.items() if v}
    return todo, add, tables


def widen_lobby_slots():
    """One-time, automatic: let a lobby hold LOBBY_MAX_QUESTIONS (10) real questions + the spare.
    SQLite cannot change a CHECK, so lobbies / duel_invites / answers / bot_plans are rebuilt (same rows,
    same ids), and the new q7_id..q11_id / w / sk columns and `chapters` are added. Runs inside ONE
    transaction (all or nothing) and first saves a copy of the database next to it. Does nothing when
    the database is already up to date, so it is safe to run on every start."""
    raw = sqlite3.connect(DB_PATH, timeout=30, isolation_level=None)
    raw.row_factory = sqlite3.Row
    try:
        todo, add, _ = _slot_plan(raw)
        if not todo and not add:
            return
        backup = DB_PATH + ".before-slots.bak"
        if not os.path.exists(backup):
            dst = sqlite3.connect(backup)
            raw.backup(dst)
            dst.close()
        raw.execute("PRAGMA foreign_keys = OFF")          # required for the rebuild (see sqlite.org/lang_altertable.html)
        raw.execute("BEGIN IMMEDIATE")
        try:
            todo, add, tables = _slot_plan(raw)           # again, now that we hold the write lock
            for name, new_sql in todo:
                cols = ", ".join(r["name"] for r in raw.execute(f"PRAGMA table_info({name})"))
                seq = (raw.execute("SELECT seq FROM sqlite_sequence WHERE name = ?", (name,)).fetchone()
                       if "sqlite_sequence" in tables else None)
                extras = [r["sql"] for r in raw.execute(
                    "SELECT sql FROM sqlite_master WHERE tbl_name = ? AND type IN ('index', 'trigger') "
                    "AND sql IS NOT NULL", (name,))]
                tmp = name + "_new"
                create = re.sub(r"^\s*CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?\S+?\s*\(", f"CREATE TABLE {tmp} (",
                                new_sql, count=1, flags=re.I)
                assert create != new_sql, "could not rename " + name
                raw.execute(create)
                raw.execute(f"INSERT INTO {tmp} ({cols}) SELECT {cols} FROM {name}")
                raw.execute(f"DROP TABLE {name}")
                raw.execute(f"ALTER TABLE {tmp} RENAME TO {name}")
                for extra in extras:
                    raw.execute(extra)
                if seq is not None:                       # AUTOINCREMENT ids must never be reused (duels / invites point at them)
                    cur = raw.execute("UPDATE sqlite_sequence SET seq = MAX(seq, ?) WHERE name = ?", (seq[0], name))
                    if cur.rowcount == 0:
                        raw.execute("INSERT INTO sqlite_sequence (name, seq) VALUES (?, ?)", (name, seq[0]))
            for table, defs in add.items():
                for d in defs:
                    raw.execute(f"ALTER TABLE {table} ADD COLUMN {d}")
            raw.execute("COMMIT")
        except Exception:
            raw.execute("ROLLBACK")
            raise
    finally:
        raw.close()


def add_duel_mode_column(conn):
    """duels.mode: 'normal' or 'formula' (Formula rapid fire). Added by itself at start-up, no init_db.py needed."""
    cols = [r[1] for r in conn.execute("PRAGMA table_info(duels)")]
    if cols and "mode" not in cols:
        conn.execute("ALTER TABLE duels ADD COLUMN mode TEXT NOT NULL DEFAULT 'normal'")


# Doubles tables. Made by check_schema() at start-up (CREATE TABLE IF NOT EXISTS), no init_db.py needed.
#   doubles_invites        "play with a teammate": an invite that also shows up in the invite popup
#   doubles_queue          one row per search: size 1 = a player alone, size 2 = two friends queuing together
#   doubles_queue_members  who is in a search (and when each one's waiting page was last seen)
#   doubles_matches        a 2v2 duel; question_ids = JSON list; cur_q / q_started / q_ended run like a 1v1 lobby
#   doubles_players        the four players, their team (A / B) and, once finished, correct answers + XP
#   doubles_picks          each player's CURRENT pick for a question (what shows yellow)
#   doubles_team_q         a team's locked answer for a question (+ the teammates' disagreement counter)
#   doubles_chat           team chat: every message belongs to ONE team and only that team's two players can get it
#   doubles_away           who left the tab on a question that their team lost for it (+ the team that got the point, if any)
#   doubles_reactions      quick reactions (emoji / preset messages): shown to all four players, on the sender's picture
#   doubles_reports        a player reporting one of the other three players of the match (admin page: Flags overview)
DOUBLES_SQL = (
    """CREATE TABLE IF NOT EXISTS doubles_invites (
         id INTEGER PRIMARY KEY AUTOINCREMENT, from_user TEXT NOT NULL, to_user TEXT NOT NULL,
         subject TEXT NOT NULL, syllabus TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending',
         queue_id INTEGER, from_seen REAL NOT NULL, created_at REAL NOT NULL, expires_at REAL NOT NULL,
         responded_at REAL)""",
    """CREATE TABLE IF NOT EXISTS doubles_queue (
         id INTEGER PRIMARY KEY AUTOINCREMENT, subject TEXT NOT NULL, syllabus TEXT NOT NULL,
         size INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'waiting', match_code TEXT, note TEXT,
         created_at REAL NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS doubles_queue_members (
         queue_id INTEGER NOT NULL, username TEXT NOT NULL, seen REAL NOT NULL,
         PRIMARY KEY (queue_id, username))""",
    """CREATE TABLE IF NOT EXISTS doubles_matches (
         id INTEGER PRIMARY KEY AUTOINCREMENT, code TEXT NOT NULL UNIQUE, subject TEXT NOT NULL,
         syllabus TEXT NOT NULL, num_questions INTEGER NOT NULL, question_ids TEXT NOT NULL,
         status TEXT NOT NULL DEFAULT 'playing', cur_q INTEGER NOT NULL DEFAULT 1, q_started REAL NOT NULL,
         q_ended REAL, winner_team TEXT, finish_reason TEXT, finished_at REAL, created_at REAL NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS doubles_players (
         match_id INTEGER NOT NULL, username TEXT NOT NULL, team TEXT NOT NULL, seen REAL NOT NULL,
         correct INTEGER NOT NULL DEFAULT 0, xp INTEGER NOT NULL DEFAULT 0,
         PRIMARY KEY (match_id, username))""",
    """CREATE TABLE IF NOT EXISTS doubles_picks (
         match_id INTEGER NOT NULL, q_no INTEGER NOT NULL, username TEXT NOT NULL, choice TEXT NOT NULL,
         picked_at REAL NOT NULL, PRIMARY KEY (match_id, q_no, username))""",
    """CREATE TABLE IF NOT EXISTS doubles_team_q (
         match_id INTEGER NOT NULL, q_no INTEGER NOT NULL, team TEXT NOT NULL, choice TEXT,
         is_correct INTEGER, locked_at REAL, mismatch_at REAL, mismatches INTEGER NOT NULL DEFAULT 0,
         PRIMARY KEY (match_id, q_no, team))""",
    """CREATE TABLE IF NOT EXISTS doubles_chat (
         id INTEGER PRIMARY KEY AUTOINCREMENT, match_id INTEGER NOT NULL, team TEXT NOT NULL,
         username TEXT NOT NULL, body TEXT NOT NULL, created_at REAL NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS doubles_reactions (
         id INTEGER PRIMARY KEY AUTOINCREMENT, match_id INTEGER NOT NULL, username TEXT NOT NULL,
         reaction TEXT NOT NULL, created_at REAL NOT NULL)""",
    "CREATE INDEX IF NOT EXISTS idx_dbl_reactions ON doubles_reactions(match_id, username, id)",
    """CREATE TABLE IF NOT EXISTS doubles_reports (
         id INTEGER PRIMARY KEY AUTOINCREMENT, match_id INTEGER NOT NULL, reporter TEXT NOT NULL, target TEXT NOT NULL,
         relation TEXT NOT NULL, reason TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'new',
         reviewed_by TEXT, reviewed_at TEXT, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
         UNIQUE (match_id, reporter, target))""",
    "CREATE INDEX IF NOT EXISTS idx_dbl_reports_target ON doubles_reports(target, status)",
    """CREATE TABLE IF NOT EXISTS doubles_away (
         match_id INTEGER NOT NULL, q_no INTEGER NOT NULL, username TEXT NOT NULL, team TEXT NOT NULL,
         point_team TEXT, PRIMARY KEY (match_id, q_no, username))""",
    "CREATE INDEX IF NOT EXISTS idx_dbl_chat ON doubles_chat(match_id, team, id)",
    "CREATE INDEX IF NOT EXISTS idx_dbl_queue_pool ON doubles_queue(status, subject, syllabus)",
    "CREATE INDEX IF NOT EXISTS idx_dbl_players_user ON doubles_players(username)",
    "CREATE INDEX IF NOT EXISTS idx_dbl_invites_to ON doubles_invites(to_user, status)",
)


def add_doubles_schema(conn):
    """The doubles tables (safe to call again)."""
    for sql in DOUBLES_SQL:
        conn.execute(sql)
    cols = [r["name"] for r in conn.execute("PRAGMA table_info(doubles_players)")]
    for col, kind in (("elo_before", "INTEGER"), ("elo_after", "INTEGER"),    # the rating before / after the match
                      ("away_since", "REAL")):                                # when this player's tab was hidden (NULL = visible)
        if col not in cols:                                                   # (all added by themselves)
            conn.execute("ALTER TABLE doubles_players ADD COLUMN %s %s" % (col, kind))


def add_google_schema(conn):
    """users.google_sub: Google's permanent id for the account (NULL = password account). Safe to call again."""
    cols = [r["name"] for r in conn.execute("PRAGMA table_info(users)")]
    if cols and "google_sub" not in cols:
        conn.execute("ALTER TABLE users ADD COLUMN google_sub TEXT")
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_users_google_sub ON users(google_sub)")


SKILL_PROGRESS_SQL = (
    "CREATE TABLE IF NOT EXISTS skill_progress ("
    "username TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE, "
    "node_id TEXT NOT NULL, "                      # a topic id from skill_syllabus.py, for example 11m-sets-power-set
    "questions INTEGER NOT NULL DEFAULT 0 CHECK (questions >= 0 AND questions <= 99999), "
    "level TEXT NOT NULL DEFAULT 'basic' CHECK (level IN ('basic', 'intermediate', 'mastered')), "
    "unlocked_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, "
    "updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, "
    "PRIMARY KEY (username, node_id))")


def add_skill_schema(conn):
    """The Skill Tree tables (safe to call again). Only UNLOCKED topics have a row; a locked topic has none."""
    conn.execute(SKILL_PROGRESS_SQL)
    # who has already closed the first-visit note of the Skill Tree page
    conn.execute("CREATE TABLE IF NOT EXISTS skill_intro_seen ("
                 "username TEXT PRIMARY KEY REFERENCES users(username) ON DELETE CASCADE)")


def check_schema():
    """Stop with a clear message if the lobbies table is from the old version."""
    widen_lobby_slots()              # lobbies hold up to LOBBY_MAX_QUESTIONS questions: upgrades an older database by itself
    advanced.upgrade(DB_PATH)        # JEE Advanced: questions.level / answer_type and answers that are not only a-d (backup first)
    with db() as conn:
        add_duel_mode_column(conn)   # duels.mode (normal / formula)
        add_theme_column(conn)       # the colour theme column is added here by itself, no init_db.py needed
        add_avatar_schema(conn)      # so are the profile picture columns and table
        add_guest_schema(conn)       # and the no-login challenge link tables + users.is_guest
        add_google_schema(conn)      # and users.google_sub for Google sign-in
        add_notebooks_schema(conn)   # so are the named notebooks
        add_doubles_schema(conn)     # and the doubles (2v2) tables
        add_skill_schema(conn)       # and the Skill Tree table
        conn.execute(BOT_XP_SQL)     # (old: bot matches used to pay XP; nothing writes to it any more)
        conn.execute(BOT_ELO_SQL)    # the table that records each bot match's rating change
        conn.execute("CREATE INDEX IF NOT EXISTS idx_bot_elo_user ON bot_elo(username, finished_at)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_bot_xp_user ON bot_xp(username, finished_at)")
        conn.execute(PRACTICE_XP_SQL)  # and the one that records solo-practice XP
        conn.execute("CREATE INDEX IF NOT EXISTS idx_practice_xp_user "
                     "ON practice_xp(username, finished_at)")
        conn.execute(PRACTICE_CLEARED_SQL)  # and the one behind "Clear all" in the recent runs list
        conn.execute(DUEL_CLEARED_SQL)      # and the one behind "Clear all" in the recent duels list
        conn.execute(GOAL_REWARD_SQL)  # and the one that records daily goal-stage XP
        conn.execute(ACTIVITY_DAYS_SQL)      # squad streak: the days each player was active (week calendar)
        conn.execute(SQUADS_SQL)
        conn.execute(SQUAD_MEMBERS_SQL)
        conn.execute(SQUAD_INVITES_SQL)
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_squad_invite_open "
                     "ON squad_invites(squad_id, to_user) WHERE status = 'pending'")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_squad_invite_to ON squad_invites(to_user, status)")
        backfill_activity_days(conn)
        if "seen" not in [r["name"] for r in conn.execute("PRAGMA table_info(goal_rewards)")]:
            conn.execute(GOAL_REWARD_SEEN_SQL)                       # added by itself, no init_db.py needed
            conn.execute("UPDATE goal_rewards SET seen = 1")         # rewards from before this feature do not pop up
        conn.execute(QUESTION_REPORTS_SQL)   # and the table behind the result page's red flag
        conn.execute("CREATE INDEX IF NOT EXISTS idx_qreports_status ON question_reports(status, id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_qreports_question ON question_reports(question_id)")
        conn.execute(WAITLIST_SQL)           # and the table behind the waitlist page
        cols = [r["name"] for r in conn.execute("PRAGMA table_info(lobbies)")]
        duel_cols = [r["name"] for r in conn.execute("PRAGMA table_info(duels)")]
        q_cols = [r["name"] for r in conn.execute("PRAGMA table_info(questions)")]
        flag_cols = [r["name"] for r in conn.execute("PRAGMA table_info(cheat_flags)")]
        user_cols = [r["name"] for r in conn.execute("PRAGMA table_info(users)")]
        ps_cols = [r["name"] for r in conn.execute("PRAGMA table_info(practice_sessions)")]
        if ps_cols and "unopened_count" not in ps_cols:   # added by itself, no init_db.py needed
            conn.execute("ALTER TABLE practice_sessions ADD COLUMN unopened_count INTEGER NOT NULL DEFAULT 0")
        pa_cols = [r["name"] for r in conn.execute("PRAGMA table_info(practice_answers)")]
        if pa_cols and "opened" not in pa_cols:      # added by itself, no init_db.py needed
            conn.execute("ALTER TABLE practice_answers ADD COLUMN opened INTEGER NOT NULL DEFAULT 0")
            conn.execute("UPDATE practice_answers SET opened = 1")   # runs from before this: unchanged
        # One-time fix for runs finished before "opened" was tracked: an unanswered question with 0 seconds
        # on it was never opened (time is saved whenever you leave a question). Then the counts are redone.
        conn.execute("CREATE TABLE IF NOT EXISTS schema_flags (name TEXT PRIMARY KEY)")
        if not conn.execute("SELECT 1 FROM schema_flags WHERE name = 'practice_unopened_backfill'").fetchone():
            conn.execute("UPDATE practice_answers SET opened = 0 WHERE choice IS NULL AND time_spent = 0 "
                         "AND session_id IN (SELECT id FROM practice_sessions WHERE status = 'finished')")
            conn.execute("""UPDATE practice_sessions SET
                   skipped_count = (SELECT COUNT(*) FROM practice_answers pa
                                    WHERE pa.session_id = practice_sessions.id AND pa.choice IS NULL AND pa.opened = 1),
                   unopened_count = (SELECT COUNT(*) FROM practice_answers pa
                                     WHERE pa.session_id = practice_sessions.id AND pa.choice IS NULL AND pa.opened = 0)
                   WHERE status = 'finished'""")
            conn.execute("INSERT INTO schema_flags (name) VALUES ('practice_unopened_backfill')")
        tables = [r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        no_grade = (conn.execute("SELECT COUNT(*) FROM questions WHERE grade IS NULL").fetchone()[0]
                    if "grade" in q_cols else 0)
    if "cur_q" not in cols or "skips_used" not in cols or f"q{MAX_SLOTS}_id" not in cols:
        raise SystemExit("\nYour lobbies table is out of date.\n"
                         "Stop the app and run:  python init_db.py --reset-games\n")
    # CREATE TABLE IF NOT EXISTS never changes an old table, and the old CHECKs (question slot 1-4,
    # up to 3 questions) would reject a 5-question duel half way through. Look at the table text.
    with db() as conn:
        table_sql = {r["name"]: " ".join((r["sql"] or "").lower().split())
                     for r in conn.execute("SELECT name, sql FROM sqlite_master WHERE type = 'table' "
                                           "AND name IN ('lobbies', 'answers', 'bot_plans')")}
    if (f"check (num_questions between 1 and {LOBBY_MAX_QUESTIONS})" not in table_sql.get("lobbies", "")
            or f"q_no between 1 and {MAX_SLOTS}" not in table_sql.get("answers", "")
            or f"q_no between 1 and {MAX_SLOTS}" not in table_sql.get("bot_plans", "")):
        raise SystemExit("\nYour lobbies / answers tables still allow only the old number of questions.\n"
                         "Stop the app and run:  python init_db.py --reset-games\n")
    if "duels" not in tables:
        raise SystemExit("\nThe duels (history) table is missing.\n"
                         "Stop the app and run:  python init_db.py\n")
    if ("host_away_since" not in cols or "cheat_flags" not in tables or "answer_times" not in tables
            or "reporter" not in flag_cols or "detail" not in flag_cols):
        raise SystemExit("\nThe anti-cheating columns/table are missing.\n"
                         "Stop the app and run:  python init_db.py\n")
    if ("is_admin" not in user_cols or "banned" not in user_cols or "admin_log" not in tables
            or "status" not in flag_cols or "code" not in duel_cols):
        raise SystemExit("\nThe admin page columns/table are missing.\n"
                         "Stop the app and run:  python init_db.py\n")
    if "practice_sessions" not in tables or "practice_answers" not in tables:
        raise SystemExit("\nThe solo practice tables are missing.\n"
                         "Stop the app and run:  python init_db.py\n")
    if "duel_reactions" not in tables:
        raise SystemExit("\nThe quick-reactions table is missing.\n"
                         "Stop the app and run:  python init_db.py\n")
    if "follows" not in tables:
        raise SystemExit("\nThe follows (friends) table is missing.\n"
                         "Stop the app and run:  python init_db.py\n")
    if "daily_challenges" not in tables or "daily_attempts" not in tables:
        raise SystemExit("\nThe daily challenge tables are missing.\n"
                         "Stop the app and run:  python init_db.py\n")
    if ("league" not in user_cols or "league_xp" not in user_cols or "leagues" not in tables
            or "league_state" not in tables or "league_history" not in tables):
        raise SystemExit("\nThe leagues columns/tables are missing.\n"
                         "Stop the app and run:  python init_db.py\n")
    if "referrals" not in tables:
        raise SystemExit("\nThe referrals table is missing.\n"
                         "Stop the app and run:  python init_db.py\n")
    if not {"feed_events", "feed_cheers", "feed_comments", "feed_state"} <= set(tables):
        raise SystemExit("\nThe community feed tables are missing.\n"
                         "Stop the app and run:  python init_db.py\n")
    if "notebook_entries" not in tables:
        raise SystemExit("\nThe mistakes notebook table is missing.\n"
                         "Stop the app and run:  python init_db.py\n")
    if ("invited" not in cols or "invite_declines" not in user_cols
            or "invite_locked_until" not in user_cols or "duel_invites" not in tables):
        raise SystemExit("\nThe duel invites columns/table are missing.\n"
                         "Stop the app and run:  python init_db.py\n")
    if "is_bot" not in user_cols or "bot_plans" not in tables:
        raise SystemExit("\nThe practice bot column/table are missing.\n"
                         "Stop the app and run:  python init_db.py\n")
    if "ratings" not in tables or "host_elo_after" not in duel_cols:
        raise SystemExit("\nThe Elo rating table/columns are missing.\n"
                         "Stop the app and run:  python init_db.py\n")
    missing = []
    if "grade" not in q_cols:
        missing.append("ALTER TABLE questions ADD COLUMN grade INTEGER;   "
                       "(then run: python putq.py)")
    if "syllabus" not in cols:
        missing.append("ALTER TABLE lobbies ADD COLUMN syllabus TEXT NOT NULL DEFAULT 'JE';")
    if "syllabus" not in duel_cols:
        missing.append("ALTER TABLE duels ADD COLUMN syllabus TEXT NOT NULL DEFAULT 'JE';")
    if missing:
        raise SystemExit("\nThe database is missing the syllabus columns. Stop the app and run:\n  "
                         + "\n  ".join(missing) + "\n")
    if no_grade:
        print(f"WARNING: {no_grade} questions have no grade. They will only appear in "
              "full-syllabus (JE) lobbies. Run: python putq.py")


def is_online(last_seen):
    """True if the site heard from this player within the last ONLINE_SECONDS. Uses the
    server's clock only, so a wrong clock on somebody's phone can't change it."""
    return last_seen is not None and time.time() - last_seen < ONLINE_SECONDS


def login_required(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        if "username" not in session:
            if request.path.startswith("/api/"):
                return jsonify(error="not logged in"), 401
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return wrapper


# ---------------------------------------------------------------- accounts
def create_user(username, password, grade):
    password_hash = bcrypt.generate_password_hash(password).decode("utf-8")
    try:
        with db() as conn:
            conn.execute(
                "INSERT INTO users (username, password_hash, grade) VALUES (?, ?, ?)",
                (username, password_hash, grade),
            )
        return True
    except sqlite3.IntegrityError:
        return False


# ---------------------------------------------------------------- referrals
def apply_referral(conn, new_user, ref):
    """Record that new_user signed up through ref's link and pay both players.
    Returns True if it was recorded. An unknown, banned or own name is simply ignored."""
    if not ref or ref.lower() == new_user.lower():
        return False
    inviter = conn.execute("SELECT 1 FROM users WHERE username = ? AND banned = 0", (ref,)).fetchone()
    if inviter is None:
        return False
    # ONE statement decides the inviter's XP, so two signups at the same moment can't both
    # squeeze past the cap. The cap counts every paid referral, also of accounts that were
    # banned or deleted later, so removing fake accounts doesn't open new slots.
    cur = conn.execute(
        """INSERT OR IGNORE INTO referrals (referrer, referred, referrer_xp, referred_xp)
           SELECT :ref, :new,
                  CASE WHEN (SELECT COUNT(*) FROM referrals WHERE referrer = :ref AND referrer_xp > 0) < :cap
                       THEN :xp ELSE 0 END,
                  :xp""",
        {"ref": ref, "new": new_user, "cap": REFERRAL_CAP, "xp": REFERRAL_XP})
    if cur.rowcount != 1:               # this account was already referred (UNIQUE referred)
        return False
    paid = conn.execute("SELECT referrer_xp FROM referrals WHERE referred = ?", (new_user,)).fetchone()[0]
    add_xp(conn, ref, paid, league=False)                  # add_xp ignores 0
    add_xp(conn, new_user, REFERRAL_XP, league=False)
    return True


def invite_info(conn, me):
    """What the "bring a friend" block shows: the player's own link and how it has done.
    Banned and deleted players are not counted (like the follower counts)."""
    row = conn.execute(
        """SELECT COUNT(*) AS friends, COALESCE(SUM(r.referrer_xp), 0) AS xp
           FROM referrals r JOIN users u ON u.username = r.referred
           WHERE r.referrer = ? AND u.banned = 0""", (me,)).fetchone()
    paid = conn.execute("SELECT COUNT(*) FROM referrals WHERE referrer = ? AND referrer_xp > 0",
                        (me,)).fetchone()[0]
    link = url_for("signup", ref=me, _external=True, _scheme="https")
    return {"link": link, "reward": REFERRAL_XP,
            "friends": row["friends"], "xp_earned": row["xp"],
            "cap": REFERRAL_CAP, "capped": paid >= REFERRAL_CAP}


@app.route("/")
def index():
    if "username" in session:
        return redirect(url_for("home"))
    if WAITLIST_MODE:
        return waitlist_page()
    return redirect(url_for("q"))


@app.route("/q")
def q():
    if WAITLIST_MODE:
        return waitlist_page()
    return render_template("question.html")


# ---------------------------------------------------------------- waitlist
# While WAITLIST_MODE is True: the home page is templates/waitlist.html (the landing page with an email form),
# and the four sign-up / log-in endpoints are closed. The only way to join is "Continue with Google". GET /admin/waitlist.csv
# (admins only) downloads the list. Nothing else about the app changes, and WAITLIST_MODE = False turns it all off.
@app.before_request
def waitlist_gate():
    """In waitlist mode sign up and log in lead back to the waitlist, unless this browser used the bypass link."""
    if not WAITLIST_MODE or request.endpoint not in WAITLIST_CLOSED_ENDPOINTS:
        return None
    if session.get("waitlist_bypass"):
        return None
    if request.endpoint == "google_callback" and session.get("waitlist_google"):
        return None      # coming back from "join the waitlist with Google": that branch never logs anyone in
    sent = request.args.get("bypass", "")
    if WAITLIST_BYPASS_KEY and sent and hmac.compare_digest(sent.encode("utf-8"), WAITLIST_BYPASS_KEY.encode("utf-8")):
        session["waitlist_bypass"] = True
        return None
    return redirect(url_for("index"))


def waitlist_page(error=None, status=200):
    """Renders waitlist.html. ?joined=1 (set after a successful signup) swaps the form for a thank-you."""
    with db() as conn:
        conn.execute(WAITLIST_SQL)
        count = conn.execute("SELECT COUNT(*) FROM waitlist").fetchone()[0]
    return render_template("waitlist.html", error=error, joined=request.args.get("joined") == "1",
                           count=count if count >= WAITLIST_SHOW_COUNT_FROM else None,
                           min_q=MIN_QUESTIONS, max_q=MAX_QUESTIONS), status


@app.route("/waitlist/google", methods=["POST"])
def waitlist_google():
    if not WAITLIST_MODE or not GOOGLE_ENABLED:
        return redirect(url_for("index"))
    session["waitlist_google"] = True
    return google_redirect(scope="openid email")


def add_to_waitlist(email):
    """Stores one email from Google and returns the page to show."""
    if len(email) > WAITLIST_EMAIL_MAX or not EMAIL_RE.match(email):
        return waitlist_page("Google didn't send a usable email. Try another account.", 400)
    key = ip_key()
    # Behind nginx without GUEST_PROXIES=1 every visitor looks like 127.0.0.1: then the daily limit would block
    # everybody after a few signups, so it is skipped for a loopback address.
    limited = client_ip() not in ("127.0.0.1", "::1")
    with db() as conn:
        conn.execute(WAITLIST_SQL)
        if limited:
            today = conn.execute("SELECT COUNT(*) FROM waitlist WHERE ip_hash = ? AND created_at >= datetime('now', '-1 day')",
                                 (key,)).fetchone()[0]
            if today >= WAITLIST_PER_IP_PER_DAY:
                return waitlist_page("Too many signups from this network today. Try again tomorrow.", 429)
        # INSERT OR IGNORE: an email that is already on the list gets the same thank-you (nobody can use this
        # form to find out who has signed up)
        conn.execute("INSERT OR IGNORE INTO waitlist (email, ip_hash) VALUES (?, ?)", (email, key))
    return redirect(url_for("index", joined="1"))


def signup_page(error=None):
    """Renders signup.html. For a visitor who came through a referral link the template also
    gets invited_by (the inviter's name) and referral_xp, to show "X invited you"."""
    invited_by = None
    ref = session.get("ref")
    if ref:
        with db() as conn:
            row = conn.execute("SELECT username FROM users WHERE username = ? AND banned = 0",
                               (ref,)).fetchone()
        invited_by = row["username"] if row else None
    context = {"invited_by": invited_by, "referral_xp": REFERRAL_XP}
    if error:
        context["error"] = error
    return render_template("signup.html", **context)


@app.route("/signup")
def signup():
    ref = request.args.get("ref", "").strip()
    if USERNAME_RE.match(ref):          # remember who invited this visitor (checked again in register)
        session["ref"] = ref
    return signup_page()


@app.route("/register", methods=["POST"])
def register():
    username = request.form.get("username", "").strip()
    password = request.form.get("password", "")
    grade = request.form.get("class", "").strip()
    if not username or not password or not grade:
        return signup_page("Fill in every field.")
    if not USERNAME_RE.match(username):
        return signup_page("Username: 3-20 letters, numbers or underscores.")
    if grade not in GRADES:
        return signup_page("Pick your class from the list.")
    if username.lower() == BOT_USERNAME.lower():      # also "practicebot", "PRACTICEBOT", ...
        return signup_page("That username is taken.")
    if len(password.encode("utf-8")) > PASSWORD_MAX_BYTES:    # bytes, not characters: 'é' is 2 bytes
        return signup_page(f"Password is too long. Use at most {PASSWORD_MAX_BYTES} characters.")
    if create_user(username, password, grade):
        return finish_signup(username, grade)
    return signup_page("That username is taken.")


def finish_signup(username, grade):
    """Logs a just-created account in and pays the referral bonus."""
    session.pop("google_pending", None)
    session["username"] = username
    session["grade"] = grade
    ref = session.pop("ref", None)
    if ref:
        try:                        # the bonus must never break a signup
            with db() as conn:
                apply_referral(conn, username, ref)
        except sqlite3.Error:
            pass
    return redirect(url_for("home"))


# ---------------------------------------------------------------- Google sign-in
@app.route("/auth/google")
def google_start():
    if not GOOGLE_ENABLED:
        abort(404)
    session.pop("waitlist_google", None)
    return google_redirect()


def google_redirect(**extra):
    # https on the live site (where cookies are secure), http for local testing
    scheme = "https" if app.config["SESSION_COOKIE_SECURE"] else "http"
    return oauth.google.authorize_redirect(url_for("google_callback", _external=True, _scheme=scheme), **extra)


@app.route("/auth/google/callback")
def google_callback():
    if not GOOGLE_ENABLED:
        abort(404)
    waiting = session.pop("waitlist_google", None)      # set only by the waitlist button
    try:                    # also checks the state and Google's signature
        info = oauth.google.authorize_access_token()["userinfo"]
        sub = info["sub"]
    except Exception:       # cancelled, expired, or Google unreachable
        app.logger.warning("Google sign-in failed", exc_info=True)
        if waiting:
            return waitlist_page("Google didn't finish. Try again.", 400)
        return render_template("login.html", error="Google sign-in didn't finish. Try again.")
    if waiting:
        if not info.get("email_verified"):
            return waitlist_page("Google couldn't confirm your email. Try another account.", 400)
        return add_to_waitlist(info.get("email", "").strip().lower())
    with db() as conn:
        user = conn.execute("SELECT username, grade, banned FROM users WHERE google_sub = ?", (sub,)).fetchone()
    if user is None:        # new player: no account is made until they pick a username and class
        session["google_pending"] = {"sub": sub, "at": time.time()}
        return redirect(url_for("signup_complete"))
    if user["banned"]:
        return render_template("login.html", error="This account has been banned.")
    session.pop("google_pending", None)
    session["username"] = user["username"]
    session["grade"] = user["grade"]
    return redirect(url_for("home"))


@app.route("/signup/complete", methods=["GET", "POST"])
def signup_complete():
    pending = session.get("google_pending")
    if not pending or time.time() - pending["at"] > GOOGLE_PENDING_SECONDS:
        session.pop("google_pending", None)
        return redirect(url_for("signup"))
    username = request.form.get("username", "").strip()
    grade = request.form.get("class", "").strip()
    error = None
    if request.method == "POST":
        if not USERNAME_RE.match(username):
            error = "Username: 3-20 letters, numbers or underscores."
        elif grade not in GRADES:
            error = "Pick your class from the list."
        elif username.lower() == BOT_USERNAME.lower():
            error = "That username is taken."
        else:
            try:            # '!' is not a password hash: this account can only log in with Google
                with db() as conn:
                    conn.execute("INSERT INTO users (username, password_hash, grade, google_sub) "
                                 "VALUES (?, '!', ?, ?)", (username, grade, pending["sub"]))
            except sqlite3.IntegrityError:
                error = "That username is taken."
            else:
                return finish_signup(username, grade)
    return render_template("signup_complete.html", error=error, username=username, grade=grade)


@app.route("/privacy")
def privacy():
    return render_template("privacy.html")


@app.route("/login")
def login():
    return render_template("login.html")


@app.route("/validatelogin", methods=["POST"])
def validatelogin():
    username = request.form.get("username", "").strip()
    password = request.form.get("password", "")
    with db() as conn:
        user = conn.execute(
            "SELECT password_hash, grade, banned, is_bot, is_guest FROM users WHERE username = ?", (username,)
        ).fetchone()
    # (a password over the bcrypt limit can't be anybody's, and checking it would raise an error.
    # The bot's password_hash is not a real hash, so it must be turned away BEFORE bcrypt sees it.)
    if (user is None or user["is_bot"] or user["is_guest"] or user["password_hash"] == "!" or len(password.encode("utf-8")) > PASSWORD_MAX_BYTES
            or not bcrypt.check_password_hash(user["password_hash"], password)):
        return render_template("login.html", error="Wrong username or password.")
    if user["banned"]:      # (only said after a correct password; the reason stays private)
        return render_template("login.html", error="This account has been banned.")
    session["username"] = username
    session["grade"] = user["grade"]
    return redirect(url_for("home"))


@app.route("/api/ping", methods=["POST"])
@login_required
def ping():
    """Heartbeat from presence.js. check_account() has already saved the time for this
    request, so there is nothing to do here but answer."""
    return ("", 204)


@app.route("/logout", methods=["POST"])
def logout():
    me = session.get("username")
    if me:
        with db() as conn:
            conn.execute("DELETE FROM lobbies WHERE host_id = ? AND status = 'waiting'", (me,))
            cancel_invites_from(conn, me)
            conn.execute("UPDATE users SET last_seen = NULL WHERE username = ?", (me,))   # offline at once
    session.clear()
    kick_user(me)                          # close any open socket for this account too
    return redirect(url_for("q"))


@app.route("/home")
@login_required
def home():
    with db() as conn:
        row = conn.execute("SELECT xp FROM users WHERE username = ?",
                           (session["username"],)).fetchone()
        xp = row["xp"] if row else 0
        rank = rank_of(conn, xp)
        daily_done = conn.execute(
            "SELECT 1 FROM daily_attempts WHERE day = ? AND username = ?",
            (today_ist(), session["username"])).fetchone() is not None
        goal = goal_info(conn, session["username"])
    return render_template("home.html", username=session["username"], xp=xp, rank=rank,
                           daily_xp=DAILY_XP, daily_done=daily_done, goal=goal)


@app.route("/duel/random")
@login_required
def duel_random():
    """Online random duels: the setup form, the daily duel goal meter and your place in this week's league."""
    me = session["username"]
    with db() as conn:
        goal = goal_info(conn, me)
        league_tick(conn)
        info = league_info(conn)
        row = conn.execute("SELECT league, league_xp FROM users WHERE username = ?", (me,)).fetchone()
        tier = row["league"] if row else 1
        data = build_league_board(conn, me, tier, info)
    mine = next((b for b in data["board"] if b["me"]), None)
    nxt = next((l["name"] for l in info["leagues"] if l["tier"] == tier + 1 and l["unlocked"]), None)
    hint = ("Top %d move up to %s" % (data["promote_count"], nxt)) if data["can_promote"] and data["promote_count"] and nxt else ""
    league = {"tier": tier, "name": data["name"], "rank": mine["rank"] if mine else None,
              "xp": row["league_xp"] if row else 0, "players": data["players"], "hint": hint}
    return render_template("duel_random.html", username=me, goal=goal, league=league)


@app.route("/duel/friend")
@login_required
def duel_friend():
    """Challenge friends: search a player, pick the settings, send the invite. Shows the same
    daily duel goal meter as the home page (a challenge duel counts like any other duel)."""
    with db() as conn:
        goal = goal_info(conn, session["username"])
    return render_template("duel_friend.html", username=session["username"],
                           max_questions=MAX_QUESTIONS, goal=goal)


@app.route("/duel/special")
@login_required
def special_duels():
    """Special duels page (in the menu). Only the page for now: the modes come later."""
    return render_template("special_duels.html", username=session["username"])


@app.route("/duel/special/formula")
@login_required
def formula_rapid():
    """Formula rapid fire setup page (Special duels)."""
    with db() as conn:
        goal = goal_info(conn, session["username"])
    return render_template("formula_rapid.html", username=session["username"], goal=goal)


@app.route("/duel/special/doubles")
@login_required
def doubles():
    """Doubles setup page (Special duels): 2v2 team duels. Play with a teammate (you queue together as a pair),
    or queue alone: the site pairs you with a teammate and a team to face."""
    return render_template("doubles.html", username=session["username"])


# ---------------------------------------------------------------- doubles (2v2)
# Flow:  doubles page -> [queue alone]  or  [invite a teammate -> they accept -> the two of you queue as a pair]
#        -> waiting page (polls) -> four players found -> random teams -> the match page (a Socket.IO room)
# Matching (same subject + syllabus):  pair + pair  |  pair + two players alone  |  four players alone (random teams).
# The number of questions (MIN_QUESTIONS to MAX_QUESTIONS) is drawn only once the four players are found.
# Answering: each teammate picks an option (their pick shows YELLOW to their own team only). Same option = the
# team's answer is locked. Different options = both stay yellow for a moment, then reset, and they pick again.
# Points work like a 1v1 duel: the first team to lock a correct answer gets the point; a wrong locked answer
# gives the other team WRONG_ANSWER_LOCKOUT_SECONDS to solve; both teams wrong = no point.
def doubles_names(conn, queue_id):
    return [r["username"] for r in conn.execute(
        "SELECT username FROM doubles_queue_members WHERE queue_id = ? ORDER BY username", (queue_id,))]


def in_doubles(conn, username):
    """True while this player is in a running doubles match (a player who stopped sending heartbeats doesn't count)."""
    return conn.execute(
        """SELECT 1 FROM doubles_players p JOIN doubles_matches m ON m.id = p.match_id
            WHERE p.username = ? AND m.status = 'playing' AND p.seen > ? LIMIT 1""",
        (username, time.time() - FORFEIT_SECONDS)).fetchone() is not None


def doubles_cancel_queue_of(conn, user, note="left"):
    """Every search this player is in stops (a pair's search stops for both)."""
    conn.execute("""UPDATE doubles_queue SET status = 'cancelled', note = ?
                     WHERE status = 'waiting' AND id IN (SELECT queue_id FROM doubles_queue_members WHERE username = ?)""",
                 (note, user))


def doubles_cancel_invites_from(conn, user, now):
    conn.execute("UPDATE doubles_invites SET status = 'cancelled', responded_at = ? "
                 "WHERE from_user = ? AND status = 'pending'", (now, user))


def doubles_free_player(conn, user, now):
    """This player is about to search / play doubles: drop their other searches, invites and waiting 1v1 lobby."""
    doubles_cancel_queue_of(conn, user)
    doubles_cancel_invites_from(conn, user, now)
    conn.execute("DELETE FROM lobbies WHERE host_id = ? AND status = 'waiting'", (user,))
    cancel_invites_from(conn, user)


def doubles_enqueue(conn, subject, syllabus, users, now):
    cur = conn.execute("INSERT INTO doubles_queue (subject, syllabus, size, created_at) VALUES (?, ?, ?, ?)",
                       (subject, syllabus, len(users), now))
    for u in users:
        conn.execute("INSERT INTO doubles_queue_members (queue_id, username, seen) VALUES (?, ?, ?)",
                     (cur.lastrowid, u, now))
    conn.execute("DELETE FROM doubles_queue WHERE status != 'waiting' AND created_at < ?", (now - 86400,))
    conn.execute("DELETE FROM doubles_queue_members WHERE queue_id NOT IN (SELECT id FROM doubles_queue)")
    conn.execute("DELETE FROM doubles_chat WHERE created_at < ?", (now - 86400,))
    conn.execute("DELETE FROM doubles_reactions WHERE created_at < ?", (now - 86400,))
    return cur.lastrowid


def doubles_make_match(conn, subject, syllabus, team_a, team_b, queue_ids):
    """Four players are found: draw the question count (3 to 5), pick the questions, make the match.
    Returns the match code, or None if somebody else took one of these searches first."""
    now = time.time()
    amount = random_question_count()                       # MIN_QUESTIONS to MAX_QUESTIONS, drawn only now
    picked = pick_question_ids(conn, subject, amount, syllabus)
    amount = min(amount, len(picked))
    if amount < MIN_QUESTIONS:                             # a small question bank: nobody can play this choice yet
        for qid in queue_ids:
            conn.execute("UPDATE doubles_queue SET status = 'cancelled', note = 'noq' WHERE id = ? AND status = 'waiting'", (qid,))
        return None
    code = None
    for _ in range(30):
        c = secrets.token_hex(3)
        if conn.execute("SELECT 1 FROM doubles_matches WHERE code = ?", (c,)).fetchone() is None:
            code = c
            break
    if code is None:
        return None
    for qid in queue_ids:                                  # ONE conditional UPDATE per search: only one request wins
        cur = conn.execute("UPDATE doubles_queue SET status = 'matched', match_code = ? "
                           "WHERE id = ? AND status = 'waiting'", (code, qid))
        if cur.rowcount != 1:                              # (cannot normally happen: this connection holds the write lock)
            conn.execute("UPDATE doubles_queue SET status = 'waiting', match_code = NULL WHERE match_code = ?", (code,))
            return None
    cur = conn.execute(
        """INSERT INTO doubles_matches (code, subject, syllabus, num_questions, question_ids, q_started, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (code, subject, syllabus, amount, json.dumps(picked[:amount]), now + DOUBLES_COUNTDOWN_SECONDS, now))
    mid = cur.lastrowid
    for team, names in (("A", team_a), ("B", team_b)):
        for u in names:
            conn.execute("INSERT INTO doubles_players (match_id, username, team, seen) VALUES (?, ?, ?, ?)",
                         (mid, u, team, now))
            conn.execute("DELETE FROM lobbies WHERE host_id = ? AND status = 'waiting'", (u,))
            cancel_invites_from(conn, u)
            doubles_cancel_invites_from(conn, u, now)
    return code


def doubles_try_match(conn, subject, syllabus):
    """Look at everybody waiting for this subject + syllabus and make a match if four players are there.
    Called when somebody joins the queue and on every poll of a waiting page. Returns the match code or None."""
    now = time.time()
    # the first statement is a write: from here on this connection owns the database, so the rest is one safe step
    conn.execute("""UPDATE doubles_queue SET status = 'cancelled', note = 'stale'
                     WHERE status = 'waiting' AND id IN (SELECT queue_id FROM doubles_queue_members WHERE seen < ?)""",
                 (now - DOUBLES_QUEUE_FRESH,))
    entries = conn.execute("SELECT id, size FROM doubles_queue WHERE status = 'waiting' AND subject = ? "
                           "AND syllabus = ? ORDER BY id", (subject, syllabus)).fetchall()
    pairs = [e for e in entries if e["size"] == 2]
    solos = [e for e in entries if e["size"] == 1]
    if len(pairs) >= 2:                                    # two pairs: each pair is a team
        used = pairs[:2]
        team_a, team_b = doubles_names(conn, used[0]["id"]), doubles_names(conn, used[1]["id"])
    elif len(pairs) == 1 and len(solos) >= 2:              # a pair keeps together; two players alone are the other team
        used = [pairs[0], solos[0], solos[1]]
        team_a = doubles_names(conn, pairs[0]["id"])
        team_b = doubles_names(conn, solos[0]["id"]) + doubles_names(conn, solos[1]["id"])
    elif len(solos) >= 4:                                  # four players alone: shuffled into two random teams
        used = solos[:4]
        people = [doubles_names(conn, e["id"])[0] for e in used]
        random.shuffle(people)
        team_a, team_b = people[:2], people[2:]
    else:
        return None
    if random.random() < 0.5:                              # which side is "A" is random too
        team_a, team_b = team_b, team_a
    return doubles_make_match(conn, subject, syllabus, team_a, team_b, [e["id"] for e in used])


@app.route("/api/doubles/queue", methods=["POST"])
@login_required
def doubles_queue():
    """Queue for a team match ALONE. JSON: subject, syllabus. Answers {url: the waiting page}.
    (Two friends queue together through a teammate invite: see doubles_accept.)"""
    if not csrf_ok():
        return jsonify(error="Please reload the page and try again."), 400
    data = request.get_json(silent=True) or {}
    subject, syllabus = data.get("subject"), data.get("syllabus", DEFAULT_SYLLABUS)
    if subject not in SUBJECTS or syllabus not in SYLLABI:
        return jsonify(error="Pick a subject and a class."), 400
    me, now = session["username"], time.time()
    with db() as conn:
        if in_duel(conn, me):
            return jsonify(error="Finish your current duel first."), 409
        doubles_free_player(conn, me, now)
        qid = doubles_enqueue(conn, subject, syllabus, [me], now)
        doubles_try_match(conn, subject, syllabus)
    return jsonify(url=url_for("doubles_queue_wait", qid=qid))


@app.route("/duel/special/doubles/queue/<int:qid>")
@login_required
def doubles_queue_wait(qid):
    me = session["username"]
    with db() as conn:
        q = conn.execute("SELECT * FROM doubles_queue WHERE id = ?", (qid,)).fetchone()
        if q is None or me not in doubles_names(conn, qid):
            abort(404)
        if q["status"] == "matched":
            return redirect(url_for("doubles_duel", code=q["match_code"]))
        mates = [n for n in doubles_names(conn, qid) if n != me]
    return render_template("doubles_wait.html", username=me, kind="queue", subject=q["subject"], syllabus=q["syllabus"],
                           mate=mates[0] if mates else None, poll_url=url_for("doubles_queue_status", qid=qid),
                           cancel_url=url_for("doubles_queue_cancel", qid=qid), back_url=url_for("doubles"))


NOTE_TEXT = {"noq": "There aren't enough questions for this choice yet. Try another subject or class.",
             "stale": "The search stopped because this page was closed for a while.",
             "cancelled": "The search was cancelled.", "left": "The search was cancelled."}


@app.route("/api/doubles/queue/<int:qid>")
@login_required
def doubles_queue_status(qid):
    """What the waiting page polls (about every 2 s). It also counts as 'I am still here' and tries to make the match."""
    me, now = session["username"], time.time()
    with db() as conn:
        q = conn.execute("SELECT * FROM doubles_queue WHERE id = ?", (qid,)).fetchone()
        if q is None or me not in doubles_names(conn, qid):
            abort(404)
        if q["status"] == "waiting":
            conn.execute("UPDATE doubles_queue_members SET seen = ? WHERE queue_id = ? AND username = ?", (now, qid, me))
            doubles_try_match(conn, q["subject"], q["syllabus"])
            q = conn.execute("SELECT * FROM doubles_queue WHERE id = ?", (qid,)).fetchone()
        if q["status"] == "matched":
            return no_store(jsonify(status="redirect", url=url_for("doubles_duel", code=q["match_code"])))
        if q["status"] == "cancelled":
            return no_store(jsonify(status="closed", text=NOTE_TEXT.get(q["note"] or "", "The search was cancelled.")))
        pool = conn.execute("SELECT size, COUNT(*) AS n FROM doubles_queue WHERE status = 'waiting' AND subject = ? "
                            "AND syllabus = ? GROUP BY size", (q["subject"], q["syllabus"])).fetchall()
        pairs = sum(r["n"] for r in pool if r["size"] == 2)
        solos = sum(r["n"] for r in pool if r["size"] == 1)
        elsewhere = conn.execute(
            """SELECT COUNT(*) FROM doubles_queue_members m JOIN doubles_queue x ON x.id = m.queue_id
                WHERE x.status = 'waiting' AND NOT (x.subject = ? AND x.syllabus = ?)""",
            (q["subject"], q["syllabus"])).fetchone()[0]
    return no_store(jsonify(status="waiting", waited=int(now - q["created_at"]), searching=pairs * 2 + solos,
                            pairs=pairs, solos=solos, elsewhere=elsewhere, pair=q["size"] == 2))


@app.route("/api/doubles/queue/<int:qid>/cancel", methods=["POST"])
@login_required
def doubles_queue_cancel(qid):
    if not csrf_ok():
        return jsonify(error="bad csrf token"), 400
    me = session["username"]
    with db() as conn:
        if me not in doubles_names(conn, qid):
            abort(404)
        conn.execute("UPDATE doubles_queue SET status = 'cancelled', note = 'cancelled' WHERE id = ? AND status = 'waiting'", (qid,))
    return jsonify(result="cancelled", url=url_for("doubles"))


# ---- teammate invites ("Play with a teammate")
def doubles_settle_invite(conn, inv, now):
    """A pending invite that ran out of time (or whose sender left the waiting page) stops counting. Returns its status."""
    if inv["status"] == "pending":
        new = ("expired" if inv["expires_at"] <= now
               else "cancelled" if now - inv["from_seen"] > DOUBLES_INVITE_FRESH else None)
        if new:
            conn.execute("UPDATE doubles_invites SET status = ?, responded_at = ? WHERE id = ? AND status = 'pending'",
                         (new, now, inv["id"]))
    return conn.execute("SELECT status FROM doubles_invites WHERE id = ?", (inv["id"],)).fetchone()["status"]


@app.route("/api/doubles/invite", methods=["POST"])
@login_required
def doubles_invite():
    """Invite a teammate. JSON: to, subject, syllabus. The invite shows in their invite popup; when they accept,
    the two of you queue together as a PAIR. Answers {url: the waiting page}."""
    if not csrf_ok():
        return jsonify(error="Please reload the page and try again."), 400
    data = request.get_json(silent=True) or {}
    to, subject, syllabus = data.get("to"), data.get("subject"), data.get("syllabus", DEFAULT_SYLLABUS)
    me, now = session["username"], time.time()
    if not isinstance(to, str) or subject not in SUBJECTS or syllabus not in SYLLABI:
        return jsonify(error="Pick a player, a subject and a class."), 400
    if to == me:
        return jsonify(error="You can't team up with yourself."), 400
    with db() as conn:
        if conn.execute("SELECT 1 FROM users WHERE username = ? AND banned = 0 AND is_bot = 0 AND is_guest = 0",
                        (to,)).fetchone() is None:
            return jsonify(error="That player doesn't exist."), 404
        last = conn.execute("SELECT MAX(created_at) FROM doubles_invites WHERE from_user = ?", (me,)).fetchone()[0]
        if last is not None and now - last < INVITE_COOLDOWN_SECONDS:
            return jsonify(error="Wait a moment before sending another invite."), 409
        if in_duel(conn, me):
            return jsonify(error="Finish your current duel first."), 409
        if in_duel(conn, to):
            return jsonify(error=f"{to} is in a duel right now. Try again in a minute."), 409
        doubles_free_player(conn, me, now)
        cur = conn.execute(
            """INSERT INTO doubles_invites (from_user, to_user, subject, syllabus, from_seen, created_at, expires_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""", (me, to, subject, syllabus, now, now, now + INVITE_SECONDS))
        iid = cur.lastrowid
        conn.execute("DELETE FROM doubles_invites WHERE status != 'pending' AND responded_at < ?",
                     (now - INVITE_KEEP_DAYS * 86400,))
    return jsonify(url=url_for("doubles_invite_wait", invite_id=iid))


@app.route("/duel/special/doubles/invite/<int:invite_id>")
@login_required
def doubles_invite_wait(invite_id):
    me = session["username"]
    with db() as conn:
        inv = conn.execute("SELECT * FROM doubles_invites WHERE id = ? AND from_user = ?", (invite_id, me)).fetchone()
        if inv is None:
            abort(404)
        if inv["status"] == "accepted" and inv["queue_id"]:
            return redirect(url_for("doubles_queue_wait", qid=inv["queue_id"]))
    return render_template("doubles_wait.html", username=me, kind="invite", subject=inv["subject"], syllabus=inv["syllabus"],
                           mate=inv["to_user"], poll_url=url_for("doubles_invite_status", invite_id=invite_id),
                           cancel_url=url_for("doubles_invite_cancel", invite_id=invite_id), back_url=url_for("doubles"))


@app.route("/api/doubles/invite/<int:invite_id>/status")
@login_required
def doubles_invite_status(invite_id):
    me, now = session["username"], time.time()
    with db() as conn:
        inv = conn.execute("SELECT * FROM doubles_invites WHERE id = ? AND from_user = ?", (invite_id, me)).fetchone()
        if inv is None:
            abort(404)
        if inv["status"] == "pending":
            conn.execute("UPDATE doubles_invites SET from_seen = ? WHERE id = ? AND status = 'pending'", (now, invite_id))
            inv = conn.execute("SELECT * FROM doubles_invites WHERE id = ?", (invite_id,)).fetchone()
        status = doubles_settle_invite(conn, inv, now)
        inv = conn.execute("SELECT * FROM doubles_invites WHERE id = ?", (invite_id,)).fetchone()
    if status == "pending":
        return no_store(jsonify(status="waiting", seconds_left=max(0, math.ceil(inv["expires_at"] - now))))
    if status == "accepted" and inv["queue_id"]:
        return no_store(jsonify(status="redirect", url=url_for("doubles_queue_wait", qid=inv["queue_id"])))
    text = {"declined": f"{inv['to_user']} declined the invite.", "expired": f"{inv['to_user']} didn't respond.",
            "cancelled": "The invite was cancelled."}.get(status, "The invite is closed.")
    return no_store(jsonify(status="closed", text=text))


@app.route("/api/doubles/invite/<int:invite_id>/cancel", methods=["POST"])
@login_required
def doubles_invite_cancel(invite_id):
    if not csrf_ok():
        return jsonify(error="bad csrf token"), 400
    with db() as conn:
        conn.execute("UPDATE doubles_invites SET status = 'cancelled', responded_at = ? "
                     "WHERE id = ? AND from_user = ? AND status = 'pending'", (time.time(), invite_id, session["username"]))
    return jsonify(result="cancelled", url=url_for("doubles"))


def doubles_accept(did):
    """The invited player pressed Accept in the popup (invite_accept hands doubles invites here).
    The two of them go into the queue together as a pair."""
    me, now = session["username"], time.time()
    with db() as conn:
        inv = conn.execute("SELECT * FROM doubles_invites WHERE id = ? AND to_user = ?", (did, me)).fetchone()
        if inv is None:
            return jsonify(error="not found"), 404
        if inv["status"] == "pending" and in_duel(conn, me):
            return jsonify(result="busy")
        status = doubles_settle_invite(conn, inv, now)
        if status != "pending":
            return jsonify(result="gone", reason=status)
        cur = conn.execute("UPDATE doubles_invites SET status = 'accepted', responded_at = ? "
                           "WHERE id = ? AND status = 'pending' AND expires_at > ?", (now, did, now))
        if cur.rowcount != 1:
            return jsonify(result="gone", reason="cancelled")
        doubles_free_player(conn, me, now)               # (does not touch the invite just accepted: it is not pending)
        qid = doubles_enqueue(conn, inv["subject"], inv["syllabus"], [inv["from_user"], me], now)
        conn.execute("UPDATE doubles_invites SET queue_id = ? WHERE id = ?", (qid, did))
        doubles_try_match(conn, inv["subject"], inv["syllabus"])
        return jsonify(result="accepted", url=url_for("doubles_queue_wait", qid=qid))


def doubles_decline(did):
    me, now = session["username"], time.time()
    with db() as conn:
        inv = conn.execute("SELECT * FROM doubles_invites WHERE id = ? AND to_user = ?", (did, me)).fetchone()
        if inv is None:
            return jsonify(error="not found"), 404
        cur = conn.execute("UPDATE doubles_invites SET status = 'declined', responded_at = ? "
                           "WHERE id = ? AND status = 'pending' AND expires_at > ?", (now, did, now))
        if cur.rowcount != 1:
            return jsonify(result="gone", reason=doubles_settle_invite(conn, inv, now))
        return jsonify(result="declined")


# ---- the match
def my_doubles(conn, code):
    """(match row, my name, my team). 404 unless the logged-in player is one of its four players."""
    d = conn.execute("SELECT * FROM doubles_matches WHERE code = ?", (code,)).fetchone()
    me = session["username"]
    p = (conn.execute("SELECT team FROM doubles_players WHERE match_id = ? AND username = ?", (d["id"], me)).fetchone()
         if d is not None else None)
    if d is None or p is None:
        abort(404)
    return d, me, p["team"]


def doubles_touch(conn, match_id, user, now=None, min_interval=0):
    """Heartbeat: this player is still here."""
    now = time.time() if now is None else now
    conn.execute("UPDATE doubles_players SET seen = ? WHERE match_id = ? AND username = ? AND seen <= ?",
                 (now, match_id, user, now - min_interval))


def doubles_q_id(d, n):
    ids = json.loads(d["question_ids"])
    return ids[n - 1] if 1 <= n <= len(ids) else None


def doubles_scores(conn, d):
    """(points of team A, points of team B). The first team to lock a correct answer owns the question."""
    seen, a, b = set(), 0, 0
    for r in conn.execute("SELECT q_no, team FROM doubles_team_q WHERE match_id = ? AND is_correct = 1 "
                          "ORDER BY q_no, locked_at, rowid", (d["id"],)):
        if r["q_no"] in seen:
            continue
        seen.add(r["q_no"])
        a += r["team"] == "A"
        b += r["team"] == "B"
    for r in conn.execute("SELECT DISTINCT q_no, point_team FROM doubles_away WHERE match_id = ? AND point_team IS NOT NULL",
                          (d["id"],)):                                  # the other team left the tab: this team gets the point
        if r["q_no"] in seen:
            continue
        seen.add(r["q_no"])
        a += r["point_team"] == "A"
        b += r["point_team"] == "B"
    return a, b


def doubles_q_winner(conn, match_id, q_no):
    r = conn.execute("SELECT team FROM doubles_team_q WHERE match_id = ? AND q_no = ? AND is_correct = 1 "
                     "ORDER BY locked_at, rowid LIMIT 1", (match_id, q_no)).fetchone()
    if r:
        return r["team"]
    r = conn.execute("SELECT point_team FROM doubles_away WHERE match_id = ? AND q_no = ? AND point_team IS NOT NULL LIMIT 1",
                     (match_id, q_no)).fetchone()                       # won because the other team left the tab
    return r["point_team"] if r else None


def doubles_lock(conn, d, n, team, choice, now):
    """The team's answer for question n is final. True only for the request that really locked it."""
    correct = conn.execute("SELECT correct_option FROM questions WHERE id = ?", (doubles_q_id(d, n),)).fetchone()["correct_option"]
    conn.execute("INSERT OR IGNORE INTO doubles_team_q (match_id, q_no, team) VALUES (?, ?, ?)", (d["id"], n, team))
    cur = conn.execute("UPDATE doubles_team_q SET choice = ?, is_correct = ?, locked_at = ?, mismatch_at = NULL "
                       "WHERE match_id = ? AND q_no = ? AND team = ? AND choice IS NULL",
                       (choice, int(choice == correct), now, d["id"], n, team))
    return cur.rowcount == 1


def doubles_settle_teams(conn, d, now):
    """Two clock-driven team jobs for the open question: (1) teammates who disagreed: once the yellow flash is over,
    reset both picks; (2) a teammate who is gone: the one still here answers for the team (their pick locks).
    True if anything changed."""
    n, changed = d["cur_q"], False
    players = conn.execute("SELECT username, team, seen FROM doubles_players WHERE match_id = ?", (d["id"],)).fetchall()
    for team in DOUBLES_TEAMS:
        members = [p for p in players if p["team"] == team]
        names = [p["username"] for p in members]
        row = conn.execute("SELECT * FROM doubles_team_q WHERE match_id = ? AND q_no = ? AND team = ?",
                           (d["id"], n, team)).fetchone()
        if row is not None and row["choice"] is not None:
            continue                                                     # already locked
        if row is not None and row["mismatch_at"] is not None:
            if now >= row["mismatch_at"] + DOUBLES_MISMATCH_SECONDS:
                conn.execute("DELETE FROM doubles_picks WHERE match_id = ? AND q_no = ? AND username IN (%s)"
                             % ",".join("?" * len(names)), [d["id"], n, *names])
                conn.execute("UPDATE doubles_team_q SET mismatch_at = NULL WHERE match_id = ? AND q_no = ? AND team = ?",
                             (d["id"], n, team))
                changed = True
            continue
        alive = [p["username"] for p in members if now - p["seen"] <= DOUBLES_GONE_SECONDS]
        if len(members) == 2 and len(alive) == 1 and now >= d["q_started"] + QUESTION_LOCK_SECONDS:
            pk = conn.execute("SELECT choice FROM doubles_picks WHERE match_id = ? AND q_no = ? AND username = ?",
                              (d["id"], n, alive[0])).fetchone()
            if pk is not None and doubles_lock(conn, d, n, team, pk["choice"], now):
                changed = True
    return changed


def doubles_set_away(conn, match_id, user, away):
    """Remember that this player's tab is hidden (away=True) or visible again (same job as set_away for 1v1).
    A repeated 'away' report keeps the ORIGINAL time, so the clock isn't reset."""
    if away:
        conn.execute("UPDATE doubles_players SET away_since = ? WHERE match_id = ? AND username = ? AND away_since IS NULL",
                     (time.time(), match_id, user))
    else:
        conn.execute("UPDATE doubles_players SET away_since = NULL WHERE match_id = ? AND username = ? AND away_since IS NOT NULL",
                     (match_id, user))


def doubles_away_losers(conn, d, now):
    """[(username, team)] of players who have had their tab hidden for AWAY_SECONDS during the open question while
    their team has not locked its answer yet. ONE such player is enough: the whole team loses the question. Time before
    the question opened (countdown, reveal pause) is not counted. Nothing happens once a team already got it right
    (the question is over by itself)."""
    n = d["cur_q"]
    locks = conn.execute("SELECT team, is_correct FROM doubles_team_q WHERE match_id = ? AND q_no = ? AND choice IS NOT NULL",
                         (d["id"], n)).fetchall()
    if any(l["is_correct"] for l in locks):
        return []
    locked = {l["team"] for l in locks}
    out = []
    for p in conn.execute("SELECT username, team, away_since FROM doubles_players WHERE match_id = ?", (d["id"],)):
        since = p["away_since"]
        if since is None or p["team"] in locked or now - max(since, d["q_started"]) < AWAY_SECONDS:
            continue
        out.append((p["username"], p["team"]))
    return out


def apply_doubles_away_penalty(conn, d, losers, now):
    """The question ends at once. The team with MORE players still in the tab gets the point: one away on a team
    (one still in) beats both away; a hidden player on each team is a tie, so nobody gets it. A team that already
    locked its answer counts as fully in the tab, and a point never goes to a team that locked a wrong answer.
    Everybody hidden on a team that had not answered is written down (the XP / Elo penalty and the result page use it).
    Every step is conditional, so it only happens once."""
    n, code = d["cur_q"], d["code"]
    players = conn.execute("SELECT username, team, away_since FROM doubles_players WHERE match_id = ?", (d["id"],)).fetchall()
    locked = {r["team"] for r in conn.execute("SELECT team FROM doubles_team_q WHERE match_id = ? AND q_no = ? "
                                              "AND choice IS NOT NULL", (d["id"], n))}
    away = [p for p in players if p["away_since"] is not None and p["team"] not in locked]
    in_tab = {t: sum(1 for p in players if p["team"] == t) - (0 if t in locked else sum(1 for p in away if p["team"] == t))
              for t in DOUBLES_TEAMS}
    point_team = None
    if in_tab["A"] != in_tab["B"]:
        better = "A" if in_tab["A"] > in_tab["B"] else "B"
        if better not in locked:
            point_team = better
    cur = conn.execute("UPDATE doubles_matches SET q_ended = ? WHERE code = ? AND cur_q = ? AND q_ended IS NULL",
                       (now, code, n))
    if cur.rowcount == 1:                               # only the request that ended it logs who left
        for p in away:
            conn.execute("INSERT OR IGNORE INTO doubles_away (match_id, q_no, username, team, point_team) "
                         "VALUES (?, ?, ?, ?, ?)", (d["id"], n, p["username"], p["team"], point_team))


def doubles_away_loss_of(conn, match_id, q_no, my_team):
    """None, or {"mine": [names on my team who left], "theirs": [names on the other team who left]}: who made their team
    lose question q_no by leaving the tab."""
    rows = conn.execute("SELECT username, team FROM doubles_away WHERE match_id = ? AND q_no = ? ORDER BY username",
                        (match_id, q_no)).fetchall()
    if not rows:
        return None
    return {"mine": [r["username"] for r in rows if r["team"] == my_team],
            "theirs": [r["username"] for r in rows if r["team"] != my_team]}


def doubles_away_note(conn, match_id, q_no, my_team):
    """'Left the tab: you, mate, rival' text for one question of the result page ('' when nobody did)."""
    loss = doubles_away_loss_of(conn, match_id, q_no, my_team)
    if not loss:
        return ""
    me = session.get("username")
    names = [("you" if u == me else u) for u in loss["mine"]] + loss["theirs"]
    return "Left tab: " + ", ".join(names)


def doubles_repeat_count(conn, user, opponents, match_id, now):
    """The repeat-opponent guard for doubles. Looks at the doubles matches finished in the last REPEAT_WINDOW_HOURS
    hours (not this one) in which `user` played AGAINST each of `opponents`, and returns the LOWEST of those counts:
    the guard only bites when BOTH opponents are repeats (one new face in the other team means a fresh match-up)."""
    counts = []
    for opp in opponents:
        n = conn.execute(
            """SELECT COUNT(*) FROM doubles_players a
                 JOIN doubles_players b ON b.match_id = a.match_id AND b.team != a.team
                 JOIN doubles_matches m ON m.id = a.match_id
                WHERE a.username = ? AND b.username = ? AND m.status = 'finished' AND m.id != ?
                  AND m.finished_at > ?""",
            (user, opp, match_id, now - REPEAT_WINDOW_HOURS * 3600)).fetchone()[0]
        counts.append(n)
    return min(counts) if counts else 0


def apply_doubles_elo(conn, d, winner, reason, players, factors, correct, away_won, away_n):
    """Doubles Elo: every player's rating (in the match's subject) moves by their own team's result.

      expected = 1 / (1 + 10 ** ((other team's average - your team's average) / 400))
      change   = K * factor * (result - expected)       result: win 1, draw 0.5, loss 0

    K is ELO_K_NEW / ELO_K like a normal duel; `factor` is the player's repeat-opponent factor (0 = no change). A gain is
    stretched by ELO_GAIN_MULT, shrunk when some of the team's points were won because the other team left the tab
    (those count AWAY_WIN_SHARE), and capped at DOUBLES_ELO_MAX_GAIN; a loss is capped at DOUBLES_ELO_MAX_LOSS.
    THEN every question a player left the tab on takes DOUBLES_AWAY_ELO_PENALTY off them (no cap, not for the factor),
    and a rating never drops below ELO_FLOOR. Cases: a forfeit win/loss rates like a win/loss; nobody finishing (no
    winner and not completed) rates nothing, so only the tab penalty can still apply; a draw moves the underdog team up
    and the favourite team down a little. Doubles does NOT count as a rated duel (`games` stays as it is, like a bot
    match), so only 1v1 duels place a player on the ladder.
    Returns {username: (rating before, rating after)} (empty when nothing is rated)."""
    rated = not (winner is None and reason != "completed")
    if not rated and not any(away_n.get(p["username"]) for p in players):
        return {}
    subject = d["subject"]
    rating = {p["username"]: get_rating(conn, p["username"], subject) for p in players}      # (rating, games)
    team_users = {t: [p["username"] for p in players if p["team"] == t] for t in DOUBLES_TEAMS}
    if not all(team_users.values()):
        return {}
    avg = {t: sum(rating[u][0] for u in us) / len(us) for t, us in team_users.items()}
    out = {}
    for t in DOUBLES_TEAMS:
        other = "B" if t == "A" else "A"
        expected = 1 / (1 + 10 ** ((avg[other] - avg[t]) / 400))
        result = 0.5 if winner is None else (1.0 if winner == t else 0.0)
        pts = correct[t] + away_won[t]
        scale = (correct[t] + AWAY_WIN_SHARE * away_won[t]) / pts if pts else 1.0      # points won by the other team leaving count less
        for u in team_users[t]:
            old, games = rating[u]
            if not rated and not away_n.get(u):
                continue
            delta = 0
            if rated:
                k = (ELO_K_NEW if games < ELO_PROVISIONAL else ELO_K) * factors.get(u, 1.0)
                change = k * (result - expected)
                if change > 0:
                    delta = min(DOUBLES_ELO_MAX_GAIN, math.floor(change * ELO_GAIN_MULT * scale + 0.5))
                else:
                    delta = -min(DOUBLES_ELO_MAX_LOSS, math.floor(-change + 0.5))
            delta -= DOUBLES_AWAY_ELO_PENALTY * away_n.get(u, 0)
            new = max(ELO_FLOOR, old + delta)
            if new != old:
                conn.execute("INSERT INTO ratings (username, subject, rating, games) VALUES (?, ?, ?, ?) "
                             "ON CONFLICT (username, subject) DO UPDATE SET rating = excluded.rating",
                             (u, subject, new, games))
            out[u] = (old, new)
    return out


def on_doubles_finished(conn, d, winner, reason):
    """Once per match, in the transaction that finished it: XP for the four players (win / draw bonus + XP for every
    question their TEAM answered right, a question won because the other team left the tab counting AWAY_WIN_SHARE, all
    times DOUBLES_XP_SHARE and each player's repeat-opponent factor), then DOUBLES_AWAY_XP_PENALTY off for every question
    that player left the tab on (the result can be below 0), the Elo change (apply_doubles_elo), the daily goal, the streak."""
    correct = {"A": 0, "B": 0}
    for r in conn.execute("SELECT team, COUNT(*) AS n FROM doubles_team_q WHERE match_id = ? AND is_correct = 1 "
                          "GROUP BY team", (d["id"],)):
        correct[r["team"]] = r["n"]
    away_won = {"A": 0, "B": 0}                             # questions a team won because the other team left the tab
    for r in conn.execute("SELECT point_team, COUNT(DISTINCT q_no) AS n FROM doubles_away "
                          "WHERE match_id = ? AND point_team IS NOT NULL GROUP BY point_team", (d["id"],)):
        away_won[r["point_team"]] = r["n"]
    away_n = {r["username"]: r["n"] for r in conn.execute(
        "SELECT username, COUNT(*) AS n FROM doubles_away WHERE match_id = ? GROUP BY username", (d["id"],))}
    players = conn.execute("SELECT username, team FROM doubles_players WHERE match_id = ?", (d["id"],)).fetchall()
    now = time.time()
    factors = {}
    for p in players:                                       # counted before this match: it is already 'finished' but excluded by id
        opps = [o["username"] for o in players if o["team"] != p["team"]]
        factors[p["username"]] = repeat_factor(doubles_repeat_count(conn, p["username"], opps, d["id"], now))
    elo = apply_doubles_elo(conn, d, winner, reason, players, factors, correct, away_won, away_n)
    for p in players:
        user, team = p["username"], p["team"]
        base = XP_WIN if winner == team else XP_DRAW if (winner is None and reason == "completed") else 0
        worth = correct[team] + AWAY_WIN_SHARE * away_won[team]
        xp = math.ceil((base + XP_PER_CORRECT * worth) * DOUBLES_XP_SHARE * factors[user] - 1e-9)    # XP always rounds UP
        xp -= DOUBLES_AWAY_XP_PENALTY * away_n.get(user, 0)                                          # left the tab: -XP per question
        before, after = elo.get(user, (None, None))
        conn.execute("UPDATE doubles_players SET correct = ?, xp = ?, elo_before = ?, elo_after = ? "
                     "WHERE match_id = ? AND username = ?",
                     (correct[team], xp, before, after, d["id"], user))
        if xp > 0:
            add_xp(conn, user, xp)
        elif xp < 0:
            deduct_xp(conn, user, -xp)
    for p in players:                                       # after every row is saved: the goal reads them
        pay_goal_stages(conn, p["username"], "duel")
        record_activity(conn, p["username"])


def doubles_finish(conn, d, winner, reason):
    cur = conn.execute("UPDATE doubles_matches SET status = 'finished', winner_team = ?, finish_reason = ?, finished_at = ? "
                       "WHERE id = ? AND status = 'playing'", (winner, reason, time.time(), d["id"]))
    if cur.rowcount == 1:                                   # only the request that really finished it runs the hook
        on_doubles_finished(conn, d, winner, reason)


def doubles_advance(conn, code):
    """Moves a doubles match forward by the clock (same job as advance() for 1v1). Safe to call from everywhere:
    every step is a conditional UPDATE, so it happens once."""
    for _ in range(10):
        now = time.time()
        d = conn.execute("SELECT * FROM doubles_matches WHERE code = ?", (code,)).fetchone()
        if d is None or d["status"] != "playing":
            break
        players = conn.execute("SELECT username, team, seen FROM doubles_players WHERE match_id = ?", (d["id"],)).fetchall()
        # 1) a whole team stopped responding: it forfeits
        gone = [t for t in DOUBLES_TEAMS
                if all(now - p["seen"] > FORFEIT_SECONDS for p in players if p["team"] == t)]
        if gone:
            doubles_finish(conn, d, None if len(gone) == 2 else ("B" if gone[0] == "A" else "A"), "forfeit")
            continue
        n = d["cur_q"]
        if d["q_ended"] is None:                            # 2) the question is open
            if now < d["q_started"]:
                break                                       # still counting down
            losers = doubles_away_losers(conn, d, now)      # a tab hidden too long?
            if losers:
                apply_doubles_away_penalty(conn, d, losers, now)
                continue
            if doubles_settle_teams(conn, d, now):
                continue
            locks = conn.execute("SELECT team, is_correct, locked_at FROM doubles_team_q WHERE match_id = ? AND q_no = ? "
                                 "AND choice IS NOT NULL ORDER BY locked_at, rowid", (d["id"], n)).fetchall()
            over = False
            if any(l["is_correct"] for l in locks):
                over = True                                 # a team got it right
            elif len(locks) >= 2:
                over = True                                 # both teams wrong: no point
            elif len(locks) == 1 and now >= locks[0]["locked_at"] + WRONG_ANSWER_LOCKOUT_SECONDS:
                over = True                                 # the other team had its time to solve it
            if not over:
                break
            conn.execute("UPDATE doubles_matches SET q_ended = ? WHERE code = ? AND cur_q = ? AND q_ended IS NULL",
                         (now, code, n))
            continue
        if now < d["q_ended"] + REVEAL_SECONDS:             # 3) the answer is on screen: wait, then move on
            break
        if n < d["num_questions"]:
            conn.execute("UPDATE doubles_matches SET cur_q = cur_q + 1, q_started = ?, q_ended = NULL "
                         "WHERE code = ? AND cur_q = ? AND q_ended IS NOT NULL", (d["q_ended"] + REVEAL_SECONDS, code, n))
        else:
            a, b = doubles_scores(conn, d)
            doubles_finish(conn, d, "A" if a > b else "B" if b > a else None, "completed")
    return conn.execute("SELECT * FROM doubles_matches WHERE code = ?", (code,)).fetchone()


def doubles_reactions(conn, match_id, now):
    """The newest reaction of each of the four players, only while it is still fresh (REACTION_SHOW_SECONDS).
    Everybody in the match gets all of them: the other team sees them too. The id lets the browser show each once."""
    out = {}
    for r in conn.execute("SELECT username, id, reaction, created_at FROM doubles_reactions WHERE id IN "
                          "(SELECT MAX(id) FROM doubles_reactions WHERE match_id = ? GROUP BY username)", (match_id,)):
        if now - r["created_at"] < REACTION_SHOW_SECONDS:
            out[r["username"]] = {"id": r["id"], "key": r["reaction"], "age": round(now - r["created_at"], 1)}
    return out


def doubles_state(conn, d, me):
    """Everything the doubles screen needs for ONE player. Only that player's own team's picks are in it:
    the other team's selection never leaves the server."""
    now = time.time()
    players = conn.execute("SELECT username, team, seen, away_since FROM doubles_players WHERE match_id = ? ORDER BY username",
                           (d["id"],)).fetchall()
    my_team = next(p["team"] for p in players if p["username"] == me)
    mates = [p for p in players if p["team"] == my_team and p["username"] != me]
    mate = mates[0]["username"] if mates else None
    opps = [p["username"] for p in players if p["team"] != my_team]
    n = d["cur_q"]
    a, b = doubles_scores(conn, d)
    mine, theirs = (a, b) if my_team == "A" else (b, a)
    s = {"me": me, "mate": mate, "opps": opps, "my_label": " & ".join([me] + ([mate] if mate else [])),
         "opp_label": " & ".join(opps), "total": d["num_questions"], "question_no": n, "display_no": n,
         "my_score": mine, "opp_score": theirs, "has_next": n < d["num_questions"], "mode": "doubles",
         "lock_seconds": QUESTION_LOCK_SECONDS}
    if d["status"] != "playing":
        s["phase"] = d["status"]
        return s
    if now < d["q_started"]:
        s["phase"] = "countdown"
        s["seconds_to_start"] = d["q_started"] - now
        return s
    if d["q_ended"] is None:
        s["phase"] = "question"
        s["elapsed"] = max(0.0, now - d["q_started"])
        s["lock_left"] = max(0.0, d["q_started"] + QUESTION_LOCK_SECONDS - now)
    else:
        s["phase"] = "reveal"
        s["seconds_to_next"] = max(0.0, d["q_ended"] + REVEAL_SECONDS - now)
    q = conn.execute("SELECT image_path, correct_option, level FROM questions WHERE id = ?", (doubles_q_id(d, n),)).fetchone()
    s["reactions"] = doubles_reactions(conn, d["id"], now)         # {username: {id, key, age}}, all four players
    s["image"] = url_for("static", filename=q["image_path"])
    s["level"] = q["level"]                                         # 'main' / 'advanced': the ADV badge
    row = conn.execute("SELECT * FROM doubles_team_q WHERE match_id = ? AND q_no = ? AND team = ?",
                       (d["id"], n, my_team)).fetchone()
    names = [me] + ([mate] if mate else [])
    picks = {r["username"]: r["choice"] for r in conn.execute(
        "SELECT username, choice FROM doubles_picks WHERE match_id = ? AND q_no = ? AND username IN (%s)"
        % ",".join("?" * len(names)), [d["id"], n, *names])}
    s["my_pick"] = picks.get(me)
    s["mate_pick"] = picks.get(mate) if mate else None
    locked = row is not None and row["choice"] is not None
    s["team_choice"] = row["choice"] if locked else None
    s["team_correct"] = bool(row["is_correct"]) if locked else None
    s["mismatch"] = bool(row is not None and not locked and row["mismatch_at"] is not None
                         and now < row["mismatch_at"] + DOUBLES_MISMATCH_SECONDS)
    s["mismatches"] = row["mismatches"] if row is not None else 0
    s["mate_gone"] = bool(mates and now - mates[0]["seen"] > DOUBLES_GONE_SECONDS)
    if s["phase"] == "question":                                  # who has their tab hidden right now
        s["mate_away"] = bool(mates and mates[0]["away_since"] is not None)
        s["opp_away"] = [p["username"] for p in players if p["team"] != my_team and p["away_since"] is not None]
    else:                                                         # who made their team lose this question by leaving the tab
        s["away_loss"] = doubles_away_loss_of(conn, d["id"], n, my_team)
    if s["phase"] == "question":
        first_wrong = conn.execute(
            "SELECT team, locked_at FROM doubles_team_q WHERE match_id = ? AND q_no = ? AND choice IS NOT NULL "
            "AND is_correct = 0 ORDER BY locked_at, rowid LIMIT 1", (d["id"], n)).fetchone()
        s["lockout_active"] = first_wrong is not None
        s["my_locked_out"] = first_wrong is not None and first_wrong["team"] == my_team
        s["lockout_seconds_left"] = (max(0, first_wrong["locked_at"] + WRONG_ANSWER_LOCKOUT_SECONDS - now)
                                     if first_wrong is not None else 0)
        s["lockout_seconds"] = WRONG_ANSWER_LOCKOUT_SECONDS
    else:
        s["correct_option"] = q["correct_option"]
        w = doubles_q_winner(conn, d["id"], n)
        s["q_winner"] = "me" if w == my_team else ("opponent" if w else None)
    return s


@app.route("/doubles/duel/<code>")
@login_required
def doubles_duel(code):
    with db() as conn:
        d, me, team = my_doubles(conn, code)
        d = doubles_advance(conn, code)
        if d["status"] == "finished":
            return redirect(url_for("doubles_result", code=code))
        players = conn.execute("SELECT username, team FROM doubles_players WHERE match_id = ? ORDER BY username",
                               (d["id"],)).fetchall()
        mine = [me] + [p["username"] for p in players if p["team"] == team and p["username"] != me]
        opps = [p["username"] for p in players if p["team"] != team]
        lnames = {r["tier"]: r["name"] for r in conn.execute("SELECT tier, name FROM leagues")}
        vs_cards = {}
        for who in mine + opps:                             # what the V/S intro shows for each player: league + Elo tier
            row = conn.execute("SELECT league FROM users WHERE username = ?", (who,)).fetchone()
            tier = (row["league"] if row else None) or 1
            vs_cards[who] = {"league_tier": tier, "league_name": lnames.get(tier, ""),
                             "elo": rating_card(d["subject"], *get_rating(conn, who, d["subject"]))}   # Elo tier in this subject
        doubles_touch(conn, d["id"], me)
        report_targets = doubles_report_targets(conn, d, me, team)
    return render_template("doubles_duel.html", code=code, me=me, my_team=mine, opp_team=opps, vs_cards=vs_cards,
                           my_label=" & ".join(mine), opp_label=" & ".join(opps), report_targets=report_targets,
                           report_url=url_for("doubles_report", code=code), report_reasons=DOUBLES_REPORT_REASONS)


@app.route("/api/doubles/<code>/state")
@login_required
def doubles_state_api(code):
    """HTTP fallback for the match screen (the socket normally pushes this)."""
    with db() as conn:
        d, me, team = my_doubles(conn, code)
        doubles_touch(conn, d["id"], me)
        d = doubles_advance(conn, code)
        return no_store(jsonify(doubles_state(conn, d, me)))


@app.route("/api/doubles/<code>/pick", methods=["POST"])
@login_required
def doubles_pick(code):
    """A player taps an option (choice 'a'-'d') or taps their pick again to take it back (choice null).
    The pick shows yellow to the player's team. If the teammate already picked the SAME option the team's answer
    is locked; a DIFFERENT option: both stay yellow for a moment, then reset and both pick again."""
    data = request.get_json(silent=True) or {}
    choice, q_no = data.get("choice"), data.get("q_no")
    choice = str(choice).lower() if choice is not None else None
    if (choice is not None and choice not in ("a", "b", "c", "d")) or not isinstance(q_no, int) or not 1 <= q_no <= MAX_QUESTIONS:
        return jsonify(error="bad request"), 400
    with db() as conn:
        d, me, team = my_doubles(conn, code)
        doubles_touch(conn, d["id"], me)
        d = doubles_advance(conn, code)
        now = time.time()
        if d["status"] != "playing" or d["cur_q"] != q_no or d["q_ended"] is not None or now < d["q_started"]:
            return jsonify(result="closed")
        if now < d["q_started"] + QUESTION_LOCK_SECONDS:
            return jsonify(result="locked")                 # the options are locked for the first seconds of every question
        row = conn.execute("SELECT * FROM doubles_team_q WHERE match_id = ? AND q_no = ? AND team = ?",
                           (d["id"], q_no, team)).fetchone()
        if row is not None and row["choice"] is not None:
            return jsonify(result="already")                # my team's answer is already final
        if row is not None and row["mismatch_at"] is not None and now < row["mismatch_at"] + DOUBLES_MISMATCH_SECONDS:
            return jsonify(result="wait")                   # the picks are about to reset
        if choice is None:
            conn.execute("DELETE FROM doubles_picks WHERE match_id = ? AND q_no = ? AND username = ?", (d["id"], q_no, me))
            return jsonify(result="cleared", my_pick=None)
        conn.execute("INSERT OR REPLACE INTO doubles_picks (match_id, q_no, username, choice, picked_at) VALUES (?, ?, ?, ?, ?)",
                     (d["id"], q_no, me, choice, now))
        mate = conn.execute("SELECT username, seen FROM doubles_players WHERE match_id = ? AND team = ? AND username != ?",
                            (d["id"], team, me)).fetchone()
        mate_gone = mate is None or now - mate["seen"] > DOUBLES_GONE_SECONDS
        mate_pick = (conn.execute("SELECT choice FROM doubles_picks WHERE match_id = ? AND q_no = ? AND username = ?",
                                  (d["id"], q_no, mate["username"])).fetchone() if mate is not None else None)
        if mate_pick is None and not mate_gone:
            return jsonify(result="waiting", my_pick=choice)    # yellow: the teammate has to pick the same one
        if mate_gone or mate_pick["choice"] == choice:
            if not doubles_lock(conn, d, q_no, team, choice, now):
                return jsonify(result="already")
            doubles_advance(conn, code)
            mine = conn.execute("SELECT is_correct FROM doubles_team_q WHERE match_id = ? AND q_no = ? AND team = ?",
                                (d["id"], q_no, team)).fetchone()
            if mine["is_correct"]:
                result = "won" if doubles_q_winner(conn, d["id"], q_no) == team else "late"
            else:
                wrong = conn.execute("SELECT COUNT(*) FROM doubles_team_q WHERE match_id = ? AND q_no = ? AND is_correct = 0",
                                     (d["id"], q_no)).fetchone()[0]
                result = "wrong_draw" if wrong >= 2 else "wrong_lockout"
            return jsonify(result=result, my_pick=choice)
        # different options: both stay yellow for a moment, then the picks reset (doubles_settle_teams)
        conn.execute("INSERT OR IGNORE INTO doubles_team_q (match_id, q_no, team) VALUES (?, ?, ?)", (d["id"], q_no, team))
        conn.execute("UPDATE doubles_team_q SET mismatch_at = ?, mismatches = mismatches + 1 "
                     "WHERE match_id = ? AND q_no = ? AND team = ? AND choice IS NULL", (now, d["id"], q_no, team))
        return jsonify(result="mismatch", my_pick=choice)


# ---- team chat: only the two players of a team. A message is stored with its team and pushed ONLY to the sockets of
# that team's players, so the other team never receives it (and its history request only ever returns its own team's).
# ---- chat word filter: sexual words and abusive words are replaced with ***. Applied on the server before a message is
# stored or sent, so neither teammate (nor the history) ever sees the original.
# What counts: sexual words, slurs, strong insults and strong profanity, plus common Hindi / Hinglish abuse.
# NOT censored on purpose (mild negative words): trash, dumb, stupid, idiot, loser, moron, suck, crap, damn, hell, shit ...
# Add or remove words in the two lists below. Words are matched whole (so "class", "sextant", "cocktail", "grape"
# are fine) and with common endings (-s -ed -er -ing -y). Repeated letters, leet (b!tch, m@darchod), accents, wide
# letters, invisible characters and spacing out (f u c k) are caught too.
CHAT_BAD_WORDS = (
    # sexual
    "sex", "sexy", "sexting", "porn", "porno", "nude", "nudes", "boob", "boobs", "tits", "titties", "penis", "vagina",
    "dick", "cock", "pussy", "cum", "blowjob", "handjob", "horny", "orgasm", "masturbate", "masturbation", "fap",
    "dildo", "hentai", "xxx", "rape", "raped", "raping", "rapist", "molest", "pedo", "paedo", "pedophile",
    # abusive: insults, strong profanity, slurs
    "bitch", "bastard", "asshole", "dickhead", "cunt", "whore", "slut", "twat", "wanker", "douche", "douchebag",
    "retard", "retarded", "kys", "nigga", "fag", "tranny", "chink", "kike", "spic", "paki",
    # Hindi / Hinglish abuse
    "bsdk", "bkl", "gandu", "gaandu", "gaand", "lund", "lauda", "loda", "randi", "raand", "bhosda", "bhosdi", "chut",
    "chutiye", "chodu", "chudai", "harami", "haramzada", "haramkhor", "jhatu", "jhaant", "bhenkelode",
)
CHAT_BAD_STEMS = (          # these are censored even INSIDE a longer word (motherfucker, fucktard ...)
    "fuck", "motherf", "madarchod", "maderchod", "behenchod", "bhenchod", "behnchod", "bhosdike", "bhosadike", "chutiya",
    "nigger", "faggot",
)
CHAT_INVISIBLE = re.compile("[\u200b-\u200f\u202a-\u202e\u2060-\u2064\ufeff\u00ad]")
CHAT_LEET = str.maketrans({"@": "a", "4": "a", "3": "e", "1": "i", "!": "i", "0": "o", "$": "s", "5": "s", "7": "t"})


def _chat_rx(words):
    """f+u+c+k+ : every letter may repeat (fuuuck), but a word keeps the letters it has (boob needs two o's, so 'bob' is safe)."""
    return "|".join("".join(re.escape(ch) + "+" for ch in w) for w in sorted(words, key=len, reverse=True))


CHAT_BAD_RX = re.compile(r"(?<![a-z])(?:%s)(?:s|es|ed|er|ers|ing|y|z)?(?![a-z])" % _chat_rx(CHAT_BAD_WORDS))
CHAT_BAD_STEM_RX = re.compile(r"[a-z]*(?:%s)[a-z]*" % _chat_rx(CHAT_BAD_STEMS))
CHAT_KILL_RX = re.compile(r"(?<![a-z])k+i+l+\s+(?:y+o+u+r+|u+r+|y+a+)\s*s+e+l+f+(?![a-z])")       # "kill yourself"
CHAT_SPACED_RX = re.compile(r"(?<![a-z0-9])[a-z0-9](?:[\s._\-*]+[a-z0-9]){2,}(?![a-z0-9])")        # f u c k / f.u.c.k


def _chat_fold(text):
    """Same length as `text`: lower case, accents and wide letters turned into plain letters, leet turned into letters."""
    out = []
    for ch in text:
        base = unicodedata.normalize("NFKD", ch.lower())[:1]
        out.append(base if base else ch)
    return "".join(out).translate(CHAT_LEET)


def censor_chat(text):
    """Returns `text` with sexual words and abusive words replaced by asterisks (same length). Mild words are left alone."""
    text = CHAT_INVISIBLE.sub("", text)
    folded = _chat_fold(text)
    spans = []
    for rx in (CHAT_BAD_RX, CHAT_BAD_STEM_RX, CHAT_KILL_RX):
        spans += [m.span() for m in rx.finditer(folded)]
    for m in CHAT_SPACED_RX.finditer(folded):                  # single letters spread out: join them and look again
        joined = re.sub(r"[\s._\-*]+", "", m.group())
        if CHAT_BAD_RX.search(joined) or CHAT_BAD_STEM_RX.search(joined):
            spans.append(m.span())
    if not spans:
        return text
    chars = list(text)
    for a, b in spans:
        for i in range(a, b):
            chars[i] = "*"
    return "".join(chars)


def doubles_chat_history(conn, match_id, team, after=0):
    rows = conn.execute("SELECT id, username, body FROM doubles_chat WHERE match_id = ? AND team = ? AND id > ? "
                        "ORDER BY id DESC LIMIT ?", (match_id, team, after, DOUBLES_CHAT_HISTORY)).fetchall()
    return [{"id": r["id"], "user": r["username"], "text": r["body"]} for r in reversed(rows)]


def doubles_chat_push(code, team_users, msg):
    """Send one chat message to the open match pages of this team's players (and nobody else)."""
    with _rt_lock:
        sids = [sid for sid, user in (_dbl_rooms.get(code) or {}).items() if user in team_users]
    for sid in sids:
        socketio.emit("doubles_chat", msg, to=sid)


@app.route("/api/doubles/<code>/chat", methods=["GET", "POST"])
@login_required
def doubles_chat(code):
    """GET ?after=<id>: my team's messages after that id (fallback when the socket is down).
    POST {text}: say something to my team. Answers {ok, message}."""
    with db() as conn:
        d, me, team = my_doubles(conn, code)
        if request.method == "GET":
            return no_store(jsonify(messages=doubles_chat_history(conn, d["id"], team, request.args.get("after", type=int) or 0)))
        if d["status"] != "playing":
            return jsonify(error="The match is over."), 409
        text = (request.get_json(silent=True) or {}).get("text")
        if not isinstance(text, str):
            return jsonify(error="bad request"), 400
        text = " ".join(CHAT_INVISIBLE.sub("", text).split())[:DOUBLES_CHAT_MAX]     # one line, no stray spaces
        if not text:
            return jsonify(error="Type a message first."), 400
        clean = censor_chat(text)                                  # sexual / abusive words become ***; only this is stored
        censored = clean != text
        text = clean
        now = time.time()
        recent = conn.execute("SELECT COUNT(*) FROM doubles_chat WHERE match_id = ? AND username = ? AND created_at > ?",
                              (d["id"], me, now - DOUBLES_CHAT_WINDOW)).fetchone()[0]
        if recent >= DOUBLES_CHAT_BURST:
            return jsonify(error="Slow down a little."), 429
        cur = conn.execute("INSERT INTO doubles_chat (match_id, team, username, body, created_at) VALUES (?, ?, ?, ?, ?)",
                           (d["id"], team, me, text, now))
        msg = {"id": cur.lastrowid, "user": me, "text": text}
        team_users = {r["username"] for r in conn.execute(
            "SELECT username FROM doubles_players WHERE match_id = ? AND team = ?", (d["id"], team))}
    doubles_chat_push(code, team_users, msg)                       # after the commit
    return jsonify(ok=True, message=msg, censored=censored)


@app.route("/api/doubles/<code>/react", methods=["POST"])
@login_required
def doubles_react(code):
    """Send a preset reaction (same keys, cooldown and limit as a 1v1 duel). Works while a question is open or during
    the reveal pause, not during the countdown. All four players of the match see it."""
    key = (request.get_json(silent=True) or {}).get("key")
    if key not in REACTION_KEYS:
        return jsonify(result="invalid"), 400
    with db() as conn:
        d, me, team = my_doubles(conn, code)
        doubles_touch(conn, d["id"], me)
        d = doubles_advance(conn, code)
        now = time.time()
        if d["status"] != "playing" or now < d["q_started"]:
            return jsonify(result="closed")
        count, last = conn.execute("SELECT COUNT(*), MAX(created_at) FROM doubles_reactions "
                                   "WHERE match_id = ? AND username = ?", (d["id"], me)).fetchone()
        if count >= REACTION_MAX_PER_DUEL or (last is not None and now - last < REACTION_COOLDOWN):
            return jsonify(result="rate_limited")
        conn.execute("INSERT INTO doubles_reactions (match_id, username, reaction, created_at) VALUES (?, ?, ?, ?)",
                     (d["id"], me, key, now))
    return jsonify(result="sent")


# Reporting in doubles: any of the other three players of the match. The reasons depend on who it is.
DOUBLES_REPORT_REASONS = {
    "teammate": (("trash_talk", "Trash talk"), ("throwing", "Throwing intentionally"),
                 ("profile", "Inappropriate profile picture"), ("username", "Inappropriate username"),
                 ("cheating", "Cheating")),
    "opponent": (("profile", "Inappropriate profile picture"), ("username", "Inappropriate username"),
                 ("cheating", "Cheating")),
}
DOUBLES_REASON_NAMES = {k: v for rs in DOUBLES_REPORT_REASONS.values() for k, v in rs}      # for the admin pages


def doubles_report_targets(conn, d, me, team):
    """The three players this player can report (teammate first), and whether each was already reported."""
    done = {r["target"] for r in conn.execute("SELECT target FROM doubles_reports WHERE match_id = ? AND reporter = ?",
                                              (d["id"], me))}
    out = []
    for p in conn.execute("SELECT username, team FROM doubles_players WHERE match_id = ? AND username != ? "
                          "ORDER BY username", (d["id"], me)):
        out.append({"username": p["username"], "relation": "teammate" if p["team"] == team else "opponent",
                    "reported": p["username"] in done})
    out.sort(key=lambda t: t["relation"] != "teammate")
    return out


@app.route("/api/doubles/<code>/report", methods=["POST"])
@login_required
def doubles_report(code):
    """Report the teammate or one of the two rivals (JSON: target, reason). Only adds a row for an admin to look at;
    nobody is penalised automatically. One report per target per match. Who the target is (teammate / rival) comes
    from the match, never from the request, and the reason must be one that exists for that kind of player."""
    if not csrf_ok():
        return jsonify(error="Please reload the page and try again."), 400
    data = request.get_json(silent=True) or {}
    target, reason = str(data.get("target") or ""), str(data.get("reason") or "")
    with db() as conn:
        d, me, team = my_doubles(conn, code)
        row = conn.execute("SELECT team FROM doubles_players WHERE match_id = ? AND username = ?",
                           (d["id"], target)).fetchone()
        if row is None or target == me:
            return jsonify(error="Pick a player from this match."), 400
        relation = "teammate" if row["team"] == team else "opponent"
        if reason not in dict(DOUBLES_REPORT_REASONS[relation]):
            return jsonify(error="Pick a reason."), 400
        cur = conn.execute("INSERT OR IGNORE INTO doubles_reports (match_id, reporter, target, relation, reason) "
                           "VALUES (?, ?, ?, ?, ?)", (d["id"], me, target, relation, reason))
    return jsonify(result="reported" if cur.rowcount == 1 else "already")


@app.route("/doubles/result/<code>")
@login_required
def doubles_result(code):
    """Same result screen as a 1v1 duel (result.html look), with the team: both pictures merged, the teammate's
    XP / Elo change beside them, and everything about the logged-in player (rewards, rating, stats, review)."""
    with db() as conn:
        d, me, team = my_doubles(conn, code)
        d = doubles_advance(conn, code)
        if d["status"] != "finished":
            return redirect(url_for("doubles_duel", code=code))
        subj = d["subject"]
        players = conn.execute("SELECT username, team, correct, xp, elo_before, elo_after FROM doubles_players WHERE match_id = ? "
                               "ORDER BY username", (d["id"],)).fetchall()
        a, b = doubles_scores(conn, d)
        my_pts, opp_pts = (a, b) if team == "A" else (b, a)
        other = "B" if team == "A" else "A"
        rows = []
        for i, qid in enumerate(json.loads(d["question_ids"]), start=1):
            qrow = conn.execute("SELECT image_path, correct_option, level FROM questions WHERE id = ?", (qid,)).fetchone()
            tq = {r["team"]: r for r in conn.execute("SELECT team, choice, is_correct FROM doubles_team_q "
                                                    "WHERE match_id = ? AND q_no = ?", (d["id"], i))}
            w = doubles_q_winner(conn, d["id"], i)
            rows.append({"no": i, "image": qrow["image_path"], "level": qrow["level"], "question_id": qid,
                         "bookmarked": is_bookmarked(conn, me, qid),
                         "marks": review_marks("single", qrow["correct_option"], tq[team]["choice"] if team in tq else None),
                         "reported": is_question_reported(conn, me, qid),
                         "correct": qrow["correct_option"].upper(),
                         "mine": (tq[team]["choice"] or "").upper() if team in tq else "",
                         "theirs": (tq[other]["choice"] or "").upper() if other in tq else "",
                         "who": "You" if w == team else "Opponent" if w else "Nobody", "skipped": False,
                         "away_note": doubles_away_note(conn, d["id"], i, team)})
        mp = next(p for p in players if p["username"] == me)
        games = {p["username"]: get_rating(conn, p["username"], subj)[1] for p in players}
        # the team lists: me first, then the teammate (with their XP and Elo change for the arrow badge)
        def card(p):
            delta = None if p["elo_before"] is None else int(round(p["elo_after"] - p["elo_before"]))
            return {"username": p["username"], "xp": p["xp"], "delta": delta}
        mine = sorted((card(p) for p in players if p["team"] == team), key=lambda c: c["username"] != me)
        opps = [card(p) for p in players if p["team"] != team]

        xp_gain = mp["xp"]
        elo = None                                          # the rating change, when this match was rated
        if mp["elo_before"] is not None:
            before, after = mp["elo_before"], mp["elo_after"]
            my_games = games[me]
            elo = rating_card(subj, after, my_games)
            elo["delta"] = int(round(after - before))
            elo["before"] = int(round(before))
            old_no, old_name = elo_tier(before)
            elo["tier_before"] = old_name
            elo["promoted"] = elo["tier"] > old_no
            elo["demoted"] = elo["tier"] < old_no
            elo["win_chance"] = None                        # team average vs team average, once all four are ranked
            if all(p["elo_before"] is not None for p in players) and all(g >= ELO_RANKED_AFTER for g in games.values()):
                avg = lambda t: sum(p["elo_before"] for p in players if p["team"] == t) / 2
                elo["win_chance"] = round(100 / (1 + 10 ** ((avg(other) - avg(team)) / 400)))
            elo["opp"] = {"name": "", "ranked": False, "tier": 1, "tier_name": "", "games": 0}
            elo["segments"] = elo_segments(before, after)
            # a promotion earned by THIS match (or the match that finished the placement): same rule as a 1v1 duel
            elo["promo"] = None
            if elo["ranked"]:
                if elo["promoted"] and my_games - 1 >= ELO_RANKED_AFTER:
                    elo["promo"] = {"from": old_no, "to": elo["tier"], "from_name": old_name, "to_name": elo["tier_name"]}
                elif my_games == ELO_RANKED_AFTER:
                    elo["promo"] = {"from": 0, "to": elo["tier"], "from_name": "Unranked", "to_name": elo["tier_name"]}
            nxt = next((t for t in reversed(ELO_TIERS) if t[0] > after), None)
            elo["next"] = ({"name": nxt[2], "low": nxt[0], "to_go": int(math.ceil(nxt[0] - after))} if nxt else None)
        elo_now = None                                      # not rated (nobody finished etc.): show where the player stands
        if elo is None:
            cur_rating, cur_games = get_rating(conn, me, subj)
            elo_now = rating_card(subj, cur_rating, cur_games)
            if elo_now["ranked"]:
                elo_now["segments"] = elo_segments(cur_rating, cur_rating)
                nxt_now = next((t for t in reversed(ELO_TIERS) if t[0] > cur_rating), None)
                elo_now["next"] = ({"name": nxt_now[2], "low": nxt_now[0], "to_go": int(math.ceil(nxt_now[0] - cur_rating))}
                                   if nxt_now else None)
        ratings = rating_summary(conn, me)
        for rt in ratings:
            rt["segments"] = elo_segments(rt["rating"], rt["rating"])
        report_targets = doubles_report_targets(conn, d, me, team)
        urow = conn.execute("SELECT xp FROM users WHERE username = ?", (me,)).fetchone()
        xp_now = urow["xp"] if urow else 0
        answered, correct_n = conn.execute(
            "SELECT COUNT(*), COALESCE(SUM(is_correct), 0) FROM doubles_team_q WHERE match_id = ? AND team = ? "
            "AND choice IS NOT NULL", (d["id"], team)).fetchone()
        stats = {"correct": int(correct_n), "answered": int(answered), "questions": len(rows),
                 "accuracy": round(100 * correct_n / answered) if answered else 0,
                 "rank": rank_of(conn, xp_now), "total_xp": xp_now}
    if d["winner_team"] is None:
        headline, outcome = "It's a draw", "draw"
    elif d["winner_team"] == team:
        headline, outcome = "Your team won!", "win"
    else:
        headline, outcome = "Your team lost", "loss"
    note = ""
    if d["finish_reason"] == "forfeit":
        note = ("The other team left the duel." if outcome == "win"
                else "Your team was away too long, so the duel ended." if outcome == "loss"
                else "Both teams left.")
    base = XP_WIN if outcome == "win" else XP_DRAW if (outcome == "draw" and not note) else 0
    with db() as conn:                                      # the tab-away side of this match, for the Rewards card
        away_won = conn.execute("SELECT COUNT(DISTINCT q_no) FROM doubles_away WHERE match_id = ? AND point_team = ?",
                                (d["id"], team)).fetchone()[0]
        away_q = conn.execute("SELECT COUNT(*) FROM doubles_away WHERE match_id = ? AND username = ?",
                              (d["id"], me)).fetchone()[0]
    away_bonus = round(XP_PER_CORRECT * AWAY_WIN_SHARE * away_won, 2)
    away_xp_pen, away_elo_pen = DOUBLES_AWAY_XP_PENALTY * away_q, DOUBLES_AWAY_ELO_PENALTY * away_q
    full = (base + XP_PER_CORRECT * (stats["correct"] + AWAY_WIN_SHARE * away_won)) * DOUBLES_XP_SHARE
    xp_note = "Doubles pays %d%% of a normal duel's XP." % round(DOUBLES_XP_SHARE * 100)
    if xp_gain + away_xp_pen < math.ceil(full - 1e-9):
        xp_note += " You got less because you played these opponents a lot recently."
    if away_won:
        xp_note += (" %d question%s won because the other team left the tab paid %d%% of the usual XP."
                    % (away_won, "" if away_won == 1 else "s", round(AWAY_WIN_SHARE * 100)))
    if away_q:
        xp_note += (" You left the tab on %d question%s: -%d XP and -%d Elo."
                    % (away_q, "" if away_q == 1 else "s", away_xp_pen, away_elo_pen))
    return render_template("doubles_result.html", code=code, me=me, mine=mine, opps=opps,
                           my_pts=my_pts, opp_pts=opp_pts, headline=headline, outcome=outcome, note=note, rows=rows,
                           xp_gain=xp_gain, xp_note=xp_note, elo=elo, elo_now=elo_now, stats=stats, ratings=ratings,
                           subject=subj, xp_win=XP_WIN, xp_draw=XP_DRAW, xp_correct=XP_PER_CORRECT,
                           away_won=away_won, away_bonus=away_bonus, away_q=away_q, away_xp_pen=away_xp_pen,
                           report_targets=report_targets, report_url=url_for("doubles_report", code=code),
                           report_reasons=DOUBLES_REPORT_REASONS)


@app.route("/api/challenge/formula", methods=["POST"])
@login_required
def challenge_formula():
    """Formula rapid fire: challenge a friend. JSON: to, subject, syllabus. Same invite system as
    /api/challenge/send, but the lobby is a rapid fire one. Returns {url: lobby page}."""
    data = request.get_json(silent=True) or {}
    to, subject = data.get("to"), data.get("subject")
    syllabus = data.get("syllabus", DEFAULT_SYLLABUS)
    me = session["username"]
    if not isinstance(to, str) or subject not in SUBJECTS or syllabus not in SYLLABI:
        return jsonify(error="Pick a player, a subject and a class."), 400
    if to == me:
        return jsonify(error="You can't challenge yourself."), 400
    with db() as conn:
        if conn.execute("SELECT 1 FROM users WHERE username = ? AND banned = 0 AND is_bot = 0 AND is_guest = 0",
                        (to,)).fetchone() is None:
            return jsonify(error="That player doesn't exist."), 404
        code, error = send_duel_invite(conn, me, to, subject, syllabus, time.time(), mode="formula")
    if error:
        return jsonify(error=error), 409
    return jsonify(url=url_for("lobby", code=code))


@app.route("/api/players/search")
@login_required
def players_search():
    """Usernames containing q (prefix matches first). Banned players, bots and yourself never show.
    Any player can be found (no follow needed). An empty q returns the players you follow (online first),
    as quick picks. "following" says whether you follow that player."""
    q = request.args.get("q", "").strip()
    me = session["username"]
    if q and (len(q) > 20 or not re.fullmatch(r"[A-Za-z0-9_]+", q)):
        return no_store(jsonify(players=[]))
    with db() as conn:
        if not q:
            rows = conn.execute(
                """SELECT u.username, u.xp, u.last_seen, 1 AS fol FROM follows f
                     JOIN users u ON u.username = f.followee
                    WHERE f.follower = ? AND u.banned = 0 AND u.is_bot = 0 AND u.is_guest = 0
                    ORDER BY (u.last_seen IS NULL), u.last_seen DESC, u.username LIMIT 8""", (me,)).fetchall()
        else:
            rows = conn.execute(
                """SELECT username, xp, last_seen,
                          EXISTS(SELECT 1 FROM follows f WHERE f.follower = ? AND f.followee = users.username) AS fol
                     FROM users
                    WHERE banned = 0 AND is_bot = 0 AND is_guest = 0 AND username != ?
                      AND instr(lower(username), lower(?)) > 0
                    ORDER BY instr(lower(username), lower(?)), xp DESC, username LIMIT 8""",
                (me, me, q, q)).fetchall()
    return no_store(jsonify(players=[
        {"username": r["username"], "xp": r["xp"], "online": is_online(r["last_seen"]),
         "avatar": avatar_url(r["username"]), "following": bool(r["fol"])} for r in rows]))


# ---------------------------------------------------------------- lobby helpers
class NotEnoughQuestions(Exception):
    pass


def make_code():
    return str(random.randint(1, 9999)).zfill(4)


def read_settings():
    """Subject and syllabus from the home page form (None if invalid). Form fields:
    "subject" and "syllabus". There is no question-count field any more: the server draws
    the count itself (random_question_count) and ignores an "amount" field if one is sent."""
    subject = request.form.get("subject", "")
    syllabus = request.form.get("syllabus", DEFAULT_SYLLABUS).strip()
    if subject not in SUBJECTS or syllabus not in SYLLABI:
        return None
    return subject, syllabus


def random_question_count():
    """How many real questions a new duel has: MIN_QUESTIONS to MAX_QUESTIONS, at random."""
    return random.randint(MIN_QUESTIONS, MAX_QUESTIONS)


def pick_question_ids(conn, subject, amount, syllabus):
    """Random PLAIN (A-D single answer) question ids, filtered by syllabus. Used by doubles; 1v1 duels and
    practice use pick_practice_question_ids, which also mixes in Advanced questions.
         "JE"  -> any grade (full JEE syllabus)
         "11"  -> only questions with grade = 11
         "12"  -> only questions with grade = 12"""
    if syllabus == "JE":
        rows = conn.execute(
            "SELECT id FROM questions WHERE subject = ? AND image_path NOT LIKE 'formula/%' AND " + plain_sql()
            + " ORDER BY RANDOM() LIMIT ?", (subject, amount)).fetchall()
    else:
        rows = conn.execute(
            "SELECT id FROM questions WHERE subject = ? AND grade = ? AND image_path NOT LIKE 'formula/%' AND "
            + plain_sql() + " ORDER BY RANDOM() LIMIT ?", (subject, int(syllabus), amount)).fetchall()
    return [r["id"] for r in rows]


def is_formula(d):
    """True for a Formula rapid fire lobby / duel (lobbies.mode)."""
    return d["mode"] == "formula"


def pick_formula_question_ids(conn, subject, amount, syllabus):
    """Random ids (in the questions table) of formula questions: same syllabus rule as pick_question_ids.
    Each formula question has a stub row in questions (made by putformula.py) so q1_id ... can point at it."""
    sql, args = "SELECT id FROM questions WHERE subject = ? AND image_path LIKE 'formula/%'", [subject]
    if syllabus != "JE":
        sql += " AND grade = ?"
        args.append(int(syllabus))
    rows = conn.execute(sql + " ORDER BY RANDOM() LIMIT ?", args + [amount]).fetchall()
    return [r["id"] for r in rows]


def formula_content(conn, question_id):
    """{"question": ..., "options": {"a": ..., ...}} for a question id, or None if it is a normal image question."""
    row = conn.execute("SELECT image_path FROM questions WHERE id = ?", (question_id,)).fetchone()
    if row is None or not row["image_path"].startswith(FORMULA_STUB):
        return None
    f = conn.execute("SELECT * FROM formula_questions WHERE id = ?", (int(row["image_path"][len(FORMULA_STUB):]),)).fetchone()
    if f is None:
        return None
    return {"question": f["question"], "options": {c: f["option_" + c] for c in "abcd"}}


def lock_seconds(d):
    """Seconds the options stay locked when a question opens: 10 in a normal duel, none in rapid fire."""
    return 0 if is_formula(d) else QUESTION_LOCK_SECONDS


def create_lobby(conn, host, subject, syllabus, public, invited=None, amount=None, chapters=None, mode="normal"):
    """Insert a waiting lobby with random questions picked now (so both players
    get the same ones). Returns the lobby code. invited = the one player who may take
    the guest seat (a lobby made for a duel invite); None = anyone with the code.
    The number of questions is drawn here, at random (MIN_QUESTIONS to MAX_QUESTIONS), and
    saved in lobbies.num_questions, so both players always play the same number."""
    # tidy up: very old lobbies, and my own abandoned waiting lobbies
    conn.execute("DELETE FROM lobbies WHERE created_at < datetime('now', '-1 day')")
    conn.execute("DELETE FROM lobbies WHERE status = 'waiting' "
                 "AND created_at < datetime('now', '-1 hour')")
    conn.execute("DELETE FROM lobbies WHERE host_id = ? AND status = 'waiting'", (host,))
    try:
        purge_guests(conn)                # old guests and links (no-login challenge links)
    except sqlite3.OperationalError:
        pass                              # the guest tables are made by check_schema at start-up
    cancel_invites_from(conn, host)       # a player has ONE waiting lobby, so a new one replaces the old invite

    # pick the spare question(s) now too, so both players get the same ones
    explicit = amount is not None        # only code that passes an exact count: never shrink it.
    if mode == "formula":                # rapid fire: its own question count (5-10), no chapter choice
        chapters = None
        if not explicit:
            amount = random.randint(FORMULA_MIN_QUESTIONS, FORMULA_MAX_QUESTIONS)
    elif not explicit:                   # Every duel (friend challenges too) draws MIN..MAX at random.
        amount = random_question_count()
    if mode == "formula":
        picked = pick_formula_question_ids(conn, subject, amount + MAX_SKIPS, syllabus)
    else:                                # same picker as solo practice (chapters = None: every chapter). About 1 question
        picked = pick_practice_question_ids(conn, subject, syllabus, chapters, amount)     # in 3 is Advanced, for BOTH players,
        picked += pick_practice_question_ids(conn, subject, syllabus, chapters, MAX_SKIPS,  # spare question included
                                             exclude=picked)
    if len(picked) < amount + MAX_SKIPS:
        if explicit:
            raise NotEnoughQuestions()
        # a small question bank: play as many as there are (spare included), but never fewer
        # than MIN_QUESTIONS
        amount = len(picked) - MAX_SKIPS
        if amount < (FORMULA_MIN_QUESTIONS if mode == "formula" else MIN_QUESTIONS):
            raise NotEnoughQuestions()
    ids = picked + [None] * (MAX_SLOTS - len(picked))
    # lobbies.chapters: JSON list of the chosen chapters ("[]" = all chapters) when a player chose the
    # settings (friend challenge); NULL for a duel with no chapter choice. The question count is random either way
    chapters_json = json.dumps(list(chapters or [])) if chapters is not None else None
    marks = ", ".join("?" * (10 + MAX_SLOTS))

    for _ in range(30):
        code = make_code()
        try:
            conn.execute(
                f"""INSERT INTO lobbies (code, host_id, is_public, subject, num_questions,
                                        syllabus, invited, chapters, mode, {QUESTION_COLS}, host_seen)
                   VALUES ({marks})""",
                (code, host, public, subject, amount, syllabus, invited, chapters_json, mode,
                 *ids, time.time()),
            )
            return code
        except sqlite3.IntegrityError as e:
            if "lobbies.code" in str(e):      # code already used: try another
                continue
            raise                             # a real problem (e.g. unknown user)
    raise RuntimeError("could not find a free lobby code")


def claim_lobby(conn, code, me, lobby_id=None):
    """Take the guest seat. ONE conditional UPDATE, so if two people try at the
    same moment only one of them gets rowcount == 1.
    A lobby made for a duel invite (lobbies.invited) can only be claimed by the invited
    player, so guessing its 4-digit code gets nobody in. lobby_id (optional) must also
    match: the invite popup passes it, because a code can be reused by a later lobby."""
    now = time.time()
    cur = conn.execute(
        """UPDATE lobbies
           SET guest_id = ?, status = 'playing', cur_q = 1,
               q_started = ?, q_ended = NULL, host_seen = ?, guest_seen = ?
           WHERE code = ? AND guest_id IS NULL AND status = 'waiting' AND host_id != ?
             AND (invited IS NULL OR invited = ?)
             AND (? IS NULL OR id = ?)""",
        (me, now + COUNTDOWN_SECONDS, now, now, code, me, me, lobby_id, lobby_id),
    )
    if cur.rowcount != 1:
        return False
    mark_invite_accepted(conn, code, now)     # the invited player joined by the code: close the invite
    return True


# ---------------------------------------------------------------- lobby routes
@app.route("/find", methods=["POST"])
@login_required
def find():
    settings = read_settings()
    if settings is None:
        flash("Pick a subject and a syllabus.")
        return redirect(url_for("duel_random"))
    return find_match(settings[0], settings[1], "normal", "duel_random")


@app.route("/duel/formula/find", methods=["POST"])
@login_required
def formula_find():
    """Formula rapid fire: 'Duel now'. Same matchmaking as /find, but only with other rapid fire lobbies."""
    settings = read_settings()
    if settings is None:
        flash("Pick a subject and a class.")
        return redirect(url_for("formula_rapid"))
    return find_match(settings[0], settings[1], "formula", "formula_rapid")


def find_match(subject, syllabus, mode, back_endpoint):
    me = session["username"]
    try:
        with db() as conn:
            # Skill-based matching: only hosts whose rating is close to mine. The longer a host has
            # waited, the wider the gap they accept (ELO_WINDOW_START + ELO_WINDOW_GROWTH per second),
            # so nobody waits forever. Among the fits, the closest rating goes first.
            my_rating = get_rating(conn, me, subject)[0]
            rows = conn.execute(
                """SELECT code, host_id, (julianday('now') - julianday(created_at)) * 86400 AS waited
                   FROM lobbies
                   WHERE is_public = 1 AND subject = ? AND syllabus = ? AND mode = ?
                     AND status = 'waiting' AND guest_id IS NULL
                     AND host_id != ? AND host_seen > ?
                   ORDER BY id LIMIT 50""",
                (subject, syllabus, mode, me, time.time() - HOST_FRESH_SECONDS),
            ).fetchall()
            fits = []
            for row in rows:
                gap = abs(get_rating(conn, row["host_id"], subject)[0] - my_rating)
                if gap <= ELO_WINDOW_START + ELO_WINDOW_GROWTH * max(0, row["waited"]):
                    fits.append((gap, row["code"]))
            fits.sort(key=lambda f: f[0])            # stable: equal gaps keep the oldest lobby first
            for _gap, code in fits[:5]:
                if claim_lobby(conn, code, me):
                    return redirect(url_for("lobby", code=code))
                # someone else took it first: try the next one
            code = create_lobby(conn, me, subject, syllabus, public=1, mode=mode)
            return redirect(url_for("lobby", code=code))
    except NotEnoughQuestions:
        flash(f"Not enough {subject} questions for the {syllabus} syllabus yet.")
        return redirect(url_for(back_endpoint))


@app.route("/create", methods=["POST"])
@login_required
def create():
    """Private lobby: share the code with a friend."""
    settings = read_settings()
    if settings is None:
        flash("Pick a subject and a syllabus.")
        return redirect(url_for("duel_random"))
    subject, syllabus = settings
    try:
        with db() as conn:
            code = create_lobby(conn, session["username"], subject, syllabus, public=0)
        return redirect(url_for("lobby", code=code))
    except NotEnoughQuestions:
        flash(f"Not enough {subject} questions for the {syllabus} syllabus yet.")
        return redirect(url_for("duel_random"))


@app.route("/join", methods=["POST"])
@login_required
def join():
    """Joining by 4-digit code was removed from the random duels page. Kept as a harmless stub so an old
    page or bookmark that still posts here lands back on the page instead of joining anything."""
    return redirect(url_for("duel_random"))


def open_bot_duel(conn, me):
    """Code of the bot duel this player is still in, or None. (advance() also finishes a duel
    that has run out of time, so an over duel is never offered for resuming.)"""
    old = conn.execute("SELECT code FROM lobbies WHERE host_id = ? AND guest_id = ? "
                       "AND status = 'playing' ORDER BY id DESC LIMIT 1",
                       (me, BOT_USERNAME)).fetchone()
    if old is not None and advance(conn, old["code"])["status"] == "playing":
        return old["code"]
    return None


@app.route("/duel/bot/start", methods=["POST"])
@login_required
def bot_start():
    """Practice vs Bot: a private lobby with the bot in the guest seat, so the duel starts at
    once (no waiting, no matchmaking). Same form fields as the home page: subject, syllabus."""
    settings = read_settings()
    if settings is None:
        flash("Pick a subject and a syllabus.")
        return redirect(url_for("practice"))
    subject, syllabus = settings
    me = session["username"]
    try:
        with db() as conn:
            # a bot duel you are still in (double click, back button): carry on with it
            old_code = open_bot_duel(conn, me)
            if old_code:
                return redirect(url_for("duel", code=old_code))
            code = create_lobby(conn, me, subject, syllabus, public=0)
            if not claim_lobby(conn, code, BOT_USERNAME):       # the bot takes the guest seat
                flash("Could not start the bot duel. Try again.")
                return redirect(url_for("practice"))
        return redirect(url_for("duel", code=code))
    except NotEnoughQuestions:
        flash(f"Not enough {subject} questions for the {syllabus} syllabus yet.")
        return redirect(url_for("practice"))


@app.route("/lobby/<code>/leave", methods=["POST"])
@login_required
def leave(code):
    with db() as conn:
        cur = conn.execute("DELETE FROM lobbies WHERE code = ? AND host_id = ? AND status = 'waiting'",
                           (code, session["username"]))
        if cur.rowcount:                      # leaving an invite's lobby cancels the invite
            cancel_invites_from(conn, session["username"])
    return redirect(url_for("home"))


def my_lobby(conn, code):
    """The lobby row, only if the logged-in user is the host or the guest."""
    d = conn.execute("SELECT * FROM lobbies WHERE code = ?", (code,)).fetchone()
    me = session["username"]
    if d is None or me not in (d["host_id"], d["guest_id"]):
        abort(404)
    return d, me


def skip_cols(d, me):
    """(my skip-vote column, my rival's skip-vote column)"""
    if me == d["host_id"]:
        return "host_skip_q", "guest_skip_q"
    return "guest_skip_q", "host_skip_q"


def set_away(conn, d, me, away):
    """Remember that this player's tab is hidden (away=True) or visible again.
    A repeated 'away' report keeps the ORIGINAL time, so the clock isn't reset."""
    col = "host_away_since" if me == d["host_id"] else "guest_away_since"
    if away:
        conn.execute(f"UPDATE lobbies SET {col} = ? WHERE code = ? AND {col} IS NULL",
                     (time.time(), d["code"]))
    else:
        conn.execute(f"UPDATE lobbies SET {col} = NULL WHERE code = ? AND {col} IS NOT NULL",
                     (d["code"],))


def touch(conn, d, me, min_interval=0):
    """Heartbeat: remember that this player is still here. A socket connection calls this from
    the realtime loop too; min_interval keeps that from writing on every tick."""
    col = "host_seen" if me == d["host_id"] else "guest_seen"
    now = time.time()
    if min_interval and d[col] is not None and now - d[col] < min_interval:
        return
    conn.execute(f"UPDATE lobbies SET {col} = ? WHERE code = ?", (now, d["code"]))


def parse_chapters(text):
    """lobbies.chapters / duel_invites.chapters -> list of names ([] = all chapters), or None when the
    settings were not chosen by a player (the count of a random duel is not shown)."""
    if text is None:
        return None
    try:
        data = json.loads(text)
    except ValueError:
        return None
    return [c for c in data if isinstance(c, str)] if isinstance(data, list) else None


@app.route("/lobby/<code>")
@login_required
def lobby(code):
    with db() as conn:
        d, me = my_lobby(conn, code)
        link = conn.execute("SELECT * FROM guest_links WHERE lobby_id = ? AND code = ?", (d["id"], code)).fetchone()
    if d["status"] == "playing":
        return redirect(url_for("duel", code=code))
    if d["status"] == "finished":
        return redirect(url_for("result", code=code))
    if link is not None and me == d["host_id"]:        # a challenge link's waiting page (shows the link to share)
        left = max(0, int(link["expires_at"] - time.time()))
        return render_template("lobby_link.html", code=code, subject=d["subject"], syllabus=d["syllabus"],
                               link_url=url_for("guest_page", token=link["token"], _external=True),
                               seconds_left=left, minutes=GUEST_LINK_MINUTES)
    chapters = parse_chapters(d["chapters"])           # None = a random-count duel: count and chapters stay hidden
    return render_template("lobby.html", code=code, public=bool(d["is_public"]),
                           subject=d["subject"],
                           syllabus=d["syllabus"], is_host=(me == d["host_id"]),
                           num_questions=d["num_questions"], chapters=chapters,
                           invited=d["invited"])      # set = a duel invite's lobby: don't show the code


def lobby_payload(conn, code, me, now, touch_interval=0):
    """Everything the waiting screen needs, as a dict. Used by the HTTP fallback route and by
    the realtime loop that pushes it over the socket. For a duel invite it also says how the
    invite is doing, so the host's screen can say "waiting for X", "X declined" or
    "X didn't respond":
      {"status": "waiting",  "invite": {"to": "X", "status": "pending", "seconds_left": 61}}
      {"status": "playing",  "invite": {"to": "X", "status": "accepted", ...}}
      {"status": "closed",   "invite": {"to": "X", "status": "declined" | "expired" | "cancelled"}}
    "closed" = the invite's lobby was deleted; only the host who sent the invite gets this.
    None = no such lobby for this player."""
    d = conn.execute("SELECT * FROM lobbies WHERE code = ?", (code,)).fetchone()
    if d is None or me not in (d["host_id"], d["guest_id"]):
        # a declined / cancelled / expired invite deletes its lobby: the sender still
        # learns what happened from the invite row (their own latest invite with this code)
        inv = conn.execute("SELECT * FROM duel_invites WHERE from_user = ? AND code = ? "
                           "ORDER BY id DESC LIMIT 1", (me, code)).fetchone()
        if inv is None:
            return None
        settle_invite(conn, inv, now)
        inv = conn.execute("SELECT * FROM duel_invites WHERE id = ?", (inv["id"],)).fetchone()
        return {"status": "closed", "invite": invite_json(inv, now)}
    touch(conn, d, me, min_interval=touch_interval)
    invite = None
    if d["invited"] and me == d["host_id"]:
        inv = conn.execute("SELECT * FROM duel_invites WHERE lobby_id = ? ORDER BY id DESC LIMIT 1",
                           (d["id"],)).fetchone()
        if inv is not None:
            settle_invite(conn, inv, now)       # may expire it and delete the lobby
            inv = conn.execute("SELECT * FROM duel_invites WHERE id = ?", (inv["id"],)).fetchone()
            invite = invite_json(inv, now)
            if inv["status"] in ("declined", "expired", "cancelled") and d["status"] == "waiting":
                return {"status": "closed", "invite": invite}
    return {"status": d["status"], "invite": invite}


@app.route("/api/lobby/<code>")
@login_required
def lobby_api(code):
    """HTTP fallback for the waiting screen (the socket normally pushes this)."""
    with db() as conn:
        data = lobby_payload(conn, code, session["username"], time.time())
    if data is None:
        abort(404)
    return no_store(jsonify(**data))


# ---------------------------------------------------------------- the duel
def scores(d, me):
    slots = range(1, MAX_SLOTS + 1)
    mine = sum(1 for i in slots if d[f"w{i}_id"] == me)
    theirs = sum(1 for i in slots if d[f"w{i}_id"] not in (None, me))
    return mine, theirs


def check_answer_speed(conn, lobby_id, player):
    """Flag a player whose recent correct answers are suspiciously fast and/or steady.
    Only logs rows in cheat_flags (q_no = 0 = about the player, not one question);
    UNIQUE means running it twice for the same duel adds nothing."""
    rows = conn.execute("SELECT seconds FROM answer_times WHERE username = ? AND is_correct = 1 "
                        "ORDER BY id DESC LIMIT ?", (player, SPEED_WINDOW)).fetchall()
    times = [r["seconds"] for r in rows]
    n = len(times)
    if n < SPEED_WINDOW:                       # too little data to judge anyone
        return
    mean = sum(times) / n
    fast = sum(1 for t in times if t < FAST_SECONDS)

    def flag(kind, detail):
        conn.execute("INSERT OR IGNORE INTO cheat_flags (lobby_id, q_no, username, kind, detail) "
                     "VALUES (?, 0, ?, ?, ?)", (lobby_id, player, kind, detail))

    if fast >= math.ceil(round(FAST_SHARE * n, 6)):
        flag("fast_answers", f"{fast} of the last {n} correct answers under {FAST_SECONDS}s "
                             f"(average {mean:.0f}s)")
    if mean > 0 and mean < FAST_SECONDS:
        cv = statistics.pstdev(times) / mean
        if cv < STEADY_CV:
            flag("steady_pace", f"last {n} correct answers vary by only {cv * 100:.0f}% around "
                                f"an average of {mean:.0f}s")


def repeat_count(conn, a, b, before_id=None, at=None):
    """How many duels a and b played against each other in the REPEAT_WINDOW_HOURS hours
    before `at` (default: now). With before_id, only duels recorded before that one
    (used by the result page to explain a duel that is already in the history)."""
    sql = ("SELECT COUNT(*) FROM duels "
           "WHERE ((host = ? AND guest = ?) OR (host = ? AND guest = ?)) "
           "AND finished_at > datetime(COALESCE(?, 'now'), ?)")
    params = [a, b, b, a, at, f"-{REPEAT_WINDOW_HOURS} hours"]
    if before_id is not None:
        sql += " AND id < ?"
        params.append(before_id)
    return conn.execute(sql, params).fetchone()[0]


def repeat_factor(earlier):
    """XP multiplier for a duel that follows `earlier` recent duels with the same opponent."""
    if earlier < XP_REPEAT_FULL:
        return 1.0
    if earlier < XP_REPEAT_HALF:
        return 0.5
    return 0.0


def elo_moved(rating, change):
    """The rating after `change`, with the same rule a normal duel uses: a GAIN is stretched by ELO_GAIN_MULT and
    always ends in 5, a loss is left exactly as calculated, and a rating never drops below ELO_FLOOR."""
    if change > 0:
        change = math.floor(change * ELO_GAIN_MULT / 10) * 10 + 5
    return max(ELO_FLOOR, rating + change)


def pay_bot_duel(conn, d, winner, reason):
    """A bot match pays NO XP. It moves the player's Elo in this subject by BOT_ELO_FACTOR (25%) of what the
    same result would move it in a normal duel against an equal player (the bot plays at the player's own level,
    so it counts as an equal: expected score 0.5). A win, a draw and a loss all scale the same way. Gains are
    capped at BOT_ELO_DAILY_CAP points per 24 hours. It does NOT count as a rated duel (`games` stays as it is), so
    only duels against people place a player on the ladder. Finishing it still counts for the daily streak.
    The match is not saved in the duels history; bot_elo keeps what changed (for the cap and the result page).
    The bot itself has no rating."""
    human = d["host_id"] if d["guest_id"] == BOT_USERNAME else d["guest_id"]
    if human == BOT_USERNAME:
        return
    if winner is None and reason != "completed":             # nobody finished it: nothing to rate
        return
    subject = d["subject"]
    rating, games = get_rating(conn, human, subject)
    result = 0.5 if winner is None else (1.0 if winner == human else 0.0)
    k = ELO_K_NEW if games < ELO_PROVISIONAL else ELO_K
    full = elo_moved(rating, k * (result - 0.5)) - rating     # what a normal duel against an equal player would give
    scaled = abs(full) * BOT_ELO_FACTOR
    delta_full = int(math.copysign(math.floor(scaled + 0.5), full)) if full else 0     # whole points, half rounds up
    delta = delta_full
    if delta > 0:                                             # a gain can be cut by the daily cap; a loss never is
        used = conn.execute("SELECT COALESCE(SUM(MAX(rating_after - rating_before, 0)), 0) FROM bot_elo "
                            "WHERE username = ? AND finished_at > datetime('now', '-24 hours')", (human,)).fetchone()[0]
        delta = int(max(0, min(delta, BOT_ELO_DAILY_CAP - used)))
    new = max(ELO_FLOOR, rating + delta)
    # lobby_id is UNIQUE, so even if this ran twice the rating would only move once
    cur = conn.execute("INSERT OR IGNORE INTO bot_elo (lobby_id, username, subject, rating_before, rating_after, delta_full) "
                       "VALUES (?, ?, ?, ?, ?, ?)", (d["id"], human, subject, rating, new, delta_full))
    if cur.rowcount == 1:
        conn.execute("INSERT INTO ratings (username, subject, rating, games) VALUES (?, ?, ?, ?) "
                     "ON CONFLICT (username, subject) DO UPDATE SET rating = excluded.rating", (human, subject, new, games))
        record_activity(conn, human)          # daily streak: finished bot match


def get_rating(conn, username, subject):
    """(rating, rated duels so far) for one player in one subject. A player with no row yet
    starts at ELO_START with 0 duels."""
    r = conn.execute("SELECT rating, games FROM ratings WHERE username = ? AND subject = ?",
                     (username, subject)).fetchone()
    return (r["rating"], r["games"]) if r else (ELO_START, 0)


def away_wins(conn, d):
    """{player: n}: the questions of this 1v1 / formula duel that player won because the rival left the tab."""
    out = {}
    for r in conn.execute("SELECT DISTINCT q_no FROM cheat_flags WHERE lobby_id = ? AND kind = 'tab_away'", (d["id"],)):
        n = r["q_no"]
        if not 1 <= n <= MAX_SLOTS:
            continue
        w = d[f"w{n}_id"]
        if w is not None:                      # one player away: the rival got the point (both away: nobody)
            out[w] = out.get(w, 0) + 1
    return out


def apply_elo(conn, duel_id, host, guest, subject, winner, reason, factor, share=1.0, gain_scale=None):
    """Moves both players' rating in this subject after a duel and saves the before/after
    numbers on the duels row (for the result page).

      expected = 1 / (1 + 10 ** ((opponent - you) / 400))      your predicted chance to win
      new      = old + K * (result - expected)                 result: win 1, draw 0.5, loss 0

    K is ELO_K_NEW for a player's first ELO_PROVISIONAL duels, then ELO_K, and is multiplied by
    `factor` (the repeat-opponent guard: factor 0 = no rating change at all) and by `share` (Formula rapid
     fire moves a rating less: ELO_SHARE_FORMULA). `gain_scale` {player: 0-1} shrinks a GAIN only: points won because the rival
    left the tab count AWAY_WIN_SHARE, so a win built on those gains a little less. Nothing happens
    when both players left (no winner and the duel was not completed)."""
    if factor == 0 or (winner is None and reason != "completed"):
        return
    rating_h, games_h = get_rating(conn, host, subject)
    rating_g, games_g = get_rating(conn, guest, subject)
    expected_h = 1 / (1 + 10 ** ((rating_g - rating_h) / 400))
    result_h = 0.5 if winner is None else (1.0 if winner == host else 0.0)

    def k_for(games):
        return (ELO_K_NEW if games < ELO_PROVISIONAL else ELO_K) * factor * share

    def moved(rating, change):
        # a GAIN always ends in 5: 10-19 -> 15, 20-29 -> 25 (11, 15, 19 -> 15); a loss is left exactly as calculated
        if change > 0:
            change = math.floor(change * ELO_GAIN_MULT / 10) * 10 + 5
        return max(ELO_FLOOR, rating + change)

    def change_for(games, who, result, expect):
        change = k_for(games) * (result - expect)
        if change > 0 and gain_scale:
            change *= gain_scale.get(who, 1.0)
        return change

    new_h = moved(rating_h, change_for(games_h, host, result_h, expected_h))
    new_g = moved(rating_g, change_for(games_g, guest, 1 - result_h, 1 - expected_h))
    for user, new, games in ((host, new_h, games_h), (guest, new_g, games_g)):
        conn.execute("INSERT INTO ratings (username, subject, rating, games) VALUES (?, ?, ?, ?) "
                     "ON CONFLICT (username, subject) DO UPDATE SET rating = excluded.rating, "
                     "games = excluded.games", (user, subject, new, games + 1))
    conn.execute("UPDATE duels SET host_elo_before = ?, guest_elo_before = ?, host_elo_after = ?, "
                 "guest_elo_after = ? WHERE id = ?", (rating_h, rating_g, new_h, new_g, duel_id))


def elo_tier(rating):
    """(tier number 1-5, tier name) for a rating. Only a label: matchmaking uses the rating itself."""
    for lowest, number, name in ELO_TIERS:
        if rating >= lowest:
            return number, name
    return ELO_TIERS[-1][1], ELO_TIERS[-1][2]


def rating_card(subject, rating, games):
    """What a page shows for one subject. The number and tier are only given once the player has
    ELO_RANKED_AFTER rated duels (ranked); before that `to_go` says how many are still needed."""
    tier, tier_name = elo_tier(rating)
    ranked = games >= ELO_RANKED_AFTER
    return {"subject": subject, "rating": int(round(rating)), "games": games, "ranked": ranked,
            "tier": tier, "tier_name": tier_name, "to_go": max(0, ELO_RANKED_AFTER - games)}


def rating_summary(conn, username):
    """One rating_card per subject (a subject never played counts as 0 duels at ELO_START)."""
    out = []
    for subject in SUBJECTS:
        rating, games = get_rating(conn, username, subject)
        out.append(rating_card(subject, rating, games))
    return out


def elo_ladder():
    """The five Elo tiers, lowest first, with the rating that opens each one. The profile rank
    gallery (see static/js/elo-gallery.js) draws all five so a player can see the tiers above them."""
    return [{"tier": number, "name": name, "low": lowest}
            for lowest, number, name in sorted(ELO_TIERS, key=lambda t: t[1])]


def best_elo_by_user(conn, usernames):
    """{username: rating_card} with each player's BEST ranked Elo card (same rule as nav_tier_info:
    highest tier over the subjects where they have ELO_RANKED_AFTER rated duels, ties go to the
    higher rating). A player with no ranked subject is simply not in the dict."""
    names = list(set(usernames))
    if not names:
        return {}
    marks = ",".join("?" * len(names))
    rows = conn.execute(
        f"SELECT username, subject, rating, games FROM ratings "
        f"WHERE username IN ({marks}) AND games >= ?", (*names, ELO_RANKED_AFTER)).fetchall()
    best = {}
    for r in rows:
        if r["subject"] not in SUBJECTS:
            continue
        card = rating_card(r["subject"], r["rating"], r["games"])
        old = best.get(r["username"])
        if old is None or (card["tier"], card["rating"]) > (old["tier"], old["rating"]):
            best[r["username"]] = card
    return best


def nav_tier_info(conn, username):
    """The ONE tier the page menu shows: the player's best Elo tier over the subjects where they
    are ranked (ELO_RANKED_AFTER rated duels), so it always matches the profile cards. Ties on
    the tier go to the higher rating. {'ranked': False} while no subject is ranked yet."""
    cards = [c for c in rating_summary(conn, username) if c["ranked"]]
    if not cards:
        return {"ranked": False}
    best = max(cards, key=lambda c: (c["tier"], c["rating"]))
    return {"ranked": True, "tier": best["tier"], "tier_name": best["tier_name"],
            "subject": best["subject"], "subject_label": best["subject"].capitalize()}


def on_duel_finished(conn, d, winner, reason):
    """Called exactly once per duel, the moment it finishes (inside the same
    database transaction). Records the duel in the permanent history and pays out XP.

      XP = XP_WIN (winner) or XP_DRAW (draw) + XP_PER_CORRECT for every question
      that player answered correctly, even if they lose the duel.

    If the same two players have already played several duels in the last day,
    the XP is cut (see repeat_factor), so a pair can't farm each other. The same factor
    scales the Elo change (apply_elo).
    """
    host, guest = d["host_id"], d["guest_id"]
    if host is None or guest is None:      # a player's account was deleted mid-duel
        return
    if is_guest_duel(conn, d):             # a no-login challenge link: nothing is paid or recorded for anybody
        return
    if BOT_USERNAME in (host, guest):      # practice-bot duels: no XP, 25% Elo, no history, no answer-speed check
        pay_bot_duel(conn, d, winner, reason)
        return

    correct = {host: 0, guest: 0}
    for r in conn.execute("SELECT username, COUNT(*) AS n FROM answers "
                          "WHERE lobby_id = ? AND is_correct = 1 GROUP BY username", (d["id"],)):
        correct[r["username"]] = r["n"]
    host_score, guest_score = scores(d, host)
    factor = repeat_factor(repeat_count(conn, host, guest))   # counted before this duel is recorded
    away_won = away_wins(conn, d)                             # questions each player won because the rival left the tab

    def xp_for(player):
        if winner == player:
            base = XP_WIN
        elif winner is None and reason == "completed":
            base = XP_DRAW
        else:
            base = 0
        share = FORMULA_REWARD if is_formula(d) else 1.0
        worth = correct[player] + AWAY_WIN_SHARE * away_won.get(player, 0)      # a question won by the rival leaving counts AWAY_WIN_SHARE
        return math.ceil((base + XP_PER_CORRECT * worth) * factor * share - 1e-9)      # XP always rounds UP

    host_xp, guest_xp = xp_for(host), xp_for(guest)
    # lobby_id is UNIQUE, so even if this ran twice the XP would only be paid once
    # lobby ids get reused after old lobbies are deleted: park a stale row from an OLD duel
    # (same lobby_id, different code) under a negative id so history is kept and this duel is paid
    conn.execute("UPDATE duels SET lobby_id = -id WHERE lobby_id = ? AND code != ?", (d["id"], d["code"]))
    cur = conn.execute(
        """INSERT OR IGNORE INTO duels
             (lobby_id, code, host, guest, subject, num_questions, syllabus, host_score, guest_score,
              host_correct, guest_correct, winner, reason, host_xp, guest_xp, mode)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (d["id"], d["code"], host, guest, d["subject"], d["num_questions"], d["syllabus"],
         host_score, guest_score,
         correct[host], correct[guest], winner, reason, host_xp, guest_xp, d["mode"]))
    if cur.rowcount == 1:
        duel_id = cur.lastrowid                # the id of the duel row just saved
        add_xp(conn, host, host_xp)            # all-time XP and this week's league XP
        add_xp(conn, guest, guest_xp)
        pay_goal_stages(conn, host, "duel")    # daily goal stages, if this duel reached one
        pay_goal_stages(conn, guest, "duel")
        scale = {}                                    # the share of each player's points that were won the normal way / at AWAY_WIN_SHARE
        for who, pts in ((host, host_score), (guest, guest_score)):
            aw = away_won.get(who, 0)
            scale[who] = ((pts - aw) + AWAY_WIN_SHARE * aw) / pts if pts > 0 else 1.0
        apply_elo(conn, duel_id, host, guest, d["subject"], winner, reason, factor,   # skill rating, same transaction
                  share=ELO_SHARE_FORMULA if is_formula(d) else 1.0,                  # rapid fire moves it only a quarter as much
                  gain_scale=scale)
        check_answer_speed(conn, d["id"], host)       # flag only, no effect on the result
        check_answer_speed(conn, d["id"], guest)
        # A post in the Community feed: only for a decided, completed duel, and not when the
        # repeat-opponent guard says these two have played too often (no XP = no post).
        if reason == "completed" and winner is not None and factor > 0:
            loser = guest if winner == host else host
            won, lost = (host_score, guest_score) if winner == host else (guest_score, host_score)
            post_feed_event(conn, winner, "duel_win", loser, duel_id,
                            {"subject": d["subject"], "score": f"{won}-{lost}"})

        # Daily streak: count this finished duel for both players
        record_activity(conn, host)
        record_activity(conn, guest)


def finish(conn, code, winner, reason):
    cur = conn.execute(
        "UPDATE lobbies SET status = 'finished', winner = ?, finish_reason = ? "
        "WHERE code = ? AND status = 'playing'", (winner, reason, code))
    if cur.rowcount == 1:      # only the request that really finished it runs the hook
        d = conn.execute("SELECT * FROM lobbies WHERE code = ?", (code,)).fetchone()
        on_duel_finished(conn, d, winner, reason)


def away_losers(conn, d, now):
    """Players who have had their tab hidden for AWAY_SECONDS during the open
    question and have not answered it yet. Time before the question opened
    (countdown, reveal pause) is not counted."""
    n = d["cur_q"]
    if d[f"w{n}_id"] is not None:
        return []
    out = []
    for player, col in ((d["host_id"], "host_away_since"), (d["guest_id"], "guest_away_since")):
        since = d[col]
        if since is None or now - max(since, d["q_started"]) < AWAY_SECONDS:
            continue
        answered = conn.execute("SELECT 1 FROM answers WHERE lobby_id = ? AND q_no = ? AND username = ?",
                                (d["id"], n, player)).fetchone()
        if not answered:
            out.append(player)
    return out


def apply_away_penalty(conn, d, losers, now):
    """The player(s) who were away lose the question. One away: the rival gets the
    point (unless the rival already answered it wrong). Both away: nobody does.
    Every step is conditional, so it only happens once."""
    n, code = d["cur_q"], d["code"]
    if len(losers) == 1:
        rival = d["guest_id"] if losers[0] == d["host_id"] else d["host_id"]
        rival_wrong = conn.execute(
            "SELECT 1 FROM answers WHERE lobby_id = ? AND q_no = ? AND username = ? AND is_correct = 0",
            (d["id"], n, rival)).fetchone()
        if not rival_wrong:
            conn.execute(f"UPDATE lobbies SET w{n}_id = ? "
                         f"WHERE code = ? AND cur_q = ? AND w{n}_id IS NULL AND q_ended IS NULL",
                         (rival, code, n))
    cur = conn.execute("UPDATE lobbies SET q_ended = ? WHERE code = ? AND cur_q = ? AND q_ended IS NULL",
                       (now, code, n))
    if cur.rowcount == 1:                       # only the request that ended it logs the offence
        for player in losers:
            conn.execute("INSERT OR IGNORE INTO cheat_flags (lobby_id, q_no, username, kind) "
                         "VALUES (?, ?, ?, 'tab_away')", (d["id"], n, player))


def real_questions_done(d):
    """Real questions finished once the current slot is decided. Skipped slots
    don't count (skips_used already includes the current slot if it was skipped)."""
    return d["cur_q"] - d["skips_used"]


# ---------------------------------------------------------------- practice bot
def bot_profile(conn, player, subject):
    """(average seconds, spread in seconds, accuracy 0-1) of this player in this subject.
    Pace comes from their last 30 duel answers and accuracy from their last 100 duel answers
    plus their solo practice. Accounts with an open fast-answer flag use the default pace."""
    rows = conn.execute(
        """SELECT t.seconds, t.is_correct
           FROM answer_times t JOIN duels d ON d.lobby_id = t.lobby_id
           WHERE t.username = ? AND d.subject = ? AND t.seconds > 0
           ORDER BY t.id DESC LIMIT 100""", (player, subject)).fetchall()
    flagged = conn.execute(
        "SELECT 1 FROM cheat_flags WHERE username = ? AND kind IN ('fast_answers', 'steady_pace') "
        "AND status != 'dismissed' LIMIT 1", (player,)).fetchone() is not None
    times = [r["seconds"] for r in rows[:30]]
    if len(times) >= BOT_MIN_SAMPLES and not flagged:
        mean, spread = statistics.mean(times), max(5.0, statistics.pstdev(times))
    else:
        mean, spread = BOT_DEFAULT_MEAN, BOT_DEFAULT_SD

    duel_right = sum(r["is_correct"] for r in rows)
    practice = conn.execute(
        """SELECT COALESCE(SUM(pa.is_correct), 0) AS right_n, COUNT(*) AS n
           FROM practice_answers pa
           JOIN practice_sessions ps ON ps.id = pa.session_id
           JOIN questions q ON q.id = pa.question_id
           WHERE ps.username = ? AND ps.status = 'finished' AND q.subject = ?
             AND pa.choice IS NOT NULL""", (player, subject)).fetchone()
    right = duel_right + BOT_PRACTICE_WEIGHT * practice["right_n"] + BOT_PRIOR_ACCURACY * BOT_PRIOR_WEIGHT
    total = len(rows) + BOT_PRACTICE_WEIGHT * practice["n"] + BOT_PRIOR_WEIGHT
    return mean, spread, right / total


def bot_question_p(conn, p, question_id, subject):
    """Nudge the bot's accuracy by how this question went for everybody in solo practice:
    harder than usual for the subject -> lower, easier -> higher. Needs enough answers."""
    q = conn.execute("SELECT COALESCE(SUM(is_correct), 0) AS right_n, COUNT(*) AS n "
                     "FROM practice_answers WHERE question_id = ? AND choice IS NOT NULL",
                     (question_id,)).fetchone()
    if q["n"] < BOT_QUESTION_MIN_ATTEMPTS:
        return p
    usual = conn.execute("SELECT AVG(pa.is_correct) FROM practice_answers pa "
                         "JOIN questions q ON q.id = pa.question_id "
                         "WHERE q.subject = ? AND pa.choice IS NOT NULL", (subject,)).fetchone()[0]
    if usual is None:
        return p
    return p + (q["right_n"] / q["n"] - usual) * BOT_QUESTION_WEIGHT


def bot_form_adjust(conn, player):
    """+BOT_FORM_STEP when the player won 2 of their last 3 finished bot duels, -BOT_FORM_STEP
    when they lost 2 (leaving a duel early does not count). Lobbies are tidied after a day,
    so this only looks at recent duels."""
    rows = conn.execute("SELECT winner FROM lobbies WHERE host_id = ? AND guest_id = ? "
                        "AND status = 'finished' AND finish_reason = 'completed' "
                        "ORDER BY id DESC LIMIT 3", (player, BOT_USERNAME)).fetchall()
    wins = sum(1 for r in rows if r["winner"] == player)
    losses = sum(1 for r in rows if r["winner"] == BOT_USERNAME)
    return BOT_FORM_STEP if wins >= 2 else -BOT_FORM_STEP if losses >= 2 else 0


def bot_plan(conn, d, n):
    """The bot's plan for question slot n of this lobby: what it answers and when (server time).
    Made the first time it is needed. INSERT OR IGNORE + reading it back means two polls
    arriving together still end up with ONE plan."""
    plan = conn.execute("SELECT * FROM bot_plans WHERE lobby_id = ? AND q_no = ?",
                        (d["id"], n)).fetchone()
    if plan is not None:
        return plan
    player, qid = d["host_id"], d[f"q{n}_id"]
    mean, spread, p = bot_profile(conn, player, d["subject"])
    p = bot_question_p(conn, p, qid, d["subject"]) + bot_form_adjust(conn, player)
    p = min(BOT_MAX_P, max(BOT_MIN_P, p))
    qrow = conn.execute("SELECT correct_option, answer_type, level FROM questions WHERE id = ?", (qid,)).fetchone()
    p = min(BOT_MAX_P, max(BOT_MIN_P, p * advanced.bot_skill_factor(qrow["level"], qrow["answer_type"])))
    choice = advanced.bot_choice(qrow["answer_type"], qrow["correct_option"], random.random() < p)
    delay = min(BOT_MAX_SECONDS, max(BOT_MIN_SECONDS, random.gauss(mean, spread * 0.7)))
    conn.execute("INSERT OR IGNORE INTO bot_plans (lobby_id, q_no, choice, answer_at) VALUES (?, ?, ?, ?)",
                 (d["id"], n, choice, d["q_started"] + delay))
    return conn.execute("SELECT * FROM bot_plans WHERE lobby_id = ? AND q_no = ?", (d["id"], n)).fetchone()


def is_bot_duel(d):
    """True for a practice-bot duel. Those use the old rule (a wrong answer hands the point to the
    other side at once) instead of the wrong-answer lockout that human duels use."""
    return BOT_USERNAME in (d["host_id"], d["guest_id"])


def bot_answer_if_due(conn, d, now):
    """Called from advance() while a question is open in a bot duel. Makes the plan if there is
    none yet and, once its time has come, submits the answer the way duel_answer does for a
    player (the first correct answer takes the point). Returns True if the bot answered.
    The bot's answers are NOT written to answer_times: that table feeds the anti-cheat check."""
    n = d["cur_q"]
    plan = bot_plan(conn, d, n)
    if plan["done"] or now < plan["answer_at"]:
        return False
    # only the request whose UPDATE changes the row submits, so two polls can't answer twice
    if conn.execute("UPDATE bot_plans SET done = 1 WHERE lobby_id = ? AND q_no = ? AND done = 0",
                    (d["id"], n)).rowcount != 1:
        return False
    if d[f"w{n}_id"] is not None:                 # the player already won this question
        return False
    qrow = conn.execute("SELECT correct_option, answer_type FROM questions WHERE id = ?",
                        (d[f"q{n}_id"],)).fetchone()
    is_correct = int(advanced.is_correct(qrow["answer_type"], qrow["correct_option"], plan["choice"]))
    try:
        conn.execute("INSERT INTO answers (lobby_id, q_no, username, choice, is_correct, answered_at) "
                     "VALUES (?, ?, ?, ?, ?, ?)",
                     (d["id"], n, BOT_USERNAME, plan["choice"], is_correct, plan["answer_at"]))
    except sqlite3.IntegrityError:
        return False
    conn.execute("UPDATE lobbies SET guest_skip_q = NULL WHERE code = ?", (d["code"],))   # answering cancels its skip vote
    # Bot duels have no lockout: a correct answer scores for the bot, and a wrong answer
    # gives the point straight to the player.
    point_to = BOT_USERNAME if is_correct else d["host_id"]
    conn.execute(
        f"UPDATE lobbies SET w{n}_id = ? "
        f"WHERE code = ? AND w{n}_id IS NULL AND q_ended IS NULL",
        (point_to, d["code"]))
    return True


def bot_skip_vote(conn, d, n, vote):
    """In a bot duel the bot agrees to a skip as soon as the player asks for one, and takes
    its vote back when the player does."""
    if d["guest_id"] == BOT_USERNAME:
        conn.execute("UPDATE lobbies SET guest_skip_q = ? WHERE code = ? AND cur_q = ?",
                     (n if vote else None, d["code"], n))


def advance(conn, code):
    """Moves the duel forward based on the clock. Safe to call from every poll:
    each step is a conditional UPDATE, so it happens only once.

    A first wrong answer gives the other player WRONG_ANSWER_LOCKOUT_SECONDS to solve.
    A second wrong answer or an expired lockout ends the question with no point.
    """
    for _ in range(8):
        now = time.time()
        d = conn.execute("SELECT * FROM lobbies WHERE code = ?", (code,)).fetchone()
        if d is None or d["status"] != "playing":
            break

        # 1) did someone stop responding?
        host_gone = now - (d["host_seen"] or now) > FORFEIT_SECONDS
        guest_gone = d["guest_id"] != BOT_USERNAME and now - (d["guest_seen"] or now) > FORFEIT_SECONDS
        if host_gone or guest_gone:
            winner = d["guest_id"] if host_gone and not guest_gone else \
                     d["host_id"] if guest_gone and not host_gone else None
            finish(conn, code, winner, "forfeit")
            continue

        n = d["cur_q"]

        # 2) question still open?
        if d["q_ended"] is None:
            if now < d["q_started"]:
                break                                        # still counting down

            losers = away_losers(conn, d, now)               # tab hidden too long?
            if losers:
                apply_away_penalty(conn, d, losers, now)
                continue

            # Formula rapid fire: the question closes FORMULA_SECONDS after it opened, with no point.
            if is_formula(d) and now >= d["q_started"] + FORMULA_SECONDS:
                conn.execute("UPDATE lobbies SET q_ended = ? "
                             "WHERE code = ? AND cur_q = ? AND q_ended IS NULL",
                             (d["q_started"] + FORMULA_SECONDS, code, n))
                continue

            # A first wrong answer starts a fixed, server-side response window.
            # Check expiry BEFORE running the bot, so a late bot poll cannot answer
            # after the opponent's window has already expired.
            first_wrong = conn.execute(
                "SELECT username, answered_at FROM answers "
                "WHERE lobby_id = ? AND q_no = ? AND is_correct = 0 "
                "ORDER BY answered_at, id LIMIT 1",
                (d["id"], n)).fetchone()
            if first_wrong is not None and not is_bot_duel(d):     # bot duels have no lockout
                wrong_count = conn.execute(
                    "SELECT COUNT(*) FROM answers "
                    "WHERE lobby_id = ? AND q_no = ? AND is_correct = 0",
                    (d["id"], n)).fetchone()[0]
                if wrong_count >= 2:
                    conn.execute(
                        "UPDATE lobbies SET q_ended = ? "
                        "WHERE code = ? AND cur_q = ? AND q_ended IS NULL",
                        (now, code, n))
                    continue

                lockout_deadline = first_wrong["answered_at"] + WRONG_ANSWER_LOCKOUT_SECONDS
                if now >= lockout_deadline:
                    conn.execute(
                        "UPDATE lobbies SET q_ended = ? "
                        "WHERE code = ? AND cur_q = ? AND q_ended IS NULL",
                        (now, code, n))
                    continue

            # The bot gets its planned attempt, subject to the same lockout deadline.
            if d["guest_id"] == BOT_USERNAME and bot_answer_if_due(conn, d, now):
                continue                                     # re-read the question and its answers

            decided = d[f"w{n}_id"] is not None
            if not decided:
                answered = conn.execute(
                    "SELECT COUNT(*) FROM answers WHERE lobby_id = ? AND q_no = ?",
                    (d["id"], n)).fetchone()[0]
                decided = answered >= 2          # both tried and both were wrong
            if not decided:
                break
            conn.execute("UPDATE lobbies SET q_ended = ? "
                         "WHERE code = ? AND cur_q = ? AND q_ended IS NULL", (now, code, n))
            continue

        # 3) question decided: wait for the reveal pause, then move on
        if now < d["q_ended"] + REVEAL_SECONDS:
            break
        more = (real_questions_done(d) < d["num_questions"]
                and n < MAX_SLOTS and d[f"q{n + 1}_id"] is not None)
        if more:
            conn.execute("UPDATE lobbies SET cur_q = cur_q + 1, q_started = ?, q_ended = NULL "
                         "WHERE code = ? AND cur_q = ? AND q_ended IS NOT NULL",
                         (d["q_ended"] + REVEAL_SECONDS, code, n))
        else:
            host_pts, guest_pts = scores(d, d["host_id"])
            winner = d["host_id"] if host_pts > guest_pts else \
                     d["guest_id"] if guest_pts > host_pts else None
            finish(conn, code, winner, "completed")
    return conn.execute("SELECT * FROM lobbies WHERE code = ?", (code,)).fetchone()


def i_reported(conn, d, me):
    """Has this player already reported their rival in this duel?"""
    return conn.execute("SELECT 1 FROM cheat_flags WHERE lobby_id = ? AND q_no = 0 "
                        "AND kind = 'report' AND reporter = ?", (d["id"], me)).fetchone() is not None


def away_loss_of(conn, d, q_no, me):
    """'me', 'opponent', 'both' or None: who lost question q_no for leaving the tab."""
    names = {r["username"] for r in conn.execute(
        "SELECT username FROM cheat_flags WHERE lobby_id = ? AND q_no = ? AND kind = 'tab_away'",
        (d["id"], q_no))}
    if not names:
        return None
    if len(names) > 1:
        return "both"
    return "me" if me in names else "opponent"


def build_state(conn, d, me):
    """Everything the duel screen needs. Never includes the correct answer
    until the question is over."""
    now = time.time()
    opponent = d["guest_id"] if me == d["host_id"] else d["host_id"]
    my_pts, opp_pts = scores(d, me)
    n = d["cur_q"]
    was_skipped = bool(d[f"sk{n}"])
    # question_no is the SLOT number (the answer and skip routes use it).
    # display_no is the number the player sees: skipped slots are not counted.
    s = {"me": me, "opponent": opponent, "total": d["num_questions"],
         "question_no": n, "my_score": my_pts, "opp_score": opp_pts,
         "display_no": n - d["skips_used"] + (1 if was_skipped else 0),
         "has_next": real_questions_done(d) < d["num_questions"],
         "skips_left": max(0, MAX_SKIPS - d["skips_used"]),
         "my_skip": False, "opp_skip": False, "skipped": False,
         "away_seconds": AWAY_SECONDS, "opp_away": False, "away_loss": None,
         "reported": i_reported(conn, d, me),
         "my_reaction": None, "opp_reaction": None,
         "vs_bot": BOT_USERNAME in (d["host_id"], d["guest_id"]),   # the page can hide Report for a bot
         "mode": d["mode"], "time_limit": FORMULA_SECONDS if is_formula(d) else None}

    if d["status"] != "playing":
        s["phase"] = d["status"]            # 'waiting' or 'finished'
        return s

    if now < d["q_started"]:
        s["phase"] = "countdown"
        s["seconds_to_start"] = d["q_started"] - now
        return s
    if d["q_ended"] is None:
        s["phase"] = "question"
        # seconds the question has been open: the page backdates its own clock with this, so a
        # reload mid-question does not reset the "Time" clock to 0:00
        s["elapsed"] = max(0.0, now - d["q_started"])
        s["lock_left"] = max(0.0, d["q_started"] + lock_seconds(d) - now)   # the page keeps the options locked this long
    else:
        s["phase"] = "reveal"
        s["seconds_to_next"] = max(0.0, d["q_ended"] + REVEAL_SECONDS - now)

    s.update(reactions_for_state(conn, d, me, now))   # (not during the countdown: returned above)

    if s["phase"] == "question":                  # skip votes only matter while it is open
        mine_col, opp_col = skip_cols(d, me)
        s["my_skip"] = d[mine_col] == n
        s["opp_skip"] = d[opp_col] == n
    s["skipped"] = s["phase"] == "reveal" and was_skipped
    if s["phase"] == "question":
        opp_away_col = "guest_away_since" if me == d["host_id"] else "host_away_since"
        s["opp_away"] = d[opp_away_col] is not None
    if s["phase"] == "reveal":                   # who lost this question for being away?
        s["away_loss"] = away_loss_of(conn, d, n, me)

    q = conn.execute("SELECT image_path, correct_option, answer_type, level FROM questions WHERE id = ?",
                     (d[f"q{n}_id"],)).fetchone()
    s["answer_type"] = q["answer_type"]                    # single / multiple / numerical: how the browser asks for the answer
    s["level"] = q["level"]                                # 'main' / 'advanced': the ADV badge on the question
    if is_formula(d):                                      # text question + four formula options instead of an image
        s["image"] = ""
        s["formula"] = formula_content(conn, d[f"q{n}_id"])
        s["question_id"] = None                            # (no bookmark for formula questions)
        s["bookmarked"] = False
    else:
        s["image"] = url_for("static", filename=q["image_path"])
        s["question_id"] = d[f"q{n}_id"]                      # for the bookmark icon (every question type can be saved)
        s["bookmarked"] = is_bookmarked(conn, me, d[f"q{n}_id"])
    mine = conn.execute("SELECT choice, is_correct FROM answers WHERE lobby_id = ? AND q_no = ? AND username = ?",
                        (d["id"], n, me)).fetchone()
    s["my_choice"] = mine["choice"] if mine else None
    if s["phase"] == "reveal":
        s["my_correct"] = bool(mine["is_correct"]) if mine else None

    # The first incorrect answer determines who is locked out and when the opponent's
    # solving window ends. answers.answered_at is the authoritative start time.
    if s["phase"] == "question":
        first_wrong = conn.execute(
            "SELECT username, answered_at FROM answers "
            "WHERE lobby_id = ? AND q_no = ? AND is_correct = 0 "
            "ORDER BY answered_at, id LIMIT 1",
            (d["id"], n)).fetchone()
        if first_wrong is not None and not is_bot_duel(d):
            lockout_deadline = first_wrong["answered_at"] + WRONG_ANSWER_LOCKOUT_SECONDS
            if is_formula(d):                                  # rapid fire: the question itself ends at FORMULA_SECONDS
                lockout_deadline = min(lockout_deadline, d["q_started"] + FORMULA_SECONDS)
            s["lockout_active"] = True
            s["my_locked_out"] = first_wrong["username"] == me
            s["lockout_seconds_left"] = max(0, lockout_deadline - now)
            s["lockout_seconds"] = WRONG_ANSWER_LOCKOUT_SECONDS
        else:
            s["lockout_active"] = False
            s["my_locked_out"] = False
            s["lockout_seconds_left"] = 0
            s["lockout_seconds"] = WRONG_ANSWER_LOCKOUT_SECONDS

    if s["phase"] == "reveal":
        s["correct_option"] = q["correct_option"]
        s["correct_text"] = advanced.pretty_key(q["answer_type"], q["correct_option"])      # "B", "A, C", "1.70 to 1.75"
        s["correct_letters"] = advanced.letters_in_key(q["correct_option"]) if q["answer_type"] != "numerical" else ""
        w = d[f"w{n}_id"]
        s["q_winner"] = "me" if w == me else ("opponent" if w else None)
    return s


@app.route("/duel/<code>")
@login_required
def duel(code):
    with db() as conn:
        d, me = my_lobby(conn, code)
    if d["status"] == "waiting":
        return redirect(url_for("lobby", code=code))
    if d["status"] == "finished":
        return redirect(url_for("result", code=code))
    elo_vs = None
    opp = d["guest_id"] if me == d["host_id"] else d["host_id"]
    if opp and opp != BOT_USERNAME:   # a bot match is not rated
        with db() as conn:
            elo_vs = {"subject": d["subject"], "opponent": opp,
                      "me": rating_card(d["subject"], *get_rating(conn, me, d["subject"])),
                      "opp": rating_card(d["subject"], *get_rating(conn, opp, d["subject"]))}
    # what the V/S intro shows under each name: league + Elo tier in this duel's subject (none for the bot)
    vs_cards = {}
    with db() as conn:
        lnames = {r["tier"]: r["name"] for r in conn.execute("SELECT tier, name FROM leagues")}
        for who in (me, opp):
            if not who or who == BOT_USERNAME:
                continue
            row = conn.execute("SELECT league FROM users WHERE username = ?", (who,)).fetchone()
            tier = (row["league"] if row else None) or 1
            vs_cards[who] = {"league_tier": tier, "league_name": lnames.get(tier, ""),
                             "elo": rating_card(d["subject"], *get_rating(conn, who, d["subject"]))}
    return render_template("duel.html", code=code, me=me, elo_vs=elo_vs, opponent=opp, vs_cards=vs_cards,
                           formula=is_formula(d))


@app.route("/api/duel/<code>/state")
@login_required
def duel_state(code):
    with db() as conn:
        d, me = my_lobby(conn, code)
        touch(conn, d, me)
        d = advance(conn, code)          # applies the away penalty BEFORE this request clears my flag
        # the page adds ?away=1 while its tab is hidden
        set_away(conn, d, me, request.args.get("away") == "1")
        return jsonify(build_state(conn, d, me))


@app.route("/api/duel/<code>/answer", methods=["POST"])
@login_required
def duel_answer(code):
    data = request.get_json(silent=True) or {}
    raw_choice = data.get("choice", "")
    q_no = data.get("q_no")
    if (not isinstance(raw_choice, (str, int, float)) or isinstance(raw_choice, bool) or len(str(raw_choice)) > 24
            or not isinstance(q_no, int) or isinstance(q_no, bool) or not 1 <= q_no <= MAX_SLOTS):
        return jsonify(error="bad request"), 400

    with db() as conn:
        d, me = my_lobby(conn, code)
        touch(conn, d, me)
        d = advance(conn, code)

        # the answer only counts for the question that is open right now
        if (d["status"] != "playing" or d["cur_q"] != q_no or d["q_ended"] is not None
                or time.time() < d["q_started"]):
            return jsonify(result="closed")
        if time.time() < d["q_started"] + lock_seconds(d):
            return jsonify(result="locked")          # options are locked for the first seconds of every duel question

        qrow = conn.execute("SELECT correct_option, answer_type FROM questions WHERE id = ?",
                            (d[f"q{q_no}_id"],)).fetchone()
        choice = advanced.clean_choice(qrow["answer_type"], raw_choice)     # 'b' / 'acd' / '-1.5'
        if choice is None:
            return jsonify(error="bad request"), 400
        is_correct = int(advanced.is_correct(qrow["answer_type"], qrow["correct_option"], choice))
        answered_at = time.time()
        try:
            conn.execute("INSERT INTO answers (lobby_id, q_no, username, choice, is_correct, answered_at) "
                         "VALUES (?, ?, ?, ?, ?, ?)", (d["id"], q_no, me, choice, is_correct, answered_at))
        except sqlite3.IntegrityError:
            return jsonify(result="already")      # one attempt per question
        # remember how long it took (for the answer-speed check)
        conn.execute("INSERT OR IGNORE INTO answer_times (lobby_id, q_no, username, seconds, is_correct) "
                     "VALUES (?, ?, ?, ?, ?)",
                     (d["id"], q_no, me, max(0.0, answered_at - d["q_started"]), is_correct))
        # answering cancels my own skip vote
        conn.execute(f"UPDATE lobbies SET {skip_cols(d, me)[0]} = NULL WHERE code = ?", (code,))

        if is_correct:
            take_point = (f"UPDATE lobbies SET w{q_no}_id = ? "
                         f"WHERE code = ? AND w{q_no}_id IS NULL AND q_ended IS NULL")
            cur = conn.execute(take_point, (me, code))
            result = "won" if cur.rowcount == 1 else "late"
        elif is_bot_duel(d):
            # practice bot: no lockout. A wrong answer gives the point to the bot at once.
            conn.execute(f"UPDATE lobbies SET w{q_no}_id = ? "
                         f"WHERE code = ? AND w{q_no}_id IS NULL AND q_ended IS NULL",
                         (BOT_USERNAME, code))
            result = "wrong"
        else:
            wrong_count = conn.execute(
                "SELECT COUNT(*) FROM answers WHERE lobby_id = ? AND q_no = ? AND is_correct = 0",
                (d["id"], q_no)).fetchone()[0]
            result = "wrong_draw" if wrong_count >= 2 else "wrong_lockout"

        advance(conn, code)
        return jsonify(result=result)


@app.route("/api/duel/<code>/skip", methods=["POST"])
@login_required
def duel_skip(code):
    """Vote to skip the current question (press again to cancel the vote).
    The question is skipped only when BOTH players have voted for it. A skip
    gives nobody the point, and the duel plays one spare question at the end."""
    data = request.get_json(silent=True) or {}
    q_no = data.get("q_no")
    if not isinstance(q_no, int) or not 1 <= q_no <= MAX_SLOTS:
        return jsonify(error="bad request"), 400

    with db() as conn:
        d, me = my_lobby(conn, code)
        touch(conn, d, me)
        d = advance(conn, code)
        n = d["cur_q"]

        # only for the question that is open right now (not during the countdown)
        if (d["status"] != "playing" or n != q_no or d["q_ended"] is not None
                or time.time() < d["q_started"]):
            return jsonify(result="closed")
        # limit reached (the next-slot check is only a safety net)
        if d["skips_used"] >= MAX_SKIPS or n >= MAX_SLOTS or d[f"q{n + 1}_id"] is None:
            return jsonify(result="no_skips")
        # Once either player has answered, this is an active solve/lockout situation,
        # not a skip opportunity. A wrong answer must be answered by the opponent or draw.
        if conn.execute("SELECT 1 FROM answers WHERE lobby_id = ? AND q_no = ?",
                        (d["id"], n)).fetchone():
            return jsonify(result="answered")

        mine_col, _ = skip_cols(d, me)
        if d[mine_col] == n:                       # pressing again cancels my vote
            conn.execute(f"UPDATE lobbies SET {mine_col} = NULL WHERE code = ? AND cur_q = ?",
                         (code, n))
            bot_skip_vote(conn, d, n, False)
            return jsonify(result="cancelled")

        conn.execute(f"UPDATE lobbies SET {mine_col} = ? "
                     "WHERE code = ? AND cur_q = ? AND q_ended IS NULL", (n, code, n))
        bot_skip_vote(conn, d, n, True)
        # If both votes are now for this question, end it. ONE conditional UPDATE,
        # so if both players press at the same instant the skip is counted once.
        cur = conn.execute(
            f"UPDATE lobbies SET q_ended = ?, skips_used = skips_used + 1, sk{n} = 1 "
            "WHERE code = ? AND cur_q = ? AND q_ended IS NULL AND skips_used < ? "
            "AND host_skip_q = ? AND guest_skip_q = ?",
            (time.time(), code, n, MAX_SKIPS, n, n))
        return jsonify(result="skipped" if cur.rowcount == 1 else "waiting")


@app.route("/api/duel/<code>/report", methods=["POST"])
@login_required
def duel_report(code):
    """Report the rival for cheating. This only adds a row to cheat_flags for later
    review; nobody is penalised automatically. One report per duel (the rival is
    taken from the lobby, never from the request)."""
    with db() as conn:
        d, me = my_lobby(conn, code)
        rival = d["guest_id"] if me == d["host_id"] else d["host_id"]
        if d["status"] == "waiting" or rival is None or rival == BOT_USERNAME:   # nobody to report
            return jsonify(result="no_opponent")
        # q_no = 0 means "about the whole duel". UNIQUE makes a second press do nothing.
        cur = conn.execute("INSERT OR IGNORE INTO cheat_flags (lobby_id, q_no, username, kind, reporter) "
                           "VALUES (?, 0, ?, 'report', ?)", (d["id"], rival, me))
        return jsonify(result="reported" if cur.rowcount == 1 else "already")


def reactions_for_state(conn, d, me, now):
    """The newest reaction of each player, only while it is still fresh. The id lets the
    browser tell a NEW reaction from the one it is already showing."""
    def latest(mine):
        op = "=" if mine else "!="
        row = conn.execute(
            f"SELECT id, reaction, created_at FROM duel_reactions "
            f"WHERE lobby_id = ? AND username {op} ? ORDER BY id DESC LIMIT 1",
            (d["id"], me)).fetchone()
        if row is None or now - row["created_at"] >= REACTION_SHOW_SECONDS:
            return None
        return {"id": row["id"], "key": row["reaction"], "age": round(now - row["created_at"], 1)}
    return {"my_reaction": latest(True), "opp_reaction": latest(False)}


@app.route("/api/duel/<code>/react", methods=["POST"])
@login_required
def duel_react(code):
    """Send a preset reaction. Works while a question is open or during the reveal pause,
    not during the countdown. Only keys in REACTION_KEYS are accepted."""
    key = (request.get_json(silent=True) or {}).get("key")
    if key not in REACTION_KEYS:
        return jsonify(result="invalid"), 400

    with db() as conn:
        d, me = my_lobby(conn, code)
        touch(conn, d, me)
        d = advance(conn, code)
        now = time.time()
        if d["status"] != "playing" or d["q_started"] is None or now < d["q_started"]:
            return jsonify(result="closed")

        count, last = conn.execute(
            "SELECT COUNT(*), MAX(created_at) FROM duel_reactions WHERE lobby_id = ? AND username = ?",
            (d["id"], me)).fetchone()
        if count >= REACTION_MAX_PER_DUEL or (last is not None and now - last < REACTION_COOLDOWN):
            return jsonify(result="rate_limited")

        conn.execute("INSERT INTO duel_reactions (lobby_id, username, reaction, created_at) "
                     "VALUES (?, ?, ?, ?)", (d["id"], me, key, now))
        return jsonify(result="sent")


@app.route("/result/<code>")
@login_required
def result(code):
    with db() as conn:
        d, me = my_lobby(conn, code)
        d = advance(conn, code)
        if d["status"] == "waiting":
            return redirect(url_for("lobby", code=code))
        if d["status"] == "playing":
            return redirect(url_for("duel", code=code))
        if is_guest_duel(conn, d):
            return link_result_page(conn, d, me)
        rows = []
        # every question slot that was reached, including a skipped one.
        # Real questions are numbered 1, 2, 3...; a skipped one has no number.
        real_no = 0
        for i in range(1, min(d["cur_q"], MAX_SLOTS) + 1):
            qrow = conn.execute("SELECT image_path, correct_option, answer_type, level FROM questions WHERE id = ?",
                                (d[f"q{i}_id"],)).fetchone()
            w = d[f"w{i}_id"]
            skipped = bool(d[f"sk{i}"])
            who = ("Skipped" if skipped else "You" if w == me
                   else "Opponent" if w else "Nobody")
            if not skipped:
                real_no += 1                   # skipped slots don't get a question number
            fc = formula_content(conn, d[f"q{i}_id"]) if is_formula(d) else None
            my_ans = conn.execute("SELECT choice FROM answers WHERE lobby_id = ? AND q_no = ? AND username = ?",
                                  (d["id"], i, me)).fetchone()
            rows.append({"no": None if skipped else real_no, "image": None if fc else qrow["image_path"],
                         "marks": review_marks(qrow["answer_type"], qrow["correct_option"], my_ans["choice"] if my_ans else None),
                         "formula": fc,                  # rapid fire: {"question", "options"} (result.html draws it)
                         "question_id": d[f"q{i}_id"],
                         "bookmarked": False if fc else is_bookmarked(conn, me, d[f"q{i}_id"]),
                         "bookmarkable": not fc,        # every question type can go in the notebook
                         "reported": is_question_reported(conn, me, d[f"q{i}_id"]),
                         "correct": advanced.pretty_key(qrow["answer_type"], qrow["correct_option"]),   # "B", "A, C", "1.70 to 1.75"
                         "answer_type": qrow["answer_type"], "level": qrow["level"],
                         "who": who, "skipped": skipped,
                         "away": away_loss_of(conn, d, i, me)})
    my_pts, opp_pts = scores(d, me)
    opponent = d["guest_id"] if me == d["host_id"] else d["host_id"]
    xp_note = ""                               # (kept for the template; bot matches no longer pay XP)
    with db() as conn:
        rec = conn.execute("SELECT id, host, host_xp, guest_xp FROM duels WHERE lobby_id = ? AND code = ?",
                           (d["id"], d["code"])).fetchone()
        reported = i_reported(conn, d, me)
    xp_gain = None if rec is None else (rec["host_xp"] if rec["host"] == me else rec["guest_xp"])
    elo = None                                 # the rating change, when this duel was rated
    if rec is not None and opponent and opponent != BOT_USERNAME:
        with db() as conn:
            e = conn.execute("SELECT host, host_elo_before, host_elo_after, guest_elo_before, guest_elo_after "
                             "FROM duels WHERE id = ?", (rec["id"],)).fetchone()
            if e is not None and e["host_elo_before"] is not None:
                is_host = rec["host"] == me
                before, after = ((e["host_elo_before"], e["host_elo_after"]) if is_host
                                 else (e["guest_elo_before"], e["guest_elo_after"]))
                opp_before, opp_after = ((e["guest_elo_before"], e["guest_elo_after"]) if is_host
                                         else (e["host_elo_before"], e["host_elo_after"]))
                subj = d["subject"]
                my_games = get_rating(conn, me, subj)[1]
                opp_games = get_rating(conn, opponent, subj)[1]
                elo = rating_card(subj, after, my_games)
                elo["delta"] = int(round(after - before))
                elo["before"] = int(round(before))
                old_no, old_name = elo_tier(before)
                elo["tier_before"] = old_name
                elo["promoted"] = elo["tier"] > old_no
                elo["demoted"] = elo["tier"] < old_no
                both_ranked = my_games >= ELO_RANKED_AFTER and opp_games >= ELO_RANKED_AFTER
                elo["win_chance"] = (round(100 / (1 + 10 ** ((opp_before - before) / 400)))
                                     if both_ranked else None)
                elo["opp"] = {"name": opponent, "ranked": opp_games >= ELO_RANKED_AFTER,
                              "tier": elo_tier(opp_after)[0], "tier_name": elo_tier(opp_after)[1], "games": opp_games}
                elo["segments"] = elo_segments(before, after)
                # a promotion earned by THIS duel (or the duel that finished the placement): result.html plays the
                # rank-up animation. "from" 0 = was unranked. Only for rated human duels, never for bot matches.
                elo["promo"] = None
                if elo["ranked"]:
                    if elo["promoted"] and my_games - 1 >= ELO_RANKED_AFTER:
                        elo["promo"] = {"from": old_no, "to": elo["tier"], "from_name": old_name, "to_name": elo["tier_name"]}
                    elif my_games == ELO_RANKED_AFTER:
                        elo["promo"] = {"from": 0, "to": elo["tier"], "from_name": "Unranked", "to_name": elo["tier_name"]}
                nxt = next((t for t in reversed(ELO_TIERS) if t[0] > after), None)
                elo["next"] = ({"name": nxt[2], "low": nxt[0], "to_go": int(math.ceil(nxt[0] - after))}
                               if nxt else None)
    bot_note = ""                              # bot matches: a line under the rating when the daily limit cut the gain
    if opponent == BOT_USERNAME:               # a bot match is not in duels: it pays no XP, its rating change is in bot_elo
        xp_gain = None
        with db() as conn:
            be = conn.execute("SELECT rating_before, rating_after, delta_full FROM bot_elo WHERE lobby_id = ? AND username = ?",
                              (d["id"], me)).fetchone()
            if be is not None:
                subj = d["subject"]
                before, after = be["rating_before"], be["rating_after"]
                my_games = get_rating(conn, me, subj)[1]
                elo = rating_card(subj, after, my_games)
                elo["delta"] = int(round(after - before))
                elo["before"] = int(round(before))
                old_no, old_name = elo_tier(before)
                elo["tier_before"] = old_name
                elo["promoted"] = elo["tier"] > old_no
                elo["demoted"] = elo["tier"] < old_no
                elo["win_chance"] = None
                elo["opp"] = {"name": opponent, "ranked": False, "tier": 1, "tier_name": "", "games": 0}
                elo["segments"] = elo_segments(before, after)
                elo["promo"] = None                    # no rank-up animation from a bot match
                nxt = next((t for t in reversed(ELO_TIERS) if t[0] > after), None)
                elo["next"] = ({"name": nxt[2], "low": nxt[0], "to_go": int(math.ceil(nxt[0] - after))}
                               if nxt else None)
                if be["delta_full"] > 0 and elo["delta"] < be["delta_full"]:
                    bot_note = (f"You've reached today's limit of {BOT_ELO_DAILY_CAP} rating points from bot matches, "
                                "so this one counted for less.")
    elo_now = None                             # not rated (bot match etc.): still show where the player stands
    if elo is None:
        with db() as conn:
            cur_rating, cur_games = get_rating(conn, me, d["subject"])
        elo_now = rating_card(d["subject"], cur_rating, cur_games)
        if elo_now["ranked"]:
            elo_now["segments"] = elo_segments(cur_rating, cur_rating)
            nxt_now = next((t for t in reversed(ELO_TIERS) if t[0] > cur_rating), None)
            elo_now["next"] = ({"name": nxt_now[2], "low": nxt_now[0], "to_go": int(math.ceil(nxt_now[0] - cur_rating))}
                               if nxt_now else None)
    with db() as conn:
        ratings = rating_summary(conn, me)       # one card per subject, for the "your ratings" list
    for rt in ratings:                         # ladder bar segments for each subject (result.html)
        rt["segments"] = elo_segments(rt["rating"], rt["rating"])
    # extra numbers for the result screen: totals, accuracy, rank and weekly league
    with db() as conn:
        urow = conn.execute("SELECT xp, league, league_xp FROM users WHERE username = ?", (me,)).fetchone()
        answered, correct_n = conn.execute(
            "SELECT COUNT(*), COALESCE(SUM(is_correct), 0) FROM answers WHERE lobby_id = ? AND username = ?",
            (d["id"], me)).fetchone()
        xp_now = urow["xp"] if urow else 0
        my_rank = rank_of(conn, xp_now)
        league_tick(conn)
        linfo = league_info(conn)
        my_tier = urow["league"] if urow else 1
        lb = build_league_board(conn, me, my_tier, linfo)
        league_name = lb["name"]
    stats = {"correct": int(correct_n), "answered": int(answered),
             "questions": sum(1 for r in rows if not r["skipped"]),
             "accuracy": round(100 * correct_n / answered) if answered else 0,
             "rank": my_rank, "total_xp": xp_now,
             "league": league_name, "league_xp": urow["league_xp"] if urow else 0,
             "league_open": linfo["open_count"] > 1}
    # league section: ladder, place, zone, and how far the promotion / safety line is
    board = lb["board"]
    mine_b = next((b for b in board if b["me"]), None)
    my_wxp = urow["league_xp"] if urow else 0
    up_n, down_n = lb["promote_count"], lb["demote_count"]
    cutoff = board[up_n - 1]["league_xp"] if up_n and len(board) >= up_n else None
    safe = board[len(board) - down_n - 1]["league_xp"] if down_n and len(board) > down_n else None
    zone = mine_b["zone"] if mine_b else None
    league = {"info": linfo, "tier": my_tier, "name": lb["name"], "players": lb["players"], "active": lb["active"],
              "place": mine_b["rank"] if mine_b else None, "zone": zone, "xp": my_wxp,
              "gain": int(xp_gain or 0), "promote_count": up_n, "demote_count": down_n,
              "can_promote": lb["can_promote"], "can_demote": lb["can_demote"],
              "needs_active": lb["needs_active"], "min_active": lb["min_active"],
              "next_name": next((l["name"] for l in linfo["leagues"] if l["tier"] == my_tier + 1), None),
              "cutoff": cutoff, "to_promo": max(0, cutoff - my_wxp + 1) if cutoff is not None and zone != "up" else 0,
              "to_safe": max(0, safe - my_wxp + 1) if safe is not None and zone == "down" else 0,
              "bar_pct": round(min(100, 100 * my_wxp / cutoff), 1) if cutoff else None,
              "before_pct": round(min(100, 100 * max(0, my_wxp - int(xp_gain or 0)) / cutoff), 1) if cutoff else None,
              "promote_pct": round(LEAGUE_PROMOTE_SHARE * 100), "demote_pct": round(LEAGUE_DEMOTE_SHARE * 100),
              "seconds_left": linfo["seconds_left"]}
    if d["winner"] is None:
        headline, outcome = "It's a draw", "draw"
    elif d["winner"] == me:
        headline, outcome = "You won!", "win"
    else:
        headline, outcome = "You lost", "loss"
    note = ""
    if d["finish_reason"] == "forfeit":
        note = ("Your opponent left the duel." if outcome == "win"
                else "You were away too long, so the duel ended." if outcome == "loss"
                else "Both players left.")
    if xp_gain is not None and opponent != BOT_USERNAME:
        with db() as conn:
            aw = away_wins(conn, d).get(me, 0)
        if aw:
            xp_note = ("%d question%s won because your opponent left the tab paid %d%% of the usual XP (+%s each)."
                       % (aw, "" if aw == 1 else "s", round(AWAY_WIN_SHARE * 100), round(XP_PER_CORRECT * AWAY_WIN_SHARE, 2)))
    return render_template("result.html", code=code, me=me, opponent=opponent or "Opponent",
                           my_pts=my_pts, opp_pts=opp_pts, headline=headline, outcome=outcome,
                           note=note, rows=rows, xp_gain=xp_gain, xp_note=xp_note, bot_note=bot_note, reported=reported, elo=elo, elo_now=elo_now,
                           vs_bot=opponent == BOT_USERNAME, stats=stats, league=league, ratings=ratings, subject=d["subject"],
                           xp_win=XP_WIN, xp_draw=XP_DRAW, xp_correct=XP_PER_CORRECT)


# ---------------------------------------------------------------- XP, leaderboard, profile
def elo_segments(before, after):
    """The five Elo tiers as bar segments with how full each is before and after this duel (0-100)."""
    lows = [t[0] for t in reversed(ELO_TIERS)]                   # 0, 1200, 1400, 1650, 2000
    names = [(t[1], t[2]) for t in reversed(ELO_TIERS)]
    shown_low = [800] + lows[1:]                                  # the lowest tier is drawn from 800
    ends = lows[1:] + [lows[-1] + 200]                            # the top tier is drawn up to +200
    def pct(r, lo, hi):
        return round(max(0.0, min(1.0, (r - lo) / (hi - lo))) * 100, 1)
    return [{"tier": names[i][0], "name": names[i][1], "low": lows[i],
             "before_pct": pct(before, shown_low[i], ends[i]), "after_pct": pct(after, shown_low[i], ends[i])}
            for i in range(len(lows))]


def rank_of(conn, xp):
    """Position on the all-time leaderboard (ties share a rank). None until you have XP."""
    if not xp or xp <= 0:
        return None
    return conn.execute("SELECT COUNT(*) FROM users WHERE xp > ? AND banned = 0", (xp,)).fetchone()[0] + 1


@app.route("/leaderboard")
@login_required
def leaderboard():
    """The leaderboard IS the league: /leaderboard opens the weekly league board.
    ?view=all is the all-time board, ?view=following is you and the players you follow
    (banned players are left out of both)."""
    me = session["username"]
    view = request.args.get("view")
    if view not in ("all", "following"):
        return redirect(url_for("league_page"))
    with db() as conn:
        league_tick(conn)                   # so the league badges shown are this week's
        linfo = league_info(conn)
        if view == "following":
            rows = conn.execute(
                """SELECT username, xp, last_seen, league,
                          (SELECT COUNT(*) FROM duels WHERE winner = users.username) AS wins
                   FROM users
                   WHERE banned = 0 AND (username = :me
                         OR username IN (SELECT followee FROM follows WHERE follower = :me))
                   ORDER BY xp DESC, username LIMIT 50""", {"me": me}).fetchall()
        else:
            rows = conn.execute(
                """SELECT username, xp, last_seen, league,
                          (SELECT COUNT(*) FROM duels WHERE winner = users.username) AS wins
                   FROM users WHERE xp > 0 AND banned = 0 ORDER BY xp DESC, username LIMIT 50""").fetchall()
        mine = conn.execute(
            """SELECT xp, league, (SELECT COUNT(*) FROM duels WHERE winner = users.username) AS wins
               FROM users WHERE username = ?""", (me,)).fetchone()
        my_xp = mine["xp"] if mine else 0
        if view == "following":      # your place among yourself and the players you follow
            my_rank = conn.execute(
                """SELECT COUNT(*) FROM users WHERE banned = 0 AND xp > :xp
                   AND username IN (SELECT followee FROM follows WHERE follower = :me)""",
                {"xp": my_xp, "me": me}).fetchone()[0] + 1
        else:
            my_rank = rank_of(conn, my_xp)
        following = {r["followee"] for r in conn.execute(
            "SELECT f.followee FROM follows f JOIN users u ON u.username = f.followee "
            "WHERE f.follower = ? AND u.banned = 0", (me,))}
        invite = invite_info(conn, me)
        elo_best = best_elo_by_user(conn, [r["username"] for r in rows] + [me])
    board, rank, prev = [], 0, None
    for i, r in enumerate(rows, 1):
        if r["xp"] != prev:                 # equal XP shares the same rank
            rank, prev = i, r["xp"]
        board.append({"rank": rank, "username": r["username"], "xp": r["xp"],
                      "wins": r["wins"], "me": r["username"] == me,
                      "online": r["username"] == me or is_online(r["last_seen"]),
                      "tier": r["league"] or 1,
                      "elo": elo_best.get(r["username"]),
                      "following": r["username"] in following})
    show_mine = my_rank is not None and not any(b["me"] for b in board)
    return render_template("leaderboard.html", board=board, show_mine=show_mine, me=me,
                           my_rank=my_rank, my_xp=my_xp, my_wins=mine["wins"] if mine else 0,
                           view=view, following_count=len(following), invite=invite,
                           my_elo=elo_best.get(me),
                           my_tier=(mine["league"] if mine else None) or 1,
                           league_names={l["tier"]: l["name"] for l in linfo["leagues"]},
                           leagues_open=linfo["open_count"],
                           next_url=request.full_path.rstrip("?"))


def duel_history(conn, username, limit=20):
    rows = conn.execute("SELECT * FROM duels WHERE (host = :u OR guest = :u) "
                        "AND id > COALESCE((SELECT duel_id FROM duel_history_cleared WHERE username = :u), 0) "
                        "ORDER BY id DESC LIMIT :n", {"u": username, "n": limit}).fetchall()
    history = []
    for r in rows:
        is_host = r["host"] == username
        history.append({
            "opponent": r["guest"] if is_host else r["host"],
            "mine": r["host_score"] if is_host else r["guest_score"],
            "theirs": r["guest_score"] if is_host else r["host_score"],
            "result": "Draw" if r["winner"] is None else ("Win" if r["winner"] == username else "Loss"),
            "subject": r["subject"],
            "syllabus": r["syllabus"],
            "date": r["finished_at"][:10],
            "xp": r["host_xp"] if is_host else r["guest_xp"],
            "forfeit": r["reason"] == "forfeit",
        })
    return history


def build_practice(conn, username):
    """Solo practice numbers for the profile: totals over ALL finished runs, plus the latest runs."""
    st = conn.execute(
        """SELECT COUNT(*) AS runs,
                  COALESCE(SUM(correct_count), 0) AS correct,
                  COALESCE(SUM(wrong_count), 0) AS wrong,
                  COALESCE(SUM(skipped_count), 0) AS skipped,
                  COALESCE(SUM(unopened_count), 0) AS unopened,
                  MAX(score) AS best_score
           FROM practice_sessions WHERE username = ? AND status = 'finished'""",
        (username,)).fetchone()
    rows = conn.execute(
        """SELECT ps.*, COALESCE(px.xp, 0) AS xp, COALESCE(px.xp_full, 0) AS xp_full
           FROM practice_sessions ps LEFT JOIN practice_xp px ON px.session_id = ps.id
           WHERE ps.username = ? AND ps.status = 'finished'
             AND ps.id > COALESCE((SELECT c.session_id FROM practice_history_cleared c
                                    WHERE c.username = ps.username), 0)
           ORDER BY ps.id DESC LIMIT ?""", (username, PRACTICE_HISTORY)).fetchall()
    return {"runs": st["runs"], "correct": st["correct"], "wrong": st["wrong"],
            "skipped": st["skipped"], "unopened": st["unopened"], "best_score": st["best_score"],
            "history": [dict(practice_summary(r, xp=r["xp"], xp_full=r["xp_full"]),
                             date=r["created_at"][:10]) for r in rows]}


def solved_per_day(conn, username, kind, since_day):
    """{'2026-11-13': questions solved that day} for kind 'duel' or 'practice', from since_day
    on. Days are India days (UTC + 5:30). A duel counts the answers the player got right."""
    if kind == "duel":
        rows = conn.execute(
            """SELECT date(finished_at, '+330 minutes') AS day,
                      SUM((CASE WHEN host = :u THEN host_correct ELSE guest_correct END)
                          * (CASE WHEN mode = 'formula' THEN :share ELSE 1 END)) AS n
               FROM duels WHERE (host = :u OR guest = :u)
                 AND date(finished_at, '+330 minutes') >= :since
               GROUP BY day""", {"u": username, "since": since_day, "share": FORMULA_REWARD}).fetchall()
        # doubles matches count too: every question the player's TEAM answered right
        rows = list(rows) + conn.execute(
            """SELECT date(m.finished_at, 'unixepoch', '+330 minutes') AS day, SUM(p.correct * :share) AS n
               FROM doubles_players p JOIN doubles_matches m ON m.id = p.match_id
               WHERE p.username = :u AND m.status = 'finished' AND m.finished_at IS NOT NULL
                 AND date(m.finished_at, 'unixepoch', '+330 minutes') >= :since
               GROUP BY day""", {"u": username, "since": since_day, "share": DOUBLES_REWARD}).fetchall()
    else:
        rows = conn.execute(
            """SELECT date(finished_at, 'unixepoch', '+330 minutes') AS day,
                      SUM(correct_count) AS n
               FROM practice_sessions
               WHERE username = :u AND status = 'finished' AND finished_at IS NOT NULL
                 AND date(finished_at, 'unixepoch', '+330 minutes') >= :since
               GROUP BY day""", {"u": username, "since": since_day}).fetchall()
    total = {}
    for r in rows:                                   # (a day can come from more than one query: add them up)
        if r["n"]:
            total[r["day"]] = total.get(r["day"], 0) + r["n"]
    return {day: (int(n) if float(n).is_integer() else round(n, 2)) for day, n in total.items()}


def goal_stage_marks(kind, target):
    """[(questions needed, XP), ...] for the three stages. The same numbers as the bubbles on the
    page (target/3, 2*target/3, 3*(target/3)), so what is lit and what is paid never disagree."""
    q = target // 3
    return [(i * q, GOAL_STAGE_XP[kind][i - 1]) for i in (1, 2, 3)]


def pay_goal_stages(conn, username, kind):
    """Pay every goal stage that today's solved count has reached and that was not paid yet.
    Called right after a duel / solo run is saved, in the same transaction. More than one stage
    can be paid at once (a long run), and a stage already reached before this feature existed is
    paid on the next finished duel / run. Returns the XP paid now."""
    today = today_ist()
    solved = solved_per_day(conn, username, kind, today).get(today, 0)
    target = GOAL_DUEL if kind == "duel" else GOAL_PRACTICE
    total = 0
    for stage, (need, xp) in enumerate(goal_stage_marks(kind, target), start=1):
        if solved < need:
            break
        # the UNIQUE key makes this pay once: INSERT OR IGNORE does nothing the second time
        cur = conn.execute("INSERT OR IGNORE INTO goal_rewards (username, kind, day, stage, xp) "
                           "VALUES (?, ?, ?, ?, ?)", (username, kind, today, stage, xp))
        if cur.rowcount == 1:
            add_xp(conn, username, xp, league=True)
            total += xp
    return total


def goal_json(solved, target, kind="duel"):
    """One goal meter. `reached` milestones are lit; `fill` (0-100) is how far the line between
    the first and the last milestone is drawn, so it grows smoothly toward the next one."""
    progress = solved * GOAL_STEPS / target
    reached = min(GOAL_STEPS, int(progress))
    if reached == 0:
        fill = 0.0
    elif reached >= GOAL_STEPS:
        fill = 100.0
    else:
        fill = round((reached - 1 + (progress - reached)) / (GOAL_STEPS - 1) * 100, 1)
    shown = int(solved) if float(solved).is_integer() else round(solved, 1)     # rapid fire can give a half
    return {"solved": shown, "target": target, "steps": GOAL_STEPS, "reached": reached,
            "fill": fill, "done": solved >= target,
            "stages": [{"at": at, "xp": xp} for at, xp in goal_stage_marks(kind, target)]}


def goal_info(conn, username):
    """Today's two goal meters: {'duel': {...}, 'practice': {...}}."""
    today = today_ist()
    return {kind: goal_json(solved_per_day(conn, username, kind, today).get(today, 0), target, kind)
            for kind, target in (("duel", GOAL_DUEL), ("practice", GOAL_PRACTICE))}


def build_heat(conn, username):
    """Numbers for the green activity calendars on the profile (one per tab)."""
    today = today_ist()
    since = (date.fromisoformat(today) - timedelta(days=HEAT_WEEKS * 7)).isoformat()
    return {"today": today, "weeks": HEAT_WEEKS,
            "duel": {"goal": GOAL_DUEL, "days": solved_per_day(conn, username, "duel", since)},
            "practice": {"goal": GOAL_PRACTICE, "days": solved_per_day(conn, username, "practice", since)}}


ACTIVITY_LIMIT = 3000           # newest duels / runs sent to the profile graph (the totals are always exact)


def build_activity(conn, username):
    """One small row per finished duel and per finished practice run, oldest first. The profile page
    works out Day / Week / Month and the line graph from these (t = unix seconds, UTC).
    Duel: r = W / D / L, c = questions this player WON (points scored, from host_score /
    guest_score; not "answers that were correct", which can differ), n = questions in the duel.
    Practice run: c / w / s / u = correct / wrong / skipped / not-opened questions."""
    duels = []
    for d in conn.execute(
            """SELECT CAST(strftime('%s', finished_at) AS INTEGER) AS t, host, winner,
                      host_score, guest_score, num_questions
               FROM duels WHERE host = ? OR guest = ? ORDER BY id DESC LIMIT ?""",
            (username, username, ACTIVITY_LIMIT)):
        duels.append({"t": d["t"],
                      "r": "D" if d["winner"] is None else ("W" if d["winner"] == username else "L"),
                      "c": d["host_score"] if d["host"] == username else d["guest_score"],
                      "n": d["num_questions"]})
    runs = [{"t": int(s["finished_at"]), "c": s["correct_count"], "w": s["wrong_count"], "s": s["skipped_count"],
             "u": s["unopened_count"]}
            for s in conn.execute(
                """SELECT finished_at, correct_count, wrong_count, skipped_count, unopened_count FROM practice_sessions
                   WHERE username = ? AND status = 'finished' ORDER BY id DESC LIMIT ?""",
                (username, ACTIVITY_LIMIT))]
    return {"duels": duels[::-1], "practice": runs[::-1]}


def build_profile(conn, username, viewer=None):
    league_tick(conn)                       # so the league shown is this week's
    user = conn.execute("SELECT username, grade, xp, banned, is_bot, is_guest, league, last_seen FROM users WHERE username = ?",
                        (username,)).fetchone()
    if user is None or user["banned"] or user["is_bot"] or user["is_guest"]:     # a banned player's (or the bot's, or a guest's) profile is gone for everyone
        abort(404)
    league = league_info(conn)
    st = conn.execute(
        """SELECT COUNT(*) AS played,
                  COALESCE(SUM(winner = :u), 0) AS wins,
                  COALESCE(SUM(winner IS NULL), 0) AS draws,
                  COALESCE(SUM(CASE WHEN host = :u THEN host_correct ELSE guest_correct END), 0) AS correct
           FROM duels WHERE host = :u OR guest = :u""", {"u": username}).fetchone()
    played, wins, draws = st["played"], st["wins"], st["draws"]
    followers, following = follow_counts(conn, username)
    data = {"user": user, "rank": rank_of(conn, user["xp"]), "played": played, "wins": wins,
            "online": username == viewer or is_online(user["last_seen"]),
            "draws": draws, "losses": played - wins - draws,
            "win_rate": round(100 * wins / played) if played else 0,
            "correct": st["correct"], "history": duel_history(conn, username),
            "practice": build_practice(conn, username), "activity": build_activity(conn, username),
            "heat": build_heat(conn, username),
            "followers": followers, "following": following, "ratings": rating_summary(conn, username),
            "elo_ladder": elo_ladder(),
            "i_follow": False, "follows_me": False,
            # leagues_open: with only Bronze open every player is in it, so a page may hide the badge
            "league_tier": user["league"], "leagues_open": league["open_count"],
            "league_name": next(l["name"] for l in league["leagues"] if l["tier"] == user["league"])}
    if viewer and viewer != username:
        data["i_follow"] = is_following(conn, viewer, username)
        data["follows_me"] = is_following(conn, username, viewer)
    return data


@app.route("/profile")
@login_required
def profile():
    """Your own profile: includes private details (your class) and the XP per duel."""
    with db() as conn:
        data = build_profile(conn, session["username"])
        invite = invite_info(conn, session["username"])
    return render_template("profile.html", is_self=True, invite=invite,
                           avatar_presets=AVATAR_PRESETS, avatar_current=avatar_info(session["username"]),
                           **data)


@app.route("/api/theme", methods=["POST"])
@login_required
def set_theme():
    """Saves the colour theme chosen with the theme button in the top bar. The page sends it with
    fetch (JSON answer); without JavaScript the form posts here and is sent back to the profile."""
    wants_json = "application/json" in request.headers.get("Accept", "")
    theme = request.form.get("theme", "")
    if not csrf_ok() or theme not in THEMES:
        if wants_json:
            return jsonify(error="bad request"), 400
        abort(400)
    with db() as conn:
        conn.execute("UPDATE users SET theme = ? WHERE username = ?", (theme, session["username"]))
    if wants_json:
        return jsonify(theme=theme)
    return redirect(url_for("profile"))


# ---------------------------------------------------------------- skill tree
# A private journal, see SKILL_LEVELS above. A row in skill_progress = "this topic is unlocked". The boxes above a
# topic (chapter, subject, class) have no rows: the page lights them up when any topic under them is unlocked.
def skill_node_json(row):
    return {"questions": row["questions"], "level": row["level"],
            "unlocked_at": row["unlocked_at"], "updated_at": row["updated_at"]}


@app.route("/skill-tree")
@login_required
def skill_tree():
    """The Skill Tree page (profile -> View skill tree). Everything is drawn by static/js/skill-tree.js."""
    with db() as conn:
        seen = conn.execute("SELECT 1 FROM skill_intro_seen WHERE username = ?", (session["username"],)).fetchone()
    return render_template("skill_tree.html", username=session["username"], show_intro=seen is None)


@app.route("/api/skill-tree-intro", methods=["POST"])
@login_required
def skill_tree_intro_seen():
    """The player closed the first-visit note, so it is not shown to them again (on any device)."""
    if not csrf_ok():
        return jsonify(error="bad request"), 400
    with db() as conn:
        conn.execute("INSERT OR IGNORE INTO skill_intro_seen (username) VALUES (?)", (session["username"],))
    return jsonify(result="ok")


@app.route("/api/skill-tree")
@login_required
def skill_tree_api():
    """The syllabus tree plus this player's unlocked topics: {node_id: {questions, level, ...}}.
    A saved row whose topic was later removed from skill_syllabus.py is simply not sent."""
    with db() as conn:
        rows = conn.execute("SELECT node_id, questions, level, unlocked_at, updated_at FROM skill_progress "
                            "WHERE username = ?", (session["username"],)).fetchall()
    progress = {r["node_id"]: skill_node_json(r) for r in rows if r["node_id"] in SKILL_TOPICS}
    return no_store(jsonify(tree=SYLLABUS_JSON, progress=progress, levels=SKILL_LEVELS,
                            questions_max=SKILL_QUESTIONS_MAX, links=links_json()))


@app.route("/api/skill-tree/<node_id>", methods=["POST", "DELETE"])
@login_required
def skill_tree_node(node_id):
    """POST: unlock a topic and/or edit it. JSON (both optional): questions (0 to SKILL_QUESTIONS_MAX), level.
    A new unlock without them starts at 0 questions and 'basic'; on an unlocked topic only the sent fields change.
    Unlocking twice is harmless. DELETE: lock the topic again (what was typed for it is deleted)."""
    if not csrf_ok():
        return jsonify(error="bad request"), 400
    if node_id not in SKILL_TOPICS:
        return jsonify(error="not found"), 404
    me = session["username"]
    if request.method == "DELETE":
        with db() as conn:
            cur = conn.execute("DELETE FROM skill_progress WHERE username = ? AND node_id = ?", (me, node_id))
        return jsonify(result="ok", removed=cur.rowcount > 0)
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(error="bad request"), 400
    questions, level = data.get("questions"), data.get("level")
    if questions is not None and (not isinstance(questions, int) or isinstance(questions, bool)
                                  or not 0 <= questions <= SKILL_QUESTIONS_MAX):
        return jsonify(error="bad questions", limit=SKILL_QUESTIONS_MAX), 400
    if level is not None and level not in SKILL_LEVELS:
        return jsonify(error="bad level"), 400
    with db() as conn:
        cur = conn.execute("INSERT OR IGNORE INTO skill_progress (username, node_id, questions, level) "
                           "VALUES (?, ?, ?, ?)", (me, node_id, questions or 0, level or "basic"))
        created = cur.rowcount == 1
        if not created and (questions is not None or level is not None):
            conn.execute("UPDATE skill_progress SET questions = COALESCE(?, questions), level = COALESCE(?, level), "
                         "updated_at = CURRENT_TIMESTAMP WHERE username = ? AND node_id = ?",
                         (questions, level, me, node_id))
        row = conn.execute("SELECT questions, level, unlocked_at, updated_at FROM skill_progress "
                           "WHERE username = ? AND node_id = ?", (me, node_id)).fetchone()
    return no_store(jsonify(node=skill_node_json(row), created=created)), (201 if created else 200)



@app.route("/profile/<username>")
@login_required
def public_profile(username):
    """What other players see: no class, no private details."""
    if username == session["username"]:
        return redirect(url_for("profile"))
    with db() as conn:
        data = build_profile(conn, username, viewer=session["username"])
    return render_template("profile.html", is_self=False, **data)


# ---------------------------------------------------------------- profile pictures
# A player picks one of the ready-made pictures (static/avatars/<slug>.svg) or uploads their own.
# The browser crops an upload to a 256x256 PNG (static/js/avatar.js), the server only accepts exactly
# that and checks it really is a PNG, so anything that is not an image is refused. Uploads live in
# the avatar_images table and are served from /avatar/<username>. Every page shows a picture with
#     {{ avatar_img(username, 'sm') }}      sizes: xs 22px, sm 30px, md 40px, lg 64px, xl 112px
# (or {{ avatar_url(username) }} if you only need the address), so the picture follows the username.
AVATAR_PRESETS = (          # (slug, label), the order of the picker (5 per row)
    ("pi", "Pi"), ("sigma", "Sigma"), ("infinity", "Infinity"), ("integral", "Integral"), ("spiral", "Golden spiral"),
    ("dragon-eye", "Dragon eye"), ("dragon-wing", "Dragon wing"), ("dragon-head", "Dragon"),
    ("planet", "Ringed planet"), ("moon", "Moon"),
    ("comet", "Comet"), ("galaxy", "Galaxy"), ("atom", "Atom"), ("dna", "DNA"), ("benzene", "Benzene"),
)
AVATAR_SLUGS = {slug for slug, _ in AVATAR_PRESETS}
AVATAR_PX = 256                       # the size of an uploaded picture (the browser makes it)
AVATAR_MAX_BYTES = 450 * 1024         # a 256x256 PNG is far smaller than this
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
PNG_END = b"\x00\x00\x00\x00IEND\xaeB`\x82"
AVATAR_SIZES = ("xs", "sm", "md", "lg", "xl")


def avatar_info(username):
    """(kind, value, version) of a player's picture, looked up once per request.
    kind is 'default', 'preset' (value = slug) or 'custom'."""
    cache = getattr(g, "_avatar_cache", None)
    if cache is None:
        cache = g._avatar_cache = {}
    if username not in cache:
        try:
            with db() as conn:
                row = conn.execute("SELECT avatar, avatar_v FROM users WHERE username = ?", (username,)).fetchone()
        except sqlite3.Error:                # a picture problem must never break a page: show the default
            row = None
        kind, value, version = "default", "default", 0
        if row is not None:
            version = row["avatar_v"] or 0
            if row["avatar"] == "c":
                kind, value = "custom", "c"
            elif row["avatar"].startswith("p:") and row["avatar"][2:] in AVATAR_SLUGS:
                kind, value = "preset", row["avatar"][2:]
        cache[username] = {"kind": kind, "value": value, "v": version}
    return cache[username]


@app.template_global()
def avatar_url(username):
    a = avatar_info(username)
    if a["kind"] == "custom":
        return url_for("avatar_image", username=username, v=a["v"])
    return url_for("static", filename="avatars/%s.svg" % a["value"], v=1)


@app.template_global()
def avatar_img(username, size="md", extra=""):
    """The round picture of a player, ready to drop in a template."""
    size = size if size in AVATAR_SIZES else "md"
    return Markup('<span class="av av-{size} {extra}" data-user="{user}"><img src="{src}" alt="" '
                  'loading="lazy" decoding="async"></span>').format(
        size=size, extra=extra, user=username, src=avatar_url(username))


@app.route("/avatar/<username>")
@login_required
def avatar_image(username):
    """The uploaded picture of a player (the ready-made ones are plain static files)."""
    with db() as conn:
        row = conn.execute("SELECT data FROM avatar_images WHERE username = ?", (username,)).fetchone()
    if row is None:
        return redirect(url_for("static", filename="avatars/default.svg"))
    resp = Response(row["data"], mimetype="image/png")
    resp.headers["X-Content-Type-Options"] = "nosniff"
    # the address changes (?v=) whenever the picture does, so browsers may keep it
    resp.headers["Cache-Control"] = ("private, max-age=31536000, immutable" if request.args.get("v")
                                     else "private, no-cache")
    return resp


def avatar_reply(username):
    a = avatar_info(username)
    return jsonify(ok=True, url=avatar_url(username), kind=a["kind"], value=a["value"])


def save_avatar(username, value, png=None):
    """value: '' (default), 'p:<slug>' or 'c' (with the PNG bytes)."""
    with db() as conn:
        if png is not None:
            conn.execute("INSERT OR REPLACE INTO avatar_images (username, data, updated_at) VALUES (?, ?, ?)",
                         (username, png, time.time()))
        conn.execute("UPDATE users SET avatar = ?, avatar_v = avatar_v + 1 WHERE username = ?", (value, username))
    g._avatar_cache = {}                 # so avatar_reply shows the new picture


def clean_png(data):
    """The PNG bytes to store, or None if this is not a proper 256x256 PNG. With Pillow installed the
    picture is decoded and re-encoded (drops any hidden extra data); without it the PNG header and
    end marker are checked."""
    if len(data) > AVATAR_MAX_BYTES or len(data) < 70 or not data.startswith(PNG_SIGNATURE):
        return None
    if data[12:16] != b"IHDR" or struct.unpack(">II", data[16:24]) != (AVATAR_PX, AVATAR_PX):
        return None
    if not data.endswith(PNG_END):
        return None
    try:
        from io import BytesIO
        from PIL import Image
    except ImportError:
        return data
    try:
        im = Image.open(BytesIO(data))
        im.load()
        if im.size != (AVATAR_PX, AVATAR_PX):
            return None
        out = BytesIO()
        im.convert("RGBA").save(out, "PNG", optimize=True)
        return out.getvalue()
    except Exception:
        return None


@app.route("/api/avatar/upload", methods=["POST"])
@login_required
def avatar_upload():
    if not csrf_ok():
        return jsonify(error="Your session expired. Reload the page and try again."), 400
    if request.content_length and request.content_length > 2 * AVATAR_MAX_BYTES:
        return jsonify(error="That file is too big."), 413
    f = request.files.get("image")
    if f is None:
        return jsonify(error="No picture was sent."), 400
    png = clean_png(f.read(AVATAR_MAX_BYTES + 1))
    if png is None:
        return jsonify(error="That is not a valid picture. Please choose a PNG, JPG, WEBP or GIF image."), 415
    save_avatar(session["username"], "c", png)
    return avatar_reply(session["username"])


@app.route("/api/avatar/preset", methods=["POST"])
@login_required
def avatar_preset():
    if not csrf_ok():
        return jsonify(error="Your session expired. Reload the page and try again."), 400
    slug = request.form.get("preset", "")
    if slug == "default":
        save_avatar(session["username"], "")
    elif slug in AVATAR_SLUGS:
        save_avatar(session["username"], "p:" + slug)
    else:
        return jsonify(error="Unknown picture."), 400
    return avatar_reply(session["username"])


# ---------------------------------------------------------------- following (friends)
# One-way follows, like Instagram. "Friends" = you follow each other. A banned player
# stays in the follows table but is hidden from every list and count, and can't be
# followed or challenged.
def visible_user(conn, username):
    """The user row, or a 404 if the account doesn't exist or is banned."""
    row = conn.execute("SELECT username, xp FROM users WHERE username = ? AND banned = 0 AND is_bot = 0 AND is_guest = 0",
                       (username,)).fetchone()
    if row is None:
        abort(404)
    return row


def is_following(conn, follower, followee):
    return conn.execute("SELECT 1 FROM follows WHERE follower = ? AND followee = ?",
                        (follower, followee)).fetchone() is not None


def follow_counts(conn, username):
    """(followers, following) for a player, not counting banned players."""
    followers = conn.execute(
        "SELECT COUNT(*) FROM follows f JOIN users u ON u.username = f.follower "
        "WHERE f.followee = ? AND u.banned = 0", (username,)).fetchone()[0]
    following = conn.execute(
        "SELECT COUNT(*) FROM follows f JOIN users u ON u.username = f.followee "
        "WHERE f.follower = ? AND u.banned = 0", (username,)).fetchone()[0]
    return followers, following


def back_to(default_endpoint, **values):
    """Go back to the page the form was on (the hidden 'next' field) if it is a path on
    this site, otherwise to the default page."""
    nxt = request.form.get("next", "")
    if nxt.startswith("/") and not nxt.startswith("//") and nxt.isprintable() and "\\" not in nxt:
        return redirect(nxt)
    return redirect(url_for(default_endpoint, **values))


@app.route("/follow/<username>", methods=["POST"])
@login_required
def follow(username):
    verify_csrf()
    me = session["username"]
    if username == me:
        flash("You can't follow yourself.")
        return back_to("profile")
    with db() as conn:
        visible_user(conn, username)                   # missing or banned: 404
        if not is_following(conn, me, username):
            # ONE statement checks the cap and inserts, so two quick presses can't go over it
            cur = conn.execute(
                "INSERT OR IGNORE INTO follows (follower, followee) SELECT ?, ? WHERE "
                "(SELECT COUNT(*) FROM follows f JOIN users u ON u.username = f.followee "
                " WHERE f.follower = ? AND u.banned = 0) < ?",
                (me, username, me, FOLLOW_LIMIT))
            if cur.rowcount == 0:
                flash(f"You can follow up to {FOLLOW_LIMIT} players. Unfollow someone first.")
    return back_to("public_profile", username=username)


@app.route("/unfollow/<username>", methods=["POST"])
@login_required
def unfollow(username):
    verify_csrf()
    with db() as conn:
        conn.execute("DELETE FROM follows WHERE follower = ? AND followee = ?",
                     (session["username"], username))
    return back_to("public_profile", username=username)


@app.route("/profile/<username>/<kind>")
@login_required
def follow_list(username, kind):
    """kind = 'followers' (who follows this player) or 'following' (who they follow).
    Newest first, FOLLOWS_PER_PAGE per page, banned players left out."""
    if kind not in ("followers", "following"):
        abort(404)
    me = session["username"]
    page = request.args.get("page", "")
    page = int(page) if page.isdigit() and int(page) >= 1 else 1
    # shown = the column holding the player listed in each row, owner = the column holding
    # this profile's player. Both come from this fixed pair, never from the browser.
    shown, owner = ("follower", "followee") if kind == "followers" else ("followee", "follower")
    with db() as conn:
        visible_user(conn, username)
        total = conn.execute(
            f"SELECT COUNT(*) FROM follows f JOIN users u ON u.username = f.{shown} "
            f"WHERE f.{owner} = ? AND u.banned = 0", (username,)).fetchone()[0]
        pages = max(1, math.ceil(total / FOLLOWS_PER_PAGE))
        page = min(page, pages)
        rows = conn.execute(
            f"""SELECT u.username, u.xp,
                       EXISTS(SELECT 1 FROM follows x WHERE x.follower = :me AND x.followee = u.username) AS i_follow,
                       EXISTS(SELECT 1 FROM follows y WHERE y.follower = u.username AND y.followee = :me) AS follows_me
                FROM follows f JOIN users u ON u.username = f.{shown}
                WHERE f.{owner} = :owner AND u.banned = 0
                ORDER BY f.id DESC LIMIT :n OFFSET :o""",
            {"me": me, "owner": username, "n": FOLLOWS_PER_PAGE,
             "o": (page - 1) * FOLLOWS_PER_PAGE}).fetchall()
    people = [{"username": r["username"], "xp": r["xp"], "me": r["username"] == me,
               "i_follow": bool(r["i_follow"]),
               "friends": bool(r["i_follow"] and r["follows_me"])} for r in rows]
    return render_template("follow_list.html", owner=username, kind=kind, people=people,
                           total=total, page=page, pages=pages, is_self=username == me,
                           next_url=request.full_path.rstrip("?"))


# ---------------------------------------------------------------- duel invites
# "X is inviting you to a duel". Pressing Challenge on a profile makes a private lobby that
# only the invited player may join, plus a duel_invites row. The invited player's pages get an
# "invites" socket event (GET /api/invites remains as a fallback) and show a popup with Accept
# and Decline. Rules:
#  * Challenge on a profile only invites players you follow (one-way is enough). A rematch from
#    the result page needs no follow: you have just played them.
#  * unlimited invites over time, but ONE pending invite per sender: a player has one waiting
#    lobby, so a new invite (to anyone) replaces the old one (create_lobby cancels it)
#  * 3 of your invites declined in a row = no invites for a minute (users.invite_declines)
#  * an invite stops counting after INVITE_SECONDS
# Every state change is ONE conditional UPDATE ("... WHERE status = 'pending'"), so a double
# click, two tabs, or Accept at the same moment as Cancel can only ever have one winner.
def csrf_ok():
    """CSRF check for the JSON endpoints: the token comes in the X-CSRF-Token header (or a
    "csrf" form field). The pages get the token from csrf_token()."""
    expected = session.get("csrf")
    sent = request.headers.get("X-CSRF-Token", "") or request.form.get("csrf", "")
    return bool(expected) and hmac.compare_digest(sent.encode("utf-8"), expected.encode("utf-8"))


def in_duel(conn, username):
    """True if this player is in a duel right now. A duel whose player stopped sending
    heartbeats (closed the tab) no longer counts, so an abandoned duel can't block invites."""
    fresh = time.time() - FORFEIT_SECONDS
    in_lobby = conn.execute(
        """SELECT 1 FROM lobbies WHERE status = 'playing'
             AND ((host_id = :u AND host_seen > :t) OR (guest_id = :u AND guest_seen > :t)) LIMIT 1""",
        {"u": username, "t": fresh}).fetchone() is not None
    return in_lobby or in_doubles(conn, username)      # a running doubles match counts too


def close_invite(conn, invite_id, status, now):
    """pending -> declined / cancelled / expired. True only for the caller that changed it."""
    cur = conn.execute("UPDATE duel_invites SET status = ?, responded_at = ? "
                       "WHERE id = ? AND status = 'pending'", (status, now, invite_id))
    return cur.rowcount == 1


def drop_invite_lobby(conn, inv):
    """Delete the invite's lobby, but only while nobody has taken the guest seat."""
    conn.execute("DELETE FROM lobbies WHERE id = ? AND status = 'waiting' AND guest_id IS NULL",
                 (inv["lobby_id"],))


def cancel_invites_from(conn, user):
    """This player's pending invites stop counting (their waiting lobby is going away)."""
    conn.execute("UPDATE duel_invites SET status = 'cancelled', responded_at = ? "
                 "WHERE from_user = ? AND status = 'pending'", (time.time(), user))


def mark_invite_accepted(conn, code, now):
    """Called when a lobby's guest seat was taken: if that lobby belongs to a pending invite
    (the invited player joined with the code instead of the popup), close the invite."""
    row = conn.execute("SELECT i.id, i.from_user FROM duel_invites i JOIN lobbies l ON l.id = i.lobby_id "
                       "WHERE l.code = ? AND i.status = 'pending'", (code,)).fetchone()
    if row is not None:
        cur = conn.execute("UPDATE duel_invites SET status = 'accepted', responded_at = ? "
                           "WHERE id = ? AND status = 'pending'", (now, row["id"]))
        if cur.rowcount == 1:
            conn.execute("UPDATE users SET invite_declines = 0 WHERE username = ?", (row["from_user"],))


def invite_lobby_ok(conn, inv):
    """True while the invite's own lobby still waits for the invited player. Matches on the
    lobby id, which never repeats (the 4-digit code can be reused by a later lobby)."""
    return conn.execute("SELECT 1 FROM lobbies WHERE id = ? AND code = ? AND invited = ? "
                        "AND status = 'waiting' AND guest_id IS NULL",
                        (inv["lobby_id"], inv["code"], inv["to_user"])).fetchone() is not None


def settle_invite(conn, inv, now):
    """A pending invite that ran out of time, or whose lobby is gone, stops counting.
    Returns the invite's status afterwards."""
    if inv["status"] == "pending":
        if inv["expires_at"] <= now:
            if close_invite(conn, inv["id"], "expired", now):
                drop_invite_lobby(conn, inv)
        elif not invite_lobby_ok(conn, inv):
            close_invite(conn, inv["id"], "cancelled", now)
    return conn.execute("SELECT status FROM duel_invites WHERE id = ?", (inv["id"],)).fetchone()["status"]


def invite_json(inv, now):
    """An invite as the SENDER sees it. seconds_left, not a timestamp: the browser's own
    clock is never trusted (or needed)."""
    left = max(0, math.ceil(inv["expires_at"] - now)) if inv["status"] == "pending" else 0
    return {"id": inv["id"], "to": inv["to_user"], "status": inv["status"], "seconds_left": left}


def invite_gone(conn, invite_id, now):
    """The answer when Accept / Decline came too late: says why (expired, cancelled, ...)."""
    inv = conn.execute("SELECT * FROM duel_invites WHERE id = ?", (invite_id,)).fetchone()
    return jsonify(result="gone", reason=settle_invite(conn, inv, now))


def send_duel_invite(conn, me, username, subject, syllabus, now, chapters=None, amount=None, mode="normal"):
    """Make a private lobby for `username` and send them an invite with these settings.
    Returns (code, None) on success, or (None, message) when it can't be sent right now.
    The caller has already checked that `username` is a real player (visible_user) and, for
    the Challenge button, that `me` follows them; a rematch skips the follow check."""
    mine = conn.execute("SELECT invite_locked_until FROM users WHERE username = ?", (me,)).fetchone()
    if mine["invite_locked_until"] is not None and mine["invite_locked_until"] > now:
        return None, (f"{INVITE_DECLINE_LIMIT} of your invites were declined in a row. "
                      f"You can invite again in {math.ceil(mine['invite_locked_until'] - now)} seconds.")
    last = conn.execute("SELECT MAX(created_at) FROM duel_invites WHERE from_user = ?", (me,)).fetchone()[0]
    if last is not None and now - last < INVITE_COOLDOWN_SECONDS:
        return None, "Wait a moment before sending another invite."
    if in_duel(conn, me):
        return None, "Finish your current duel first."
    if in_duel(conn, username):
        return None, f"{username} is in a duel right now. Try again in a minute."
    try:
        lobby_code = create_lobby(conn, me, subject, syllabus, public=0, invited=username,
                                  chapters=chapters, amount=amount, mode=mode)      # amount None = random MIN..MAX
    except NotEnoughQuestions:
        if amount:
            return None, f"Not enough questions for a {amount}-question duel with this choice. Pick fewer questions or more chapters."
        return None, f"Not enough {subject} questions for the {syllabus} syllabus yet."
    made = conn.execute("SELECT id, num_questions, chapters FROM lobbies WHERE code = ?", (lobby_code,)).fetchone()
    lobby_id, amount = made["id"], made["num_questions"]   # the drawn count; duel_invites.num_questions is NOT NULL: keep the drawn count
    try:
        conn.execute(
            """INSERT INTO duel_invites (from_user, to_user, lobby_id, code, subject, num_questions,
                                         syllabus, chapters, created_at, expires_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (me, username, lobby_id, lobby_code, subject, amount, syllabus, made["chapters"],
             now, now + INVITE_SECONDS))
    except sqlite3.IntegrityError:        # the one-pending-invite-per-pair index said no (two tabs at once)
        conn.rollback()                   # also drops the lobby made just above
        return None, "You already have an invite waiting for them."
    # answered invites are only history: tidy the old ones now and then
    conn.execute("DELETE FROM duel_invites WHERE status != 'pending' AND responded_at < ?",
                 (now - INVITE_KEEP_DAYS * 86400,))
    return lobby_code, None


def pending_invite_from(conn, sender, receiver, now):
    """The live pending invite sender -> receiver, or None. An expired or orphaned one is
    settled first, so a dead invite never looks like a reason to join."""
    inv = conn.execute(
        "SELECT * FROM duel_invites WHERE from_user = ? AND to_user = ? AND status = 'pending' "
        "ORDER BY id DESC LIMIT 1", (sender, receiver)).fetchone()
    if inv is None:
        return None
    return inv if settle_invite(conn, inv, now) == "pending" else None


@app.route("/challenge/<username>", methods=["POST"])
@login_required
def challenge(username):
    """Challenge any player (no follow needed): makes a private lobby only they can join, sends them an
    invite (a popup on their pages) and takes you to the lobby, where you wait for the answer."""
    verify_csrf()
    me = session["username"]
    if username == me:
        flash("You can't challenge yourself.")
        return redirect(url_for("profile"))
    settings = read_settings()
    now = time.time()
    with db() as conn:
        visible_user(conn, username)
        back = redirect(url_for("public_profile", username=username))
        if settings is None:
            flash("Pick a subject and a syllabus.")
            return back
        subject, syllabus = settings
        lobby_code, error = send_duel_invite(conn, me, username, subject, syllabus, now)
        if error:
            flash(error)
            return back
    return redirect(url_for("lobby", code=lobby_code))


@app.route("/api/challenge/send", methods=["POST"])
@login_required
def challenge_send():
    """Challenge friends page. JSON: to, subject, syllabus, chapters (list, optional), num_questions
    (optional, MIN_QUESTIONS to MAX_QUESTIONS; left out = drawn at random in that range like every duel).
    Uses the same invite system as /challenge/<username> (private lobby + popup for the other
    player), but any player can be challenged (no follow needed). Returns {url: lobby page}."""
    data = request.get_json(silent=True) or {}
    to, subject = data.get("to"), data.get("subject")
    syllabus = data.get("syllabus", DEFAULT_SYLLABUS)
    chapters = data.get("chapters") or []
    amount = data.get("num_questions")        # None = random
    me = session["username"]
    if amount is not None and (type(amount) is not int or not MIN_QUESTIONS <= amount <= MAX_QUESTIONS):
        return jsonify(error=f"Pick {MIN_QUESTIONS} to {MAX_QUESTIONS} questions, or leave it random."), 400
    if (not isinstance(to, str) or subject not in SUBJECTS or syllabus not in SYLLABI
            or not isinstance(chapters, list) or len(chapters) > 60
            or any(not isinstance(c, str) or not c or len(c) > 100 for c in chapters)):
        return jsonify(error="Pick a player, a subject and a syllabus."), 400
    if to == me:
        return jsonify(error="You can't challenge yourself."), 400
    chapters = list(dict.fromkeys(chapters))
    with db() as conn:
        if conn.execute("SELECT 1 FROM users WHERE username = ? AND banned = 0 AND is_bot = 0 AND is_guest = 0",
                        (to,)).fetchone() is None:
            return jsonify(error="That player doesn't exist."), 404
        if chapters:       # only real chapters of this subject / syllabus (the names are shown to the other player)
            sql, args = "SELECT DISTINCT chapter FROM questions WHERE subject = ? AND image_path NOT LIKE 'formula/%'", [subject]
            if syllabus != "JE":
                sql += " AND grade = ?"
                args.append(int(syllabus))
            real = {r["chapter"] for r in conn.execute(sql, args)}
            chapters = [c for c in chapters if c in real]
            if not chapters:
                return jsonify(error="Those chapters don't exist for this subject and syllabus."), 400
        code, error = send_duel_invite(conn, me, to, subject, syllabus, time.time(),
                                       chapters=chapters, amount=amount)
    if error:
        return jsonify(error=error), 409
    return jsonify(url=url_for("lobby", code=code))


@app.route("/result/<code>/rematch", methods=["POST"])
@login_required
def rematch(code):
    """Rematch: invite the opponent of a just-finished duel with the same subject and syllabus.
    The form may carry num_questions (MIN_QUESTIONS to MAX_QUESTIONS); left empty = drawn at random like every duel.
    If they pressed Rematch too, join their waiting invite instead, so the pair goes
    straight into the duel. Works for any opponent (no follow needed); the usual invite
    popup appears on their pages."""
    verify_csrf()
    me = session["username"]
    now = time.time()
    with db() as conn:
        d, me = my_lobby(conn, code)
        if d["status"] == "waiting":
            return redirect(url_for("lobby", code=code))
        if d["status"] == "playing":
            return redirect(url_for("duel", code=code))
        back = redirect(url_for("result", code=code))
        rival = d["guest_id"] if me == d["host_id"] else d["host_id"]
        if not rival or rival == BOT_USERNAME:
            flash("There is nobody to rematch against in a bot duel.")
            return back
        if conn.execute("SELECT 1 FROM users WHERE username = ? AND banned = 0 AND is_bot = 0 AND is_guest = 0",
                        (rival,)).fetchone() is None:
            flash("That player is no longer available for a rematch.")
            return back
        # They may have pressed Rematch a moment earlier. Joining their waiting invite is
        # the rematch: it starts at once instead of leaving two invites looking at each other.
        inv = pending_invite_from(conn, rival, me, now)
        if inv is not None and claim_lobby(conn, inv["code"], me, inv["lobby_id"]):
            return redirect(url_for("duel", code=inv["code"]))
        raw = (request.form.get("num_questions") or "").strip()      # "" = Random
        if raw and raw not in {str(n) for n in range(MIN_QUESTIONS, MAX_QUESTIONS + 1)}:
            flash(f"Pick {MIN_QUESTIONS} to {MAX_QUESTIONS} questions, or leave it random.")
            return back
        new_code, error = send_duel_invite(conn, me, rival, d["subject"], d["syllabus"], now,
                                           amount=int(raw) if raw and not is_formula(d) else None,
                                           mode=d["mode"])
        # Both pressed at nearly the same moment, so neither saw the other before writing.
        # Their invite may have landed while ours was being made: prefer it and drop ours.
        inv = pending_invite_from(conn, rival, me, now)
        if inv is not None and claim_lobby(conn, inv["code"], me, inv["lobby_id"]):
            if new_code:
                cancel_invites_from(conn, me)
                conn.execute("DELETE FROM lobbies WHERE code = ? AND host_id = ? AND status = 'waiting'",
                             (new_code, me))
            return redirect(url_for("duel", code=inv["code"]))
        if error:
            flash(error)
            return back
    return redirect(url_for("lobby", code=new_code))


# ---------------------------------------------------------------- no-login challenge links
# The host makes a private lobby + a row in guest_links (a random token). The friend opens /c/<token>,
# types a short name (guest_page), and gets a temporary users row with is_guest = 1. They wait on
# guest_wait, which asks guest_status every 2 seconds; as soon as the host is on the waiting page (host_seen
# is fresh) the friend takes the guest seat and both are moved into the duel by the code that already exists.
# A link duel is "unranked": on_duel_finished() sees a guest and pays nothing (no XP, Elo, streak, feed post, or
# history row), and result() shows result_link.html instead of the full result page.
def client_ip():
    """The visitor's IP address. Behind a reverse proxy (GUEST_PROXIES >= 1) the connection's own address is the
    proxy's, so the real one is read from X-Forwarded-For, counting from the right (the part a visitor can't fake)."""
    if GUEST_PROXIES > 0:
        hops = request.access_route
        if len(hops) >= GUEST_PROXIES:
            return hops[-GUEST_PROXIES]
    return request.remote_addr or "?"


def ip_key():
    """The IP as an unreadable hash, so the daily limit never stores anybody's address."""
    return hmac.new(app.secret_key.encode("utf-8"), client_ip().encode("utf-8"), "sha256").hexdigest()[:32]


def clean_guest_name(raw):
    """(name, None) or (None, message). Spaces and symbols are dropped; the length is checked after that."""
    name = re.sub(r"[^A-Za-z0-9_]", "", (raw or "").strip())
    if not GUEST_NAME_MIN <= len(name) <= GUEST_NAME_MAX:
        return None, f"Pick a name of {GUEST_NAME_MIN} to {GUEST_NAME_MAX} letters or numbers."
    if any(word in name.lower() for word in GUEST_RESERVED):
        return None, "Please pick a different name."
    return name, None


def make_guest_user(conn, name):
    """A temporary account: no password ('!' is not a valid hash, like the bot's), is_guest = 1. The username is the
    typed name + '_g' + 2 random characters, so it is unique and always recognisable as a guest."""
    letters = "abcdefghjkmnpqrstuvwxyz23456789"
    for _ in range(30):
        username = name + "_g" + "".join(random.choice(letters) for _ in range(2))
        try:
            conn.execute("INSERT INTO users (username, password_hash, grade, is_guest) VALUES (?, '!', 'class12', 1)",
                         (username,))
            return username
        except sqlite3.IntegrityError:        # that exact name is taken: try other characters
            continue
    return None


def purge_guests(conn):
    """Delete guests (and their links) older than GUEST_KEEP_HOURS. Runs whenever a lobby is made, so nothing
    has to run in the background. Deleting a guest cascades to their answers and reactions."""
    now = time.time()
    cutoff = now - GUEST_KEEP_HOURS * 3600
    for row in conn.execute("SELECT guest FROM guest_links WHERE guest IS NOT NULL AND used_at < ?", (cutoff,)).fetchall():
        conn.execute("DELETE FROM answer_times WHERE username = ?", (row["guest"],))   # no foreign key on that table
        conn.execute("DELETE FROM cheat_flags WHERE username = ?", (row["guest"],))    # (neither on this one)
        conn.execute("DELETE FROM users WHERE username = ? AND is_guest = 1", (row["guest"],))
    conn.execute("DELETE FROM guest_links WHERE created_at < ?", (cutoff,))
    conn.execute("DELETE FROM guest_usage WHERE day < ?", ((datetime.now(IST) - timedelta(days=7)).strftime("%Y-%m-%d"),))


def is_guest_duel(conn, d):
    """True for a duel with a guest in it: it pays nothing and is not recorded in the permanent history."""
    if d["host_id"] is None or d["guest_id"] is None:
        return False
    return conn.execute("SELECT 1 FROM users WHERE is_guest = 1 AND username IN (?, ?) LIMIT 1",
                        (d["host_id"], d["guest_id"])).fetchone() is not None


@app.before_request
def keep_guests_in_their_lane():
    """A guest can only reach the pages in GUEST_ENDPOINTS. check_account (above) has already set g.is_guest."""
    if not g.get("is_guest"):
        return None
    endpoint = request.endpoint
    if endpoint is None or endpoint in GUEST_ENDPOINTS:
        return None
    if request.path.startswith("/api/"):
        return jsonify(error="Create a free account to use this."), 403
    return redirect(url_for("signup"))


def link_and_lobby(conn, token):
    """(guest_links row, its lobby row). Either is None when it doesn't exist (any more)."""
    link = conn.execute("SELECT * FROM guest_links WHERE token = ?", (token,)).fetchone()
    if link is None:
        return None, None
    d = conn.execute("SELECT * FROM lobbies WHERE id = ? AND code = ?", (link["lobby_id"], link["code"])).fetchone()
    return link, d


@app.route("/api/challenge/link", methods=["POST"])
@login_required
def challenge_link():
    """Challenge players page, "Get a challenge link". JSON: subject, syllabus, chapters (list, optional) - the same
    settings as an invite, but no player. Makes the private lobby and the link; returns {url: the waiting page},
    which shows the link to copy / share."""
    data = request.get_json(silent=True) or {}
    subject = data.get("subject")
    syllabus = data.get("syllabus", DEFAULT_SYLLABUS)
    chapters = data.get("chapters") or []
    if (subject not in SUBJECTS or syllabus not in SYLLABI or not isinstance(chapters, list) or len(chapters) > 60
            or any(not isinstance(c, str) or not c or len(c) > 100 for c in chapters)):
        return jsonify(error="Pick a subject and a syllabus."), 400
    chapters = list(dict.fromkeys(chapters))
    me = session["username"]
    now = time.time()
    with db() as conn:
        if in_duel(conn, me):
            return jsonify(error="Finish your current duel first."), 409
        if chapters:                 # only real chapters of this subject / syllabus
            sql, args = "SELECT DISTINCT chapter FROM questions WHERE subject = ? AND image_path NOT LIKE 'formula/%'", [subject]
            if syllabus != "JE":
                sql += " AND grade = ?"
                args.append(int(syllabus))
            real = {r["chapter"] for r in conn.execute(sql, args)}
            chapters = [c for c in chapters if c in real]
            if not chapters:
                return jsonify(error="Those chapters don't exist for this subject and syllabus."), 400
        try:
            code = create_lobby(conn, me, subject, syllabus, public=0, chapters=chapters)
        except NotEnoughQuestions:
            return jsonify(error=f"Not enough {subject} questions for the {syllabus} syllabus yet."), 409
        lobby_id = conn.execute("SELECT id FROM lobbies WHERE code = ?", (code,)).fetchone()["id"]
        token = secrets.token_urlsafe(12)
        conn.execute("INSERT INTO guest_links (token, host, lobby_id, code, created_at, expires_at) "
                     "VALUES (?, ?, ?, ?, ?, ?)", (token, me, lobby_id, code, now, now + GUEST_LINK_MINUTES * 60))
    return jsonify(url=url_for("lobby", code=code))


def guest_form(link, d, status=200, **extra):
    """The /c/<token> page. extra: error, closed (a message instead of the form), limit (browser or network limit
    reached), signed_in (a real account is signed in on this browser)."""
    context = {"host": link["host"] if link is not None else "", "subject": d["subject"] if d is not None else "",
               "syllabus": d["syllabus"] if d is not None else "", "name_min": GUEST_NAME_MIN,
               "name_max": GUEST_NAME_MAX, "per_browser": GUEST_DUELS_PER_BROWSER,
               "signup_url": url_for("signup", ref=link["host"]) if link is not None else url_for("signup")}
    context.update(extra)
    return render_template("guest_name.html", **context), status


@app.route("/c/<token>", methods=["GET", "POST"])
def guest_page(token):
    """Open from a challenge link: asks for a short name, then makes the temporary guest and sends them to wait."""
    me = session.get("username")
    now = time.time()
    with db() as conn:
        link, d = link_and_lobby(conn, token)
        if link is None or d is None:
            return guest_form(link, d, 410, closed="This challenge isn't available any more. Ask your friend for a new link.")
        if me and not g.get("is_guest"):       # a real account is signed in here: never replace it with a guest
            return guest_form(link, d, signed_in=me, own=(me == link["host"]))
        if me and g.get("is_guest") and me == link["guest"]:
            return redirect(url_for("guest_wait", token=token))     # a refresh: carry on waiting
        if link["guest"] is not None or d["guest_id"] is not None or d["status"] != "waiting":
            return guest_form(link, d, 410, closed="Someone has already joined this challenge.")
        if link["expires_at"] <= now:
            return guest_form(link, d, 410, closed=f"This link has expired. Ask {link['host']} for a new one.")
        day = today_ist()
        key = ip_key()
        used = conn.execute("SELECT count FROM guest_usage WHERE ip_hash = ? AND day = ?", (key, day)).fetchone()
        if (session.get("guest_duels", 0) >= GUEST_DUELS_PER_BROWSER
                or (used is not None and used["count"] >= GUEST_DUELS_PER_IP_PER_DAY)):
            return guest_form(link, d, 429, limit=True)
        if request.method == "GET":
            return guest_form(link, d)
        name, error = clean_guest_name(request.form.get("name"))
        if error:
            return guest_form(link, d, 400, error=error, typed=request.form.get("name", "")[:GUEST_NAME_MAX])
        username = make_guest_user(conn, name)
        if username is None:
            return guest_form(link, d, 400, error="Try a different name.")
        # one conditional UPDATE: if two people open the same link together, only one of them gets it
        taken = conn.execute("UPDATE guest_links SET guest = ?, used_at = ? WHERE token = ? AND guest IS NULL "
                             "AND expires_at > ?", (username, now, token, now))
        if taken.rowcount != 1:
            conn.execute("DELETE FROM users WHERE username = ?", (username,))
            return guest_form(link, d, 410, closed="Someone has already joined this challenge.")
        conn.execute("INSERT INTO guest_usage (ip_hash, day, count) VALUES (?, ?, 1) "
                     "ON CONFLICT(ip_hash, day) DO UPDATE SET count = count + 1", (key, day))
    session["username"] = username
    session["grade"] = "class12"
    session["guest_duels"] = session.get("guest_duels", 0) + 1
    return redirect(url_for("guest_wait", token=token))


@app.route("/c/<token>/wait")
@login_required
def guest_wait(token):
    me = session["username"]
    with db() as conn:
        link, d = link_and_lobby(conn, token)
    if link is None or link["guest"] != me:
        return redirect(url_for("guest_page", token=token))
    return render_template("guest_wait.html", host=link["host"], me=me,
                           subject=d["subject"] if d is not None else "",
                           status_url=url_for("guest_status", token=token),
                           signup_url=url_for("signup", ref=link["host"]))


@app.route("/api/guest/<token>/status")
@login_required
def guest_status(token):
    """The waiting guest asks every 2 seconds. {status: waiting | playing | gone | expired, url?}.
    This is also where the guest takes the seat: only while the host is on the waiting page (host_seen fresh), so
    nobody is thrown into a duel against a host whose phone is asleep."""
    me = session["username"]
    now = time.time()
    with db() as conn:
        link, d = link_and_lobby(conn, token)
        if link is None or link["guest"] != me or d is None:
            return no_store(jsonify(status="gone"))
        if d["guest_id"] == me:
            if d["status"] == "finished":
                return no_store(jsonify(status="playing", url=url_for("result", code=d["code"])))
            return no_store(jsonify(status="playing", url=url_for("duel", code=d["code"])))
        if d["status"] != "waiting" or d["guest_id"] is not None:
            return no_store(jsonify(status="gone"))
        if link["expires_at"] <= now:
            return no_store(jsonify(status="expired"))
        if d["host_seen"] is not None and now - d["host_seen"] <= HOST_FRESH_SECONDS:
            if claim_lobby(conn, d["code"], me, d["id"]):
                return no_store(jsonify(status="playing", url=url_for("duel", code=d["code"])))
        return no_store(jsonify(status="waiting", host=link["host"]))


def link_result_page(conn, d, me):
    """The result screen of a link duel, for the host AND the guest: score, who won each question, and a note that
    nothing was paid. The full result page (XP, rating, leagues) has nothing to show for an unranked duel."""
    my_pts, opp_pts = scores(d, me)
    opponent = d["guest_id"] if me == d["host_id"] else d["host_id"]
    row = conn.execute("SELECT is_guest FROM users WHERE username = ?", (me,)).fetchone()
    me_guest = bool(row and row["is_guest"])
    rows, real_no = [], 0
    for i in range(1, min(d["cur_q"], MAX_SLOTS) + 1):
        q = conn.execute("SELECT image_path, correct_option, answer_type, level FROM questions WHERE id = ?", (d[f"q{i}_id"],)).fetchone()
        if q is None:
            continue
        skipped = bool(d[f"sk{i}"])
        w = d[f"w{i}_id"]
        if not skipped:
            real_no += 1
        rows.append({"no": None if skipped else real_no, "image": q["image_path"],
                     "correct": advanced.pretty_key(q["answer_type"], q["correct_option"]), "answer_type": q["answer_type"],
                     "level": q["level"], "skipped": skipped,
                     "who": "Skipped" if skipped else "You" if w == me else "Opponent" if w else "Nobody"})
    if d["winner"] is None:
        headline, outcome = "It's a draw", "draw"
    elif d["winner"] == me:
        headline, outcome = "You won!", "win"
    else:
        headline, outcome = "You lost", "loss"
    note = ""
    if d["finish_reason"] == "forfeit":
        note = ("Your opponent left the duel." if outcome == "win"
                else "You were away too long, so the duel ended." if outcome == "loss" else "Both players left.")
    return render_template("result_link.html", me=me, opponent=opponent or "Opponent", my_pts=my_pts, opp_pts=opp_pts,
                           headline=headline, outcome=outcome, note=note, rows=rows, me_guest=me_guest,
                           signup_url=url_for("signup", ref=d["host_id"]) if me_guest else None)


def pending_invites_payload(conn, me, now):
    """My pending invites that are still alive, newest first. The lobby code is NOT sent: the
    popup only needs the invite id, and Accept hands back the duel's address."""
    for inv in conn.execute("SELECT * FROM duel_invites WHERE to_user = ? AND status = 'pending'",
                            (me,)).fetchall():
        settle_invite(conn, inv, now)          # expired or orphaned ones stop here
    rows = conn.execute(
        """SELECT i.id, i.from_user, i.subject, i.num_questions, i.syllabus, i.chapters, i.expires_at
           FROM duel_invites i JOIN users u ON u.username = i.from_user
           WHERE i.to_user = ? AND i.status = 'pending' AND i.expires_at > ? AND u.banned = 0
           ORDER BY i.id DESC LIMIT ?""", (me, now, INVITE_POLL_MAX)).fetchall()
    out = []
    for r in rows:
        inv = {"id": r["id"], "from": r["from_user"], "subject": r["subject"],
               "syllabus": r["syllabus"],         # the question count is never sent: it is a surprise in every duel
               "seconds_left": max(0, math.ceil(r["expires_at"] - now))}
        chapters = parse_chapters(r["chapters"])
        if chapters is not None:                  # the sender picked chapters: show them (never the count)
            inv["chapters"] = chapters
        out.append(inv)
    # teammate invites for a doubles match ride in the same popup; their id is DOUBLES_ID_BASE + the invite's own id,
    # so Accept / Decline (below) know which table to look at. "doubles": true lets the popup say so.
    for inv in conn.execute("SELECT * FROM doubles_invites WHERE to_user = ? AND status = 'pending'", (me,)).fetchall():
        doubles_settle_invite(conn, inv, now)
    for r in conn.execute(
            """SELECT i.id, i.from_user, i.subject, i.syllabus, i.expires_at
               FROM doubles_invites i JOIN users u ON u.username = i.from_user
               WHERE i.to_user = ? AND i.status = 'pending' AND i.expires_at > ? AND u.banned = 0
               ORDER BY i.id DESC LIMIT ?""", (me, now, INVITE_POLL_MAX)).fetchall():
        out.append({"id": DOUBLES_ID_BASE + r["id"], "from": r["from_user"], "subject": r["subject"],
                    "syllabus": r["syllabus"], "doubles": True,
                    "seconds_left": max(0, math.ceil(r["expires_at"] - now))})
    return {"invites": out[:INVITE_POLL_MAX]}


@app.route("/api/invites")
@login_required
def invites_poll():
    """HTTP fallback for the invite popup (the socket normally pushes this)."""
    now = time.time()
    with db() as conn:
        return no_store(jsonify(pending_invites_payload(conn, session["username"], now)))


@app.route("/api/invites/<int:invite_id>/accept", methods=["POST"])
@login_required
def invite_accept(invite_id):
    """Accept: take the guest seat of the invite's lobby. Answers:
         {"result": "accepted", "url": "/duel/1234"}  go there
         {"result": "gone", "reason": "expired" | "cancelled" | "declined" | "accepted"}
         {"result": "busy"}  you are in another duel (the invite stays)
    Doubles teammate invites (id >= DOUBLES_ID_BASE) are handled by doubles_accept."""
    if not csrf_ok():
        return jsonify(error="bad csrf token"), 400
    if invite_id >= DOUBLES_ID_BASE:
        return doubles_accept(invite_id - DOUBLES_ID_BASE)
    me = session["username"]
    now = time.time()
    with db() as conn:
        inv = conn.execute("SELECT * FROM duel_invites WHERE id = ? AND to_user = ?", (invite_id, me)).fetchone()
        if inv is None:
            return jsonify(error="not found"), 404
        if inv["status"] == "pending" and in_duel(conn, me):
            return jsonify(result="busy")
        # the gate: only ONE request can turn pending into accepted (and only before it expires)
        cur = conn.execute("UPDATE duel_invites SET status = 'accepted', responded_at = ? "
                           "WHERE id = ? AND status = 'pending' AND expires_at > ?", (now, invite_id, now))
        if cur.rowcount != 1:
            return invite_gone(conn, invite_id, now)
        if not claim_lobby(conn, inv["code"], me, lobby_id=inv["lobby_id"]):
            conn.rollback()                         # the host left before we got in: undo 'accepted'
            close_invite(conn, invite_id, "cancelled", now)
            return jsonify(result="gone", reason="cancelled")
        conn.execute("UPDATE users SET invite_declines = 0 WHERE username = ?", (inv["from_user"],))
        # I am in a duel now: my own waiting lobby (and the invite it carries) must not stay open
        conn.execute("DELETE FROM lobbies WHERE host_id = ? AND status = 'waiting'", (me,))
        cancel_invites_from(conn, me)
        return jsonify(result="accepted", url=url_for("duel", code=inv["code"]))


@app.route("/api/invites/<int:invite_id>/decline", methods=["POST"])
@login_required
def invite_decline(invite_id):
    """Decline: the invite and its lobby are closed, and one more decline is counted against
    the sender (INVITE_DECLINE_LIMIT in a row locks them out for INVITE_LOCK_SECONDS)."""
    if not csrf_ok():
        return jsonify(error="bad csrf token"), 400
    if invite_id >= DOUBLES_ID_BASE:
        return doubles_decline(invite_id - DOUBLES_ID_BASE)
    me = session["username"]
    now = time.time()
    with db() as conn:
        inv = conn.execute("SELECT * FROM duel_invites WHERE id = ? AND to_user = ?", (invite_id, me)).fetchone()
        if inv is None:
            return jsonify(error="not found"), 404
        cur = conn.execute("UPDATE duel_invites SET status = 'declined', responded_at = ? "
                           "WHERE id = ? AND status = 'pending' AND expires_at > ?", (now, invite_id, now))
        if cur.rowcount != 1:
            return invite_gone(conn, invite_id, now)
        drop_invite_lobby(conn, inv)
        # one statement, so two declines at the same moment can't skip the lock
        conn.execute(
            """UPDATE users SET
                 invite_locked_until = CASE WHEN invite_declines + 1 >= :limit THEN :until ELSE invite_locked_until END,
                 invite_declines     = CASE WHEN invite_declines + 1 >= :limit THEN 0 ELSE invite_declines + 1 END
               WHERE username = :u""",
            {"limit": INVITE_DECLINE_LIMIT, "until": now + INVITE_LOCK_SECONDS, "u": inv["from_user"]})
        return jsonify(result="declined")


# ---------------------------------------------------------------- solo practice (against the clock)
# One player, one timed run. The SERVER owns the clock: ends_at is fixed when the run
# starts and the browser only shows (ends_at - now), so nothing the browser sends can
# move the deadline. The correct answers never leave the server until the run is over.
# A run that has run out of time is closed the next time anybody looks at it (no
# background job needed).
def int_in_range(value, low, high):
    """True for a real whole number (not true/false) between low and high."""
    return isinstance(value, int) and not isinstance(value, bool) and low <= value <= high


def my_practice(conn, sid):
    """My run with this id. Somebody else's run looks like it doesn't exist."""
    s = conn.execute("SELECT * FROM practice_sessions WHERE id = ? AND username = ?",
                     (sid, session["username"])).fetchone()
    if s is None:
        abort(404)
    return s


def pay_practice_xp(conn, s):
    """Pay a finished solo run: PRACTICE_XP_PER_CORRECT for every correct answer (no win bonus),
    never more than PRACTICE_XP_DAILY_CAP in 24 hours. session_id is UNIQUE in practice_xp, so a
    run is paid once even if the timer and the Finish button close it together. Returns the XP paid."""
    correct = s["correct_count"] or 0
    full = math.ceil(correct * PRACTICE_XP_PER_CORRECT - 1e-9)      # XP always rounds UP
    used = conn.execute("SELECT COALESCE(SUM(xp), 0) FROM practice_xp WHERE username = ? "
                        "AND finished_at > datetime('now', '-24 hours')", (s["username"],)).fetchone()[0]
    paid = max(0, min(full, PRACTICE_XP_DAILY_CAP - used))
    cur = conn.execute("INSERT OR IGNORE INTO practice_xp (session_id, username, xp, xp_full) "
                       "VALUES (?, ?, ?, ?)", (s["id"], s["username"], paid, full))
    if cur.rowcount == 1:
        add_xp(conn, s["username"], paid, league=True)     # league XP, like a bot match
    return paid


def practice_xp_paid(conn, sid):
    """(XP paid, XP the run was worth before the daily cap) for one finished run."""
    r = conn.execute("SELECT xp, xp_full FROM practice_xp WHERE session_id = ?", (sid,)).fetchone()
    return (r["xp"], r["xp_full"]) if r else (0, 0)


def finish_practice(conn, s, reason):
    """Close a run and fill in its result. The UPDATE only touches a run that is still
    'active', so the timer and a button press arriving together are counted once."""
    if s["status"] != "active":
        return s
    t = conn.execute(
        """SELECT COALESCE(SUM(is_correct = 1), 0) AS n_correct,
                  COALESCE(SUM(is_correct = 0), 0) AS n_wrong,
                  COALESCE(SUM(choice IS NULL AND opened = 1), 0) AS n_skipped,
                  COALESCE(SUM(choice IS NULL AND opened = 0), 0) AS n_unopened
           FROM practice_answers WHERE session_id = ?""", (s["id"],)).fetchone()
    score = t["n_correct"] * PRACTICE_MARKS_CORRECT + t["n_wrong"] * PRACTICE_MARKS_WRONG
    conn.execute(
        """UPDATE practice_sessions
           SET status = 'finished', finish_reason = ?, finished_at = ?,
               correct_count = ?, wrong_count = ?, skipped_count = ?, unopened_count = ?, score = ?
           WHERE id = ? AND status = 'active'""",
        (reason, min(time.time(), s["ends_at"]), t["n_correct"], t["n_wrong"],
         t["n_skipped"], t["n_unopened"], score, s["id"]))
    s = conn.execute("SELECT * FROM practice_sessions WHERE id = ?", (s["id"],)).fetchone()
    pay_practice_xp(conn, s)        # (does nothing the second time: the row is already there)
    pay_goal_stages(conn, s["username"], "practice")   # daily goal stages, if this run reached one
    record_activity(conn, s["username"])   # daily streak: finished practice run
    return s


def close_if_over(conn, s):
    """Finish a run whose time is up (the grace seconds let a last answer that was
    already on its way still count)."""
    if s["status"] == "active" and time.time() > s["ends_at"] + PRACTICE_GRACE_SECONDS:
        return finish_practice(conn, s, "time_up")
    return s


def practice_summary(s, xp=None, xp_full=None):
    out = {"session_id": s["id"], "status": s["status"], "finish_reason": s["finish_reason"],
           "subject": s["subject"], "syllabus": s["syllabus"], "chapter": s["chapter"],
           "num_questions": s["num_questions"], "time_limit": s["time_limit"],
           "correct": s["correct_count"], "wrong": s["wrong_count"],
           "skipped": s["skipped_count"], "unopened": s["unopened_count"], "score": s["score"],
           "max_score": s["num_questions"] * PRACTICE_MARKS_CORRECT,
           "seconds_used": (round(s["finished_at"] - s["started_at"])
                            if s["finished_at"] is not None else None)}
    if xp is not None:                       # finished runs only (the result screen and the history)
        out["xp"] = xp
        out["xp_full"] = xp_full if xp_full is not None else xp
        out["xp_cap"] = PRACTICE_XP_DAILY_CAP
    return out


def practice_state(conn, s):
    """Everything the exam screen needs. Never includes a correct answer."""
    now = time.time()
    rows = conn.execute(
        """SELECT pa.position, pa.choice, pa.question_id, q.image_path, q.answer_type, q.level, q.correct_option,
                  EXISTS (SELECT 1 FROM notebook_entries n
                          WHERE n.username = ? AND n.question_id = pa.question_id) AS bookmarked
           FROM practice_answers pa JOIN questions q ON q.id = pa.question_id
           WHERE pa.session_id = ? ORDER BY pa.position""", (s["username"], s["id"])).fetchall()
    return {"session_id": s["id"], "subject": s["subject"], "syllabus": s["syllabus"],
            "chapter": s["chapter"], "num_questions": s["num_questions"],
            "time_limit": s["time_limit"], "ends_at": s["ends_at"],
            # the browser works out its clock offset from server_now (see the clock note above)
            "server_now": now, "seconds_left": max(0.0, s["ends_at"] - now),
            "marks_correct": PRACTICE_MARKS_CORRECT, "marks_wrong": PRACTICE_MARKS_WRONG,
            "questions": [{"position": r["position"], "question_id": r["question_id"],
                           "bookmarked": bool(r["bookmarked"]),
                           "bookmarkable": True,                     # every question type can go in the notebook
                           "answer_type": r["answer_type"],          # single / multiple / numerical (never the answer itself)
                           "level": r["level"],                      # 'main' / 'advanced': the ADV badge
                           "image": url_for("static", filename=r["image_path"]),
                           "choice": r["choice"]} for r in rows]}


def split_evenly(amount, capacity):
    """How many questions to take from each chapter. capacity = {chapter: questions it has}.
    The amount is shared equally (10 over 3 chapters = 4 / 3 / 3, the odd ones go to random
    chapters). A chapter with fewer questions than its share gives all it has and the others
    cover the rest, so the total is still `amount` whenever enough questions exist."""
    take = {c: 0 for c in capacity}
    left = amount
    open_ = [c for c in capacity if capacity[c] > 0]
    while left > 0 and open_:
        share, extra = divmod(left, len(open_))
        random.shuffle(open_)
        given = 0
        for i, c in enumerate(open_):
            n = min(share + (1 if i < extra else 0), capacity[c] - take[c])
            take[c] += n
            given += n
        if given == 0:
            break
        left -= given
        open_ = [c for c in open_ if take[c] < capacity[c]]
    return take


def pick_practice_question_ids(conn, subject, syllabus, chapters, amount, exclude=()):
    """Question ids for one run or duel. Same syllabus rule as before:
    "JE" = any grade, "11" / "12" = only that grade.
    chapters None or empty = every chapter, mixed at random.
    chapters = a list: the amount is split equally between them, and the questions stay
    grouped by chapter, in the order the chapters were chosen (random inside each chapter).

    About 1 question in 3 is Advanced (advanced_count: 3 -> 1, 4 -> 1 or 2, 5 -> 2 or 1 ...). The Advanced
    ones come from the same chapters and count INSIDE `amount`. If there are not enough Advanced
    questions the rest are Main questions of the same chapters (and the other way round, so a
    chapter that only has Advanced questions left still fills the run). Positions are shuffled.
    `exclude` = ids that must not be picked again (the duel's spare question)."""
    base, args = "FROM questions WHERE subject = ? AND image_path NOT LIKE 'formula/%'", [subject]
    if syllabus != "JE":
        base += " AND grade = ?"
        args.append(int(syllabus))
    exclude = [int(x) for x in exclude]
    if exclude:
        base += " AND id NOT IN (" + ",".join("?" * len(exclude)) + ")"
        args = args + exclude

    def draw(extra, extra_args, level, n):
        if n <= 0:
            return []
        rows = conn.execute("SELECT id " + base + extra + " AND level = ? ORDER BY RANDOM() LIMIT ?",
                            args + extra_args + [level, n]).fetchall()
        return [r["id"] for r in rows]

    want_adv = advanced.advanced_count(amount)
    if not chapters:
        adv = draw("", [], "advanced", want_adv)
        main = draw("", [], "main", amount - len(adv))
        if len(adv) + len(main) < amount:                  # not enough Main: top up with more Advanced
            adv += draw(" AND id NOT IN (%s)" % ",".join("?" * len(adv)) if adv else "", list(adv),
                        "advanced", amount - len(adv) - len(main))
        ids = adv + main
        random.shuffle(ids)
        return ids

    marks = ",".join("?" * len(chapters))
    have = {c: {"main": 0, "advanced": 0} for c in chapters}
    for r in conn.execute("SELECT chapter, level, COUNT(*) AS n " + base + " AND chapter IN (" + marks
                          + ") GROUP BY chapter, level", args + list(chapters)).fetchall():
        have[r["chapter"]][r["level"]] = r["n"]
    take = split_evenly(amount, {c: have[c]["main"] + have[c]["advanced"] for c in chapters})
    adv_cap = {c: min(take[c], have[c]["advanced"]) for c in chapters}
    adv_take = split_evenly(min(want_adv, sum(adv_cap.values())), adv_cap)
    ids = []
    for c in chapters:                                      # the order the player chose them in
        n_adv = adv_take[c]
        n_main = take[c] - n_adv
        if n_main > have[c]["main"]:                        # this chapter ran out of Main: Advanced fills in
            n_adv += n_main - have[c]["main"]
            n_main = have[c]["main"]
        part = draw(" AND chapter = ?", [c], "advanced", n_adv) + draw(" AND chapter = ?", [c], "main", n_main)
        random.shuffle(part)
        ids.extend(part)
    return ids


@app.route("/practice")
@login_required
def practice():
    """The practice picker: two cards, Solo practice and Vs. bot. A running solo run is found by
    the page's own JavaScript (/api/practice/current); a running bot duel is found here."""
    with db() as conn:
        code = open_bot_duel(conn, session["username"])
    return render_template("practice.html", username=session["username"],
                           bot_resume_url=url_for("duel", code=code) if code else None)


@app.route("/practice/solo")
@login_required
def practice_solo():
    """Solo practice (setup, exam and result are all drawn by its JavaScript)."""
    with db() as conn:
        goal = goal_info(conn, session["username"])
    return render_template("practice_solo.html", username=session["username"], goal=goal)


@app.route("/practice/bot")
@login_required
def practice_bot():
    """Setup form for a match against the bot. It posts to /duel/bot/start. A match that is
    already running is carried on instead of showing the form again."""
    with db() as conn:
        code = open_bot_duel(conn, session["username"])
    if code:
        return redirect(url_for("duel", code=code))
    return render_template("practice_bot.html", username=session["username"])


@app.route("/notebook")
@login_required
def notebook_page():
    """The Notebook page (in the menu): your notebooks, and the saved questions of the one you open.
    Everything is drawn by static/js/notebook_page.js."""
    return render_template("notebook.html", username=session["username"])


@app.route("/practice/notebook")
@login_required
def practice_notebook():
    """Old address of the notebook page: keep old links and bookmarks working."""
    return redirect(url_for("notebook_page"))


@app.route("/api/nav-tier")
@login_required
def nav_tier_api():
    """The tier line of the page menu; _nav.html calls this to refresh it (Back button, old tab)."""
    with db() as conn:
        return no_store(jsonify(nav_tier_info(conn, session["username"])))


@app.route("/api/goals")
@login_required
def goals_api():
    """Today's goal meters; the home and practice pages call this to refresh theirs."""
    with db() as conn:
        return no_store(jsonify(goal_info(conn, session["username"])))


@app.route("/api/goal-celebration")
@login_required
def goal_celebration_api():
    """The goal stages of today (kind=duel|practice) that were paid but whose reward window was not
    shown yet. Asking marks them as shown, so each stage pops up exactly once. The window shows the XP
    that was just paid and the stats it moved: all-time XP and rank, league place and weekly XP, Elo."""
    kind = request.args.get("kind", "duel")
    if kind not in ("duel", "practice"):
        kind = "duel"
    me = session["username"]
    today = today_ist()
    with db() as conn:
        rows = conn.execute("SELECT id, stage, xp FROM goal_rewards WHERE username = ? AND kind = ? AND day = ? "
                            "AND seen = 0 ORDER BY stage", (me, kind, today)).fetchall()
        if not rows:
            return no_store(jsonify({"show": False}))
        marks = ",".join("?" * len(rows))
        cur = conn.execute(f"UPDATE goal_rewards SET seen = 1 WHERE seen = 0 AND id IN ({marks})",
                           [r["id"] for r in rows])
        if cur.rowcount != len(rows):          # another tab / request showed (some of) them first
            return no_store(jsonify({"show": False}))
        gained = sum(r["xp"] for r in rows)
        stage = max(r["stage"] for r in rows)
        league_tick(conn)
        u = conn.execute("SELECT xp, league, league_xp FROM users WHERE username = ?", (me,)).fetchone()
        xp_now, tier, lxp_now = u["xp"], u["league"], u["league_xp"]
        xp_before, lxp_before = max(0, xp_now - gained), max(0, lxp_now - gained)
        rank_now, rank_before = rank_of(conn, xp_now), rank_of(conn, xp_before)
        lrank_now = conn.execute("SELECT COUNT(*) FROM users WHERE league = ? AND banned = 0 AND is_bot = 0 AND is_guest = 0 "
                                 "AND league_xp > ?", (tier, lxp_now)).fetchone()[0] + 1
        lrank_before = conn.execute("SELECT COUNT(*) FROM users WHERE league = ? AND banned = 0 AND is_bot = 0 AND is_guest = 0 "
                                    "AND league_xp > ? AND username != ?", (tier, lxp_before, me)).fetchone()[0] + 1
        lname = conn.execute("SELECT name FROM leagues WHERE tier = ?", (tier,)).fetchone()
        elo = None
        cards = [c for c in rating_summary(conn, me) if c["ranked"]]
        if cards:
            best = max(cards, key=lambda c: (c["tier"], c["rating"]))
            elo = {"tier": best["tier"], "name": best["tier_name"], "subject": best["subject"].capitalize(),
                   "rating": round(best["rating"]), "delta": 0}
            last = conn.execute("SELECT host, host_elo_before, host_elo_after, guest_elo_before, guest_elo_after "
                                "FROM duels WHERE (host = ? OR guest = ?) AND subject = ? "
                                "AND host_elo_before IS NOT NULL ORDER BY id DESC LIMIT 1",
                                (me, me, best["subject"])).fetchone()
            if last and kind == "duel":
                a, b = ((last["host_elo_before"], last["host_elo_after"]) if last["host"] == me
                        else (last["guest_elo_before"], last["guest_elo_after"]))
                elo["delta"] = round(b - a)
        goal = goal_json(solved_per_day(conn, me, kind, today).get(today, 0),
                         GOAL_DUEL if kind == "duel" else GOAL_PRACTICE, kind)
    return no_store(jsonify({
        "show": True, "kind": kind, "stage": stage, "stages": len(rows), "gained": gained,
        "labels": (["Started", "On a roll", "Goal reached"] if kind == "duel"
                   else ["Warmed up", "Locked in", "Goal reached"]),
        "solved": goal["solved"], "target": goal["target"],
        "xp": {"before": xp_before, "after": xp_now},
        "rank": {"before": rank_before, "after": rank_now},
        "league": {"name": lname["name"] if lname else "League", "tier": tier,
                   "rank_before": lrank_before, "rank_after": lrank_now,
                   "xp_before": lxp_before, "xp_after": lxp_now},
        "elo": elo}))

# Paste this into app.py, for example right after the practice() route.
# The numbers on the page come from the settings at the top of app.py,
# so the rules can never say something different from what the game does.

@app.route("/rules")
@login_required
def rules():
    return render_template(
        "rules.html",
        min_questions=MIN_QUESTIONS, max_questions=MAX_QUESTIONS, max_skips=MAX_SKIPS,
        host_fresh=HOST_FRESH_SECONDS, countdown=COUNTDOWN_SECONDS, reveal=REVEAL_SECONDS,
        away_seconds=AWAY_SECONDS, forfeit=FORFEIT_SECONDS,
        wrong_gives_point=WRONG_ANSWER_GIVES_POINT_TO_OPPONENT,
        xp_win=XP_WIN, xp_draw=XP_DRAW, xp_correct=XP_PER_CORRECT,
        practice_max_questions=PRACTICE_MAX_QUESTIONS,
        practice_min_minutes=PRACTICE_MIN_SECONDS // 60,
        practice_max_minutes=PRACTICE_MAX_SECONDS // 60,
        marks_correct=PRACTICE_MARKS_CORRECT, marks_wrong=PRACTICE_MARKS_WRONG,
        grace=PRACTICE_GRACE_SECONDS, history=PRACTICE_HISTORY,
        repeat_full=XP_REPEAT_FULL, repeat_half=XP_REPEAT_HALF,
        repeat_hours=REPEAT_WINDOW_HOURS, follow_limit=FOLLOW_LIMIT,
        daily_xp=DAILY_XP, league_promote_pct=round(LEAGUE_PROMOTE_SHARE * 100),
        league_demote_pct=round(LEAGUE_DEMOTE_SHARE * 100), league_min_active=LEAGUE_MIN_ACTIVE,
        practice_xp_per_correct=PRACTICE_XP_PER_CORRECT, practice_xp_daily_cap=PRACTICE_XP_DAILY_CAP)

@app.route("/api/practice/chapters")
@login_required
def practice_chapters():
    """Chapters (and how many questions each has) for the setup screen."""
    subject = request.args.get("subject", "")
    syllabus = request.args.get("syllabus", DEFAULT_SYLLABUS)
    if subject not in SUBJECTS or syllabus not in SYLLABI:
        return jsonify(error="bad request"), 400
    sql, args = "SELECT chapter, COUNT(*) AS n FROM questions WHERE subject = ? AND image_path NOT LIKE 'formula/%'", [subject]
    if syllabus != "JE":
        sql += " AND grade = ?"
        args.append(int(syllabus))
    sql += " GROUP BY chapter ORDER BY chapter"
    with db() as conn:
        rows = conn.execute(sql, args).fetchall()
    return jsonify(chapters=[{"chapter": r["chapter"], "count": r["n"]} for r in rows],
                   total=sum(r["n"] for r in rows), max_questions=PRACTICE_MAX_QUESTIONS,
                   min_seconds=PRACTICE_MIN_SECONDS, max_seconds=PRACTICE_MAX_SECONDS)


@app.route("/api/practice/start", methods=["POST"])
@login_required
def practice_start():
    """Start a run. JSON: subject, syllabus, chapters (optional list; the questions are split
    equally between them) or the old single chapter, num_questions, time_limit
    (total seconds). The questions are picked now and never change."""
    data = request.get_json(silent=True) or {}
    subject = data.get("subject")
    syllabus = data.get("syllabus", DEFAULT_SYLLABUS)
    chapters = data.get("chapters")
    if chapters is None and data.get("chapter"):          # old clients send one chapter
        chapters = [data.get("chapter")]
    chapters = chapters or []
    amount, seconds = data.get("num_questions"), data.get("time_limit")
    if (subject not in SUBJECTS or syllabus not in SYLLABI
            or not int_in_range(amount, 1, PRACTICE_MAX_QUESTIONS)
            or not int_in_range(seconds, PRACTICE_MIN_SECONDS, PRACTICE_MAX_SECONDS)
            or not isinstance(chapters, list) or len(chapters) > 60
            or any(not isinstance(c, str) or not c or len(c) > 100 for c in chapters)):
        return jsonify(error="bad request"), 400
    chapters = list(dict.fromkeys(chapters))              # no repeats, keep the order
    chapter = "; ".join(chapters) if chapters else None   # what the run stores and shows
    me = session["username"]

    with db() as conn:
        # one active run per player: a finished-by-time one is closed first
        old = conn.execute("SELECT * FROM practice_sessions WHERE username = ? AND status = 'active'",
                           (me,)).fetchone()
        if old is not None:
            old = close_if_over(conn, old)
            if old["status"] == "active":
                return jsonify(result="active", session_id=old["id"])

        ids = pick_practice_question_ids(conn, subject, syllabus, chapters, amount)
        if len(ids) < amount:                   # fewer than wanted means this is all there is
            return jsonify(result="not_enough", available=len(ids))

        now = time.time()
        try:
            cur = conn.execute(
                """INSERT INTO practice_sessions (username, subject, syllabus, chapter,
                                                  num_questions, time_limit, started_at, ends_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (me, subject, syllabus, chapter, amount, seconds, now, now + seconds))
        except sqlite3.IntegrityError:          # two Start presses at the same instant
            again = conn.execute("SELECT id FROM practice_sessions WHERE username = ? "
                                 "AND status = 'active'", (me,)).fetchone()
            return jsonify(result="active", session_id=again["id"] if again else None)
        sid = cur.lastrowid
        conn.executemany(
            "INSERT INTO practice_answers (session_id, position, question_id) VALUES (?, ?, ?)",
            [(sid, pos, qid) for pos, qid in enumerate(ids, 1)])
    return jsonify(result="started", session_id=sid)


@app.route("/api/practice/current")
@login_required
def practice_current():
    """My active run, if I have one (used on page load, so a refresh resumes the run)."""
    with db() as conn:
        s = conn.execute("SELECT * FROM practice_sessions WHERE username = ? AND status = 'active'",
                         (session["username"],)).fetchone()
        if s is None:
            return jsonify(active=False)
        s = close_if_over(conn, s)
        if s["status"] != "active":             # its time ran out while I was away
            return jsonify(active=False, finished_id=s["id"])
        return jsonify(active=True, **practice_state(conn, s))


@app.route("/api/practice/<int:sid>/answer", methods=["POST"])
@login_required
def practice_answer(sid):
    """Save (or change, or clear) my answer to one question. JSON: position, choice
    ("a" to "d", or null to clear) and optionally time_spent (seconds the question was
    on screen since the last report; for the stats only, never used for the clock).
    The answer is NOT checked for me here: the result comes when the run is over."""
    data = request.get_json(silent=True) or {}
    position, choice = data.get("position"), data.get("choice")
    spent = data.get("time_spent", 0)
    if (not int_in_range(position, 1, PRACTICE_MAX_QUESTIONS)
            or not (choice is None or (isinstance(choice, (str, int, float)) and not isinstance(choice, bool)
                                       and len(str(choice)) <= 24))):
        return jsonify(error="bad request"), 400
    if isinstance(spent, bool) or not isinstance(spent, (int, float)) or not math.isfinite(spent):
        spent = 0

    with db() as conn:
        s = my_practice(conn, sid)
        s = close_if_over(conn, s)
        if s["status"] != "active":
            return jsonify(result="closed")
        row = conn.execute(
            """SELECT pa.id, q.correct_option, q.answer_type
               FROM practice_answers pa JOIN questions q ON q.id = pa.question_id
               WHERE pa.session_id = ? AND pa.position = ?""", (sid, position)).fetchone()
        if row is None:
            return jsonify(error="bad request"), 400
        if choice is not None:
            choice = advanced.clean_choice(row["answer_type"], choice)       # 'b' / 'acd' / '-1.5'
            if choice is None:
                return jsonify(error="bad request"), 400
        if choice is None:                      # clearing the answer
            is_correct, answered_at = None, None
        else:
            is_correct = int(advanced.is_correct(row["answer_type"], row["correct_option"], choice))
            answered_at = time.time()
        conn.execute(
            "UPDATE practice_answers SET choice = ?, is_correct = ?, answered_at = ?, opened = 1, "
            "time_spent = time_spent + ? WHERE id = ?",
            (choice, is_correct, answered_at, max(0.0, min(float(spent), float(s["time_limit"]))),
             row["id"]))
        return jsonify(result="saved")


@app.route("/api/practice/<int:sid>/open", methods=["POST"])
@login_required
def practice_open(sid):
    """Mark a question as opened (it was on screen at least once). Only opened questions that are
    left without an answer count as skipped; a question never opened is not counted at all."""
    data = request.get_json(silent=True) or {}
    position = data.get("position")
    if not int_in_range(position, 1, PRACTICE_MAX_QUESTIONS):
        return jsonify(error="bad request"), 400
    with db() as conn:
        s = my_practice(conn, sid)
        s = close_if_over(conn, s)
        if s["status"] != "active":
            return jsonify(result="closed")
        conn.execute("UPDATE practice_answers SET opened = 1 WHERE session_id = ? AND position = ?",
                     (sid, position))
        return jsonify(result="saved")


@app.route("/api/practice/<int:sid>/finish", methods=["POST"])
@login_required
def practice_finish(sid):
    """End the run: the Finish button, or the browser's timer reaching 0. Pressing it
    again just returns the same result."""
    with db() as conn:
        s = my_practice(conn, sid)
        if s["status"] == "active":
            s = finish_practice(conn, s, "time_up" if time.time() >= s["ends_at"] else "submitted")
        xp, xp_full = practice_xp_paid(conn, sid)
        return jsonify(result="finished", **practice_summary(s, xp=xp, xp_full=xp_full))


@app.route("/api/practice/<int:sid>/result")
@login_required
def practice_result(sid):
    """Score plus a review of every question (with the correct answer). Only once the
    run is over; while it is on, nothing about the answers is given out."""
    with db() as conn:
        s = my_practice(conn, sid)
        s = close_if_over(conn, s)
        if s["status"] == "active":
            return jsonify(result="active")
        rows = conn.execute(
            """SELECT pa.position, pa.choice, pa.is_correct, pa.time_spent, pa.question_id, pa.opened,
                      q.image_path, q.correct_option, q.chapter, q.answer_type, q.level,
                      EXISTS (SELECT 1 FROM notebook_entries n
                              WHERE n.username = ? AND n.question_id = pa.question_id) AS bookmarked
               FROM practice_answers pa JOIN questions q ON q.id = pa.question_id
               WHERE pa.session_id = ? ORDER BY pa.position""", (s["username"], sid)).fetchall()
        review = [{"position": r["position"], "question_id": r["question_id"],
                   "bookmarked": bool(r["bookmarked"]),
                   "image": url_for("static", filename=r["image_path"]),
                   "chapter": r["chapter"], "your_choice": r["choice"],
                   "correct": r["correct_option"],
                   "answer_type": r["answer_type"], "level": r["level"],
                   "bookmarkable": True,
                   "marks": review_marks(r["answer_type"], r["correct_option"], r["choice"]),
                   "correct_text": advanced.pretty_key(r["answer_type"], r["correct_option"]),    # "B", "A, C", "1.70 to 1.75"
                   "your_text": advanced.pretty_choice(r["answer_type"], r["choice"]),
                   "status": (("skipped" if r["opened"] else "unopened") if r["choice"] is None
                              else "correct" if r["is_correct"] else "wrong"),
                   "time_spent": round(r["time_spent"], 1)} for r in rows]
        xp, xp_full = practice_xp_paid(conn, sid)
        return jsonify(result="finished", review=review,
                       **practice_summary(s, xp=xp, xp_full=xp_full))


@app.route("/api/practice/history")
@login_required
def practice_history():
    """My last finished runs, newest first."""
    with db() as conn:
        rows = conn.execute(
            """SELECT ps.*, COALESCE(px.xp, 0) AS xp, COALESCE(px.xp_full, 0) AS xp_full
               FROM practice_sessions ps LEFT JOIN practice_xp px ON px.session_id = ps.id
               WHERE ps.username = ? AND ps.status = 'finished'
                 AND ps.id > COALESCE((SELECT c.session_id FROM practice_history_cleared c
                                    WHERE c.username = ps.username), 0)
               ORDER BY ps.id DESC LIMIT ?""", (session["username"], PRACTICE_HISTORY)).fetchall()
    return jsonify(runs=[dict(practice_summary(r, xp=r["xp"], xp_full=r["xp_full"]),
                              date=r["created_at"][:10]) for r in rows])


@app.route("/api/duels/history/clear", methods=["POST"])
@login_required
def duel_history_clear():
    """The profile's "Clear all" button on recent duels: hides every duel of mine from my list.
    The duels stay in the database, so the stats, charts, calendar, XP and Elo are not touched."""
    if not csrf_ok():
        return jsonify(error="bad csrf token"), 400
    me = session["username"]
    with db() as conn:
        last = conn.execute("SELECT MAX(id) FROM duels WHERE host = ? OR guest = ?", (me, me)).fetchone()[0]
        if last is not None:
            conn.execute("INSERT INTO duel_history_cleared (username, duel_id) VALUES (?, ?) "
                         "ON CONFLICT(username) DO UPDATE SET duel_id = excluded.duel_id", (me, last))
    return jsonify(cleared=True)


@app.route("/api/practice/history/clear", methods=["POST"])
@login_required
def practice_history_clear():
    """The profile's "Clear all" button: hides every finished run from my recent-runs list.
    The runs stay in the database, so the stats, charts, calendar and XP are not touched."""
    if not csrf_ok():
        return jsonify(error="bad csrf token"), 400
    me = session["username"]
    with db() as conn:
        last = conn.execute("SELECT MAX(id) FROM practice_sessions WHERE username = ? AND status = 'finished'",
                            (me,)).fetchone()[0]
        if last is not None:
            conn.execute("INSERT INTO practice_history_cleared (username, session_id) VALUES (?, ?) "
                         "ON CONFLICT(username) DO UPDATE SET session_id = excluded.session_id", (me, last))
    return jsonify(cleared=True)


# ---------------------------------------------------------------- mistakes notebook
# One entry = one question saved by one player (table notebook_entries). Rules that keep it
# from being a way to read the answers early:
#  * a question can only be SAVED if the player has already met it (a duel slot that was
#    shown, a solo run of theirs, or a daily question they have answered), so nobody can
#    save question ids at random to collect answers;
#  * the answer is never given for a question that is IN PLAY for the player right now
#    (an active solo run, a waiting/playing duel, today's daily question not yet answered):
#    otherwise they could bookmark it, open the notebook in a second tab and read the answer.
#  * the server marks the answer right or wrong (the browser only sends its choice).
def is_bookmarked(conn, username, question_id):
    return conn.execute("SELECT 1 FROM notebook_entries WHERE username = ? AND question_id = ?",
                        (username, question_id)).fetchone() is not None


def is_question_reported(conn, username, question_id):
    """Has this player already flagged this question? (the red flag stays red after a reload)"""
    return conn.execute("SELECT 1 FROM question_reports WHERE username = ? AND question_id = ?",
                        (username, question_id)).fetchone() is not None


def seen_sources(conn, me, qid):
    """Where this player has already met the question, as notebook sources. Empty = never,
    which also covers a question id that does not exist."""
    found = []
    now = time.time()
    lobbies = conn.execute(
        "SELECT * FROM lobbies WHERE (host_id = ? OR guest_id = ?) AND status != 'waiting' "
        f"AND ? IN ({QUESTION_COLS})", (me, me, qid)).fetchall()
    for d in lobbies:
        for i in range(1, MAX_SLOTS + 1):
            if d[f"q{i}_id"] != qid or i > d["cur_q"]:       # slots after cur_q were never shown
                continue
            if i == d["cur_q"] and d["status"] == "playing" and now < (d["q_started"] or 0):
                continue                                      # still in the countdown: not shown yet
            found.append("bot" if BOT_USERNAME in (d["host_id"], d["guest_id"]) else "duel")
            break
    if conn.execute("SELECT 1 FROM practice_answers pa JOIN practice_sessions ps ON ps.id = pa.session_id "
                    "WHERE ps.username = ? AND pa.question_id = ? LIMIT 1", (me, qid)).fetchone():
        found.append("solo")
    if conn.execute("SELECT 1 FROM daily_attempts a JOIN daily_challenges c ON c.day = a.day "
                    "WHERE a.username = ? AND c.question_id = ? LIMIT 1", (me, qid)).fetchone():
        found.append("daily")
    return found


def live_question_ids(conn, me):
    """Question ids that are in play for this player right now (their answers stay hidden)."""
    live = set()
    now = time.time()
    for r in conn.execute(
            "SELECT pa.question_id FROM practice_answers pa JOIN practice_sessions ps ON ps.id = pa.session_id "
            "WHERE ps.username = ? AND ps.status = 'active' AND ps.ends_at + ? > ?",
            (me, PRACTICE_GRACE_SECONDS, now)):
        live.add(r["question_id"])
    for d in conn.execute(f"SELECT {QUESTION_COLS} FROM lobbies "
                          "WHERE (host_id = ? OR guest_id = ?) AND status IN ('waiting', 'playing')",
                          (me, me)):
        live.update(q for q in tuple(d) if q is not None)
    r = conn.execute("SELECT c.question_id FROM daily_challenges c WHERE c.day = ? AND NOT EXISTS "
                     "(SELECT 1 FROM daily_attempts a WHERE a.day = c.day AND a.username = ?)",
                     (today_ist(), me)).fetchone()
    if r is not None:
        live.add(r["question_id"])
    return live


def my_entry(conn, entry_id):
    """My notebook entry with this id. Somebody else's entry looks like it doesn't exist."""
    e = conn.execute("SELECT * FROM notebook_entries WHERE id = ? AND username = ?",
                     (entry_id, session["username"])).fetchone()
    if e is None:
        abort(404)
    return e


def ensure_notebooks(conn, me):
    """Make sure the player has a first notebook, move any old loose entries into it, return its id."""
    first = conn.execute("SELECT id FROM notebooks WHERE username = ? ORDER BY id LIMIT 1", (me,)).fetchone()
    if first is None:
        cur = conn.execute("INSERT INTO notebooks (username, name) VALUES (?, ?)", (me, DEFAULT_NOTEBOOK_NAME))
        first_id = cur.lastrowid
    else:
        first_id = first["id"]
    conn.execute("UPDATE notebook_entries SET notebook_id = ? WHERE username = ? AND notebook_id IS NULL",
                 (first_id, me))
    return first_id


def notebooks_json(conn, me):
    ensure_notebooks(conn, me)
    return [{"id": r["id"], "name": r["name"], "count": r["n"]} for r in conn.execute(
        "SELECT b.id, b.name, COUNT(e.id) AS n FROM notebooks b "
        "LEFT JOIN notebook_entries e ON e.notebook_id = b.id "
        "WHERE b.username = ? GROUP BY b.id ORDER BY b.id", (me,))]


def notebook_entry_json(conn, me, qid):
    """What the bookmark panel needs about one saved question (never the answer)."""
    r = conn.execute(
        "SELECT n.id, n.question_id, n.notebook_id, n.source, n.note, n.status, n.correct_streak "
        "FROM notebook_entries n WHERE n.username = ? AND n.question_id = ?", (me, qid)).fetchone()
    if r is None:
        return None
    return {"id": r["id"], "question_id": r["question_id"], "notebook_id": r["notebook_id"],
            "source": r["source"], "note": r["note"], "status": r["status"],
            "correct_streak": r["correct_streak"],
            "master_streak": NOTEBOOK_MASTER_STREAK, "note_max": NOTEBOOK_NOTE_MAX}


@app.route("/api/notebook/question/<int:qid>")
@login_required
def notebook_by_question(qid):
    """Everything the bookmark panel needs for one question: its subject / chapter / grade (read
    from the question itself, so the player never types them), the saved entry (or null) and the
    player's notebooks. Only for a question the player has met (or already saved)."""
    me = session["username"]
    with db() as conn:
        e = notebook_entry_json(conn, me, qid)
        if e is None and not seen_sources(conn, me, qid):
            return jsonify(error="not found"), 404
        q = conn.execute("SELECT subject, chapter, grade FROM questions WHERE id = ?", (qid,)).fetchone()
        books = notebooks_json(conn, me)
        if e is not None and e["notebook_id"] is None:
            e = notebook_entry_json(conn, me, qid)
    return no_store(jsonify(entry=e, notebooks=books, name_max=NOTEBOOK_NAME_MAX, note_max=NOTEBOOK_NOTE_MAX,
                            question={"subject": q["subject"], "chapter": q["chapter"], "grade": q["grade"]}))


@app.route("/api/notebooks", methods=["GET", "POST"])
@login_required
def notebooks_create():
    """GET: the player's notebooks with how many questions each holds (the Notebook page).
    POST: make a new named notebook. JSON: name."""
    if request.method == "GET":
        with db() as conn:
            books = notebooks_json(conn, session["username"])
        return no_store(jsonify(notebooks=books, name_max=NOTEBOOK_NAME_MAX, note_max=NOTEBOOK_NOTE_MAX))
    data = request.get_json(silent=True) or {}
    name = data.get("name")
    name = " ".join(name.split()) if isinstance(name, str) else ""
    if not name or len(name) > NOTEBOOK_NAME_MAX:
        return jsonify(error="bad name", limit=NOTEBOOK_NAME_MAX), 400
    me = session["username"]
    with db() as conn:
        ensure_notebooks(conn, me)
        have = conn.execute("SELECT name FROM notebooks WHERE username = ?", (me,)).fetchall()
        if len(have) >= NOTEBOOK_MAX_NOTEBOOKS:
            return jsonify(error="full", limit=NOTEBOOK_MAX_NOTEBOOKS), 409
        if any(r["name"].lower() == name.lower() for r in have):
            return jsonify(error="exists"), 409
        cur = conn.execute("INSERT INTO notebooks (username, name) VALUES (?, ?)", (me, name))
    return jsonify(notebook={"id": cur.lastrowid, "name": name, "count": 0}), 201


@app.route("/api/notebook/<int:entry_id>/status", methods=["POST"])
@login_required
def notebook_status(entry_id):
    """Set an entry to 'active' (to practice) or 'mastered' by hand. JSON: status."""
    status = (request.get_json(silent=True) or {}).get("status")
    if status not in ("active", "mastered"):
        return jsonify(error="bad request"), 400
    with db() as conn:
        my_entry(conn, entry_id)
        if status == "mastered":
            conn.execute("UPDATE notebook_entries SET status = 'mastered', correct_streak = ?, "
                         "mastered_at = COALESCE(mastered_at, CURRENT_TIMESTAMP) WHERE id = ?",
                         (NOTEBOOK_MASTER_STREAK, entry_id))
        else:
            conn.execute("UPDATE notebook_entries SET status = 'active', mastered_at = NULL, "
                         "correct_streak = 0 WHERE id = ?", (entry_id,))
    return jsonify(result="ok", status=status, correct_streak=NOTEBOOK_MASTER_STREAK if status == "mastered" else 0)


@app.route("/api/notebook/toggle", methods=["POST"])
@login_required
def notebook_toggle():
    """The bookmark icon. JSON: question_id, optional saved (true = make sure it is saved,
    false = make sure it is not; leave it out to flip), optional source (a hint, used only if
    the player really met the question there). Saving twice or removing twice is harmless."""
    data = request.get_json(silent=True) or {}
    qid, want, source = data.get("question_id"), data.get("saved"), data.get("source")
    book = data.get("notebook_id")
    if (not int_in_range(qid, 1, 2**31 - 1) or not (want is None or isinstance(want, bool))
            or not (source is None or source in NOTEBOOK_SOURCES)
            or not (book is None or int_in_range(book, 1, 2**31 - 1))):
        return jsonify(error="bad request"), 400
    me = session["username"]
    with db() as conn:
        first_book = ensure_notebooks(conn, me)
        if book is None:
            book = first_book
        elif conn.execute("SELECT 1 FROM notebooks WHERE id = ? AND username = ?", (book, me)).fetchone() is None:
            return jsonify(error="not found"), 404
        row = conn.execute("SELECT id FROM notebook_entries WHERE username = ? AND question_id = ?",
                           (me, qid)).fetchone()
        if want is None:
            want = row is None
        if not want:
            if row is not None:
                conn.execute("DELETE FROM notebook_entries WHERE id = ?", (row["id"],))
            return jsonify(result="removed", saved=False)
        if row is not None:                      # already saved: this just moves it to that notebook
            if data.get("notebook_id") is not None:
                conn.execute("UPDATE notebook_entries SET notebook_id = ? WHERE id = ?", (book, row["id"]))
            return jsonify(result="saved", saved=True, entry=notebook_entry_json(conn, me, qid))
        qrow = conn.execute("SELECT 1 FROM questions WHERE id = ?", (qid,)).fetchone()
        if qrow is None:
            return jsonify(error="not found"), 404           # every answer type (single, multiple, numerical) can be saved
        sources = seen_sources(conn, me, qid)
        if not sources:
            return jsonify(error="not found"), 404
        total = conn.execute("SELECT COUNT(*) FROM notebook_entries WHERE username = ?",
                             (me,)).fetchone()[0]
        if total >= NOTEBOOK_MAX_ENTRIES:
            return jsonify(result="full", saved=False, limit=NOTEBOOK_MAX_ENTRIES), 409
        try:
            conn.execute("INSERT INTO notebook_entries (username, question_id, source, notebook_id) VALUES (?, ?, ?, ?)",
                         (me, qid, source if source in sources else sources[0], book))
        except sqlite3.IntegrityError:           # two taps / two tabs at the same instant: it is saved
            pass
        return jsonify(result="saved", saved=True, entry=notebook_entry_json(conn, me, qid))


@app.route("/api/questions/<int:qid>/report", methods=["POST"])
@login_required
def question_report(qid):
    """The red flag on the result page. Records that this player thinks the question (usually
    its answer key) is wrong. One report per player per question: a second tap is harmless.
    No CSRF token, like the other player actions (notebook, practice, daily)."""
    me = session["username"]
    with db() as conn:
        if conn.execute("SELECT 1 FROM questions WHERE id = ?", (qid,)).fetchone() is None:
            return jsonify(error="not found"), 404
        if not seen_sources(conn, me, qid):
            return jsonify(error="not seen"), 404      # can only flag a question they actually met
        conn.execute("INSERT OR IGNORE INTO question_reports (question_id, username) VALUES (?, ?)",
                     (qid, me))
    return jsonify(result="reported", reported=True)


@app.route("/api/notebook")
@login_required
def notebook_list():
    """My notebook, newest first. Query: subject, chapter, status (active | mastered | all,
    default active). Never includes a correct answer. locked = in play right now: the
    practice page must skip it (its answer is not given out yet)."""
    subject = request.args.get("subject") or None
    chapter = request.args.get("chapter") or None
    status = request.args.get("status", "active")
    book = request.args.get("notebook") or None
    if book is not None:
        # a query value is text: turn it into a number first (int_in_range only accepts real numbers)
        book = int(book) if book.isdigit() and len(book) < 12 else 0
        if not int_in_range(book, 1, 2**31 - 1):
            return jsonify(error="bad request"), 400
    if ((subject is not None and subject not in SUBJECTS) or status not in ("active", "mastered", "all")
            or (chapter is not None and len(chapter) > 100)):
        return jsonify(error="bad request"), 400
    me = session["username"]
    where, args = ["n.username = ?"], [me]
    if status != "all":
        where.append("n.status = ?")
        args.append(status)
    if subject:
        where.append("q.subject = ?")
        args.append(subject)
    if book is not None:
        where.append("n.notebook_id = ?")
        args.append(int(book))
    base = ("FROM notebook_entries n JOIN questions q ON q.id = n.question_id WHERE "
            + " AND ".join(where))
    with db() as conn:
        books = notebooks_json(conn, me)         # also moves old loose entries into the first notebook
        counts = {"active": 0, "mastered": 0}
        for r in conn.execute("SELECT status, COUNT(*) AS n FROM notebook_entries WHERE username = ? "
                              "GROUP BY status", (me,)):
            counts[r["status"]] = r["n"]
        # the chapter filter's choices: same status and subject, but every chapter
        chapters = conn.execute("SELECT q.subject, q.chapter, COUNT(*) AS n " + base
                                + " GROUP BY q.subject, q.chapter ORDER BY q.subject, q.chapter",
                                args).fetchall()
        rows_sql = ("SELECT n.id, n.question_id, n.notebook_id, n.source, n.note, n.status, n.correct_streak, "
                    "n.times_practiced, n.last_practiced_at, n.mastered_at, n.created_at, "
                    "q.image_path, q.subject, q.chapter, q.grade, q.level, q.answer_type " + base)
        rows_args = list(args)
        if chapter:
            rows_sql += " AND q.chapter = ?"
            rows_args.append(chapter)
        rows = conn.execute(rows_sql + " ORDER BY n.id DESC", rows_args).fetchall()
        live = live_question_ids(conn, me)
    return no_store(jsonify(
        counts=counts, notebooks=books, master_streak=NOTEBOOK_MASTER_STREAK, limit=NOTEBOOK_MAX_ENTRIES,
        note_max=NOTEBOOK_NOTE_MAX,
        chapters=[{"subject": r["subject"], "chapter": r["chapter"], "count": r["n"]} for r in chapters],
        entries=[{"id": r["id"], "question_id": r["question_id"], "notebook_id": r["notebook_id"],
                  "image": url_for("static", filename=r["image_path"]), "level": r["level"],
                  "answer_type": r["answer_type"],
                  "subject": r["subject"], "chapter": r["chapter"], "grade": r["grade"],
                  "source": r["source"], "note": r["note"], "status": r["status"],
                  "correct_streak": r["correct_streak"], "times_practiced": r["times_practiced"],
                  "last_practiced_at": r["last_practiced_at"], "mastered_at": r["mastered_at"],
                  "created_at": r["created_at"], "locked": r["question_id"] in live}
                 for r in rows]))


@app.route("/api/notebook/<int:entry_id>/result", methods=["POST"])
@login_required
def notebook_result(entry_id):
    """One practice attempt. JSON: choice ("b", "acd" or "-1.5", depending on the question type). The
    SERVER checks it. Right: the streak goes up by 1 (at NOTEBOOK_MASTER_STREAK the entry becomes
    mastered). Wrong: the streak goes back to 0, and a mastered entry becomes active again. No XP."""
    data = request.get_json(silent=True) or {}
    raw_choice = data.get("choice")
    with db() as conn:
        e = my_entry(conn, entry_id)
        if e["question_id"] in live_question_ids(conn, session["username"]):
            return jsonify(result="locked"), 409     # in play right now: no answer yet
        q = conn.execute("SELECT correct_option, answer_type, level FROM questions WHERE id = ?",
                         (e["question_id"],)).fetchone()
        choice = advanced.clean_choice(q["answer_type"], raw_choice if isinstance(raw_choice, str) else None)
        if choice is None:
            return jsonify(error="bad request"), 400
        marks = review_marks(q["answer_type"], q["correct_option"], choice)
        is_correct = marks["ok"]
        if is_correct:
            conn.execute(
                """UPDATE notebook_entries
                   SET times_practiced = times_practiced + 1, last_practiced_at = CURRENT_TIMESTAMP,
                       correct_streak = correct_streak + 1,
                       status = CASE WHEN status = 'mastered' OR correct_streak + 1 >= ?
                                     THEN 'mastered' ELSE 'active' END,
                       mastered_at = CASE WHEN status = 'mastered' THEN mastered_at
                                          WHEN correct_streak + 1 >= ? THEN CURRENT_TIMESTAMP END
                   WHERE id = ?""", (NOTEBOOK_MASTER_STREAK, NOTEBOOK_MASTER_STREAK, entry_id))
        else:
            conn.execute(
                """UPDATE notebook_entries
                   SET times_practiced = times_practiced + 1, last_practiced_at = CURRENT_TIMESTAMP,
                       correct_streak = 0, status = 'active', mastered_at = NULL
                   WHERE id = ?""", (entry_id,))
        new = conn.execute("SELECT status, correct_streak, times_practiced FROM notebook_entries "
                           "WHERE id = ?", (entry_id,)).fetchone()
    return jsonify(result="correct" if is_correct else "wrong", correct_option=q["correct_option"],
                   correct_text=marks["correct_text"], correct_letters=marks["correct_letters"],
                   streak=new["correct_streak"], status=new["status"],
                   times_practiced=new["times_practiced"], master_streak=NOTEBOOK_MASTER_STREAK,
                   just_mastered=e["status"] == "active" and new["status"] == "mastered")


@app.route("/api/notebook/<int:entry_id>/note", methods=["POST"])
@login_required
def notebook_note(entry_id):
    """Set or clear the one-line note. JSON: note (text, or null / empty to clear it)."""
    data = request.get_json(silent=True) or {}
    note = data.get("note")
    if note is not None and not isinstance(note, str):
        return jsonify(error="bad request"), 400
    note = (note or "").strip() or None
    if note is not None and len(note) > NOTEBOOK_NOTE_MAX:
        return jsonify(error="note too long", limit=NOTEBOOK_NOTE_MAX), 400
    with db() as conn:
        my_entry(conn, entry_id)
        conn.execute("UPDATE notebook_entries SET note = ? WHERE id = ?", (note, entry_id))
    return jsonify(result="saved", note=note)


@app.route("/api/notebook/<int:entry_id>/reactivate", methods=["POST"])
@login_required
def notebook_reactivate(entry_id):
    """Move a mastered entry back to the active list (streak starts again from 0)."""
    with db() as conn:
        my_entry(conn, entry_id)
        conn.execute("UPDATE notebook_entries SET status = 'active', mastered_at = NULL, correct_streak = 0 "
                     "WHERE id = ? AND status = 'mastered'", (entry_id,))
    return jsonify(result="active")


# ---------------------------------------------------------------- daily challenge
# One question per day, the same for everybody, picked the first time anybody asks for it
# and then fixed in daily_challenges. One attempt per player per day: schema.sql has
# UNIQUE (day, username), so a double click, a second tab or retrying with another
# option can never pay the XP twice. The server decides if the answer is right, and the
# correct option is not sent to the browser until the player has answered.
def today_ist():
    """Today's date in India time, like '2026-11-12'."""
    return datetime.now(IST).strftime("%Y-%m-%d")


def yesterday_ist():
    """Yesterday's date in India time, like '2026-11-11'."""
    return (datetime.now(IST) - timedelta(days=1)).strftime("%Y-%m-%d")


def record_activity(conn, username):
    """
    Record that `username` completed a counted activity today (IST).
    Called once per finished duel / practice run / bot match.
    Updates current_streak, longest_streak, last_active_date atomically.
    """
    today = today_ist()
    yesterday = yesterday_ist()

    # Single atomic UPDATE: compare last_active_date and adjust streak in one statement.
    # We use a CASE expression so two sessions ending at the same moment can't double-count.
    conn.execute("""
        UPDATE users
        SET current_streak = CASE
                WHEN last_active_date = ? THEN current_streak        -- already active today: no change
                WHEN last_active_date = ? THEN current_streak + 1    -- consecutive day: increment
                ELSE 1                                               -- first day or gap: reset to 1
            END,
            longest_streak = CASE
                WHEN last_active_date = ? THEN longest_streak
                WHEN last_active_date = ? THEN MAX(longest_streak, current_streak + 1)
                ELSE MAX(longest_streak, 1)
            END,
            last_active_date = ?
        WHERE username = ?
    """, (today, yesterday, today, yesterday, today, username))
    # the day itself, for the week calendar and the squad check
    conn.execute("INSERT OR IGNORE INTO activity_days (username, day) VALUES (?, ?)", (username, today))
    squad_check(conn, username)


def backfill_activity_days(conn):
    """Runs once, when activity_days is still empty: marks the days of every streak that is still alive
    (counting back from last_active_date), so the week calendar isn't blank for existing players."""
    if conn.execute("SELECT 1 FROM activity_days LIMIT 1").fetchone() is not None:
        return
    today = datetime.now(IST).date()
    for r in conn.execute("SELECT username, current_streak, last_active_date FROM users "
                          "WHERE current_streak > 0 AND last_active_date IS NOT NULL").fetchall():
        try:
            last = date.fromisoformat(r["last_active_date"])
        except ValueError:
            continue
        if last < today - timedelta(days=1):
            continue                                   # that streak had already ended
        for i in range(min(r["current_streak"], 60)):
            conn.execute("INSERT OR IGNORE INTO activity_days (username, day) VALUES (?, ?)",
                         (r["username"], (last - timedelta(days=i)).isoformat()))


def get_streak(conn, username):
    """
    Return (current_streak, longest_streak, active_today) for display.
    Lazy reset: if last_active_date is older than yesterday, the streak shows as 0
    even though the stored value hasn't been cleared yet.
    """
    row = conn.execute(
        "SELECT current_streak, longest_streak, last_active_date FROM users WHERE username = ?",
        (username,)).fetchone()
    if row is None:
        return 0, 0, False
    current, longest, last_date = row["current_streak"], row["longest_streak"], row["last_active_date"]
    today = today_ist()
    yesterday = yesterday_ist()
    active_today = (last_date == today)
    # Lazy reset for display only
    if last_date is not None and last_date < yesterday:
        current = 0
    return current, longest, active_today


# ---------------------------------------------------------------- squad streak
# The popup behind the flame in the top bar: your own streak with this week's calendar, and under it
# the squad: a small group (SQUAD_MAX_MEMBERS) with one shared streak. Rules:
#  * one squad per player; everybody in it can invite friends while there is room;
#  * an invite is a popup with Join / Decline, and stops counting after SQUAD_INVITE_SECONDS;
#  * a squad day is complete when the members who joined BEFORE today have all been active today
#    (SQUAD_DAILY_REQUIRED_FRACTION of them, if you lower it). That day then adds 1 to the squad streak;
#  * a whole missed day sets it back to zero (shown lazily, like the personal streak).
# Every state change below is ONE conditional statement, so a double click or two tabs can't do it twice.
SQUAD_NAME_RE = re.compile(r"[\w .'&!\-]{2,%d}" % SQUAD_NAME_MAX)
SHORT_DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def week_dates_ist():
    """The 7 dates (Monday to Sunday) of the current week in India time, like '2026-11-23'."""
    today = datetime.now(IST).date()
    monday = today - timedelta(days=today.weekday())
    return [(monday + timedelta(days=i)).isoformat() for i in range(7)]


def squad_of(conn, username):
    return conn.execute("SELECT s.* FROM squads s JOIN squad_members m ON m.squad_id = s.id "
                        "WHERE m.username = ?", (username,)).fetchone()


def squad_streak_now(row):
    """The streak to SHOW: 0 once a whole day was missed (same lazy reset as get_streak)."""
    last = row["last_complete_date"]
    if last is None or last < yesterday_ist():
        return 0
    return row["current_streak"]


def notify_squad_later(squad_id, event="update", extra=()):
    """Tell every member's open pages that the squad changed. It waits a second first, so the request
    that caused the change has been saved by the time the pages ask for the new state."""
    def job():
        socketio.sleep(1)
        try:
            with db() as conn:
                names = [r["username"] for r in conn.execute(
                    "SELECT username FROM squad_members WHERE squad_id = ?", (squad_id,))]
        except Exception:
            app.logger.exception("squad notify failed")
            return
        for name in set(names) | set(extra):
            socketio.emit("squad_update", {"event": event}, to="user-" + name)
    socketio.start_background_task(job)


def squad_check(conn, username):
    """Called by record_activity once `username` has been active today. When every member the squad needs
    today has been active, the squad streak goes up by one (once per day, whoever finishes last)."""
    row = conn.execute("SELECT squad_id FROM squad_members WHERE username = ?", (username,)).fetchone()
    if row is None:
        return
    sid, today, yesterday = row["squad_id"], today_ist(), yesterday_ist()
    required = conn.execute("SELECT COUNT(*) FROM squad_members WHERE squad_id = ? AND joined_date < ?",
                            (sid, today)).fetchone()[0]
    if required < SQUAD_MIN_MEMBERS_TO_COUNT:
        return
    done = conn.execute(
        "SELECT COUNT(*) FROM squad_members m JOIN activity_days a ON a.username = m.username AND a.day = ? "
        "WHERE m.squad_id = ? AND m.joined_date < ?", (today, sid, today)).fetchone()[0]
    if done < math.ceil(required * SQUAD_DAILY_REQUIRED_FRACTION - 1e-9):
        return
    cur = conn.execute("""
        UPDATE squads SET
          current_streak = CASE WHEN last_complete_date = :y THEN current_streak + 1 ELSE 1 END,
          longest_streak = MAX(longest_streak, CASE WHEN last_complete_date = :y THEN current_streak + 1 ELSE 1 END),
          last_complete_date = :t
        WHERE id = :id AND (last_complete_date IS NULL OR last_complete_date != :t)""",
        {"y": yesterday, "t": today, "id": sid})
    if cur.rowcount == 1:
        notify_squad_later(sid, "streak_up")


def squad_payload(conn, me):
    """Everything the streak popup draws, in one answer."""
    today = today_ist()
    current, longest, active_today = get_streak(conn, me)
    days = week_dates_ist()
    active = {r["day"] for r in conn.execute(
        "SELECT day FROM activity_days WHERE username = ? AND day >= ? AND day <= ?", (me, days[0], days[-1]))}
    out = {
        "me": {"current": current, "longest": longest, "active_today": active_today,
               "week": [{"label": SHORT_DAYS[i], "date": d, "active": d in active,
                         "today": d == today, "future": d > today} for i, d in enumerate(days)]},
        "max_members": SQUAD_MAX_MEMBERS, "name_max": SQUAD_NAME_MAX,
        "seconds_left": seconds_until_reset(), "squad": None,
    }
    sq = squad_of(conn, me)
    if sq is None:
        return out
    members = conn.execute(
        "SELECT m.username, m.joined_date, "
        "  EXISTS(SELECT 1 FROM activity_days a WHERE a.username = m.username AND a.day = ?) AS done "
        "FROM squad_members m WHERE m.squad_id = ? ORDER BY (m.username = ?) DESC, m.joined_date, m.username",
        (today, sq["id"], me)).fetchall()
    pending = conn.execute(
        "SELECT to_user FROM squad_invites WHERE squad_id = ? AND status = 'pending' AND created_at > ? "
        "ORDER BY id", (sq["id"], time.time() - SQUAD_INVITE_SECONDS)).fetchall()
    out["squad"] = {
        "id": sq["id"], "name": sq["name"],
        "streak": squad_streak_now(sq), "longest": sq["longest_streak"],
        "complete_today": sq["last_complete_date"] == today,
        "members": [{"username": r["username"], "avatar": avatar_url(r["username"]), "done": bool(r["done"]),
                     "me": r["username"] == me, "new": r["joined_date"] >= today} for r in members],
        "pending": [{"username": r["to_user"], "avatar": avatar_url(r["to_user"])} for r in pending],
    }
    return out


def squad_invites_payload(conn, me, now):
    """My open squad invites, newest first. This is what the Join / Decline popups are drawn from."""
    rows = conn.execute(
        """SELECT i.id, i.from_user, s.name,
                  (SELECT COUNT(*) FROM squad_members WHERE squad_id = s.id) AS n
             FROM squad_invites i JOIN squads s ON s.id = i.squad_id JOIN users u ON u.username = i.from_user
            WHERE i.to_user = ? AND i.status = 'pending' AND i.created_at > ? AND u.banned = 0
            ORDER BY i.id DESC LIMIT 10""", (me, now - SQUAD_INVITE_SECONDS)).fetchall()
    return {"invites": [{"id": r["id"], "from": r["from_user"], "squad": r["name"], "members": r["n"],
                         "max": SQUAD_MAX_MEMBERS} for r in rows]}


def push_squad_invites(username):
    """Show (or refresh) the squad invite popups on every page this player has open."""
    try:
        with db() as conn:
            payload = squad_invites_payload(conn, username, time.time())
        socketio.emit("squad_invites", payload, to="user-" + username)
    except Exception:
        app.logger.exception("squad invite push failed")


def send_squad_invites(conn, sid, me, names, now):
    """Invite these usernames to squad `sid`. Returns (sent, skipped). Nobody is ever invited twice, and a
    squad can't hold more members + open invites than SQUAD_MAX_MEMBERS."""
    sent, skipped = [], []
    if not isinstance(names, list):
        return sent, skipped
    conn.execute("UPDATE squad_invites SET status = 'expired', responded_at = ? "
                 "WHERE status = 'pending' AND created_at <= ?", (now, now - SQUAD_INVITE_SECONDS))
    taken = conn.execute(
        "SELECT (SELECT COUNT(*) FROM squad_members WHERE squad_id = ?) + "
        "       (SELECT COUNT(*) FROM squad_invites WHERE squad_id = ? AND status = 'pending')",
        (sid, sid)).fetchone()[0]
    today_count = conn.execute("SELECT COUNT(*) FROM squad_invites WHERE from_user = ? AND created_at > ?",
                               (me, now - 86400)).fetchone()[0]
    seen = set()
    for raw in names[:SQUAD_MAX_MEMBERS]:
        if not isinstance(raw, str) or not re.fullmatch(r"[A-Za-z0-9_]{1,20}", raw):
            skipped.append({"user": str(raw)[:20], "reason": "player not found"})
            continue
        if raw.lower() == me.lower() or raw.lower() in seen:
            continue
        seen.add(raw.lower())
        if taken >= SQUAD_MAX_MEMBERS:
            skipped.append({"user": raw, "reason": "the squad is full"})
            continue
        if today_count >= SQUAD_INVITES_PER_DAY:
            skipped.append({"user": raw, "reason": "daily invite limit reached"})
            continue
        u = conn.execute("SELECT username FROM users WHERE username = ? AND banned = 0 AND is_bot = 0 AND is_guest = 0",
                         (raw,)).fetchone()
        if u is None:
            skipped.append({"user": raw, "reason": "player not found"})
            continue
        if squad_of(conn, u["username"]) is not None:
            skipped.append({"user": u["username"], "reason": "already in a squad"})
            continue
        cur = conn.execute("INSERT OR IGNORE INTO squad_invites (squad_id, from_user, to_user, created_at) "
                           "VALUES (?, ?, ?, ?)", (sid, me, u["username"], now))
        if cur.rowcount != 1:
            skipped.append({"user": u["username"], "reason": "already invited"})
            continue
        sent.append(u["username"])
        taken += 1
        today_count += 1
    return sent, skipped


@app.route("/api/squad")
@login_required
def squad_state():
    with db() as conn:
        return no_store(jsonify(squad_payload(conn, session["username"])))


@app.route("/api/squad/invites")
@login_required
def squad_invites_list():
    with db() as conn:
        return no_store(jsonify(squad_invites_payload(conn, session["username"], time.time())))


@app.route("/api/squad/create", methods=["POST"])
@login_required
def squad_create():
    """JSON: name, invite (a list of usernames). You become the first member."""
    if not csrf_ok():
        return jsonify(error="bad csrf token"), 400
    me = session["username"]
    data = request.get_json(silent=True) or {}
    name = " ".join(str(data.get("name", "")).split())
    if not SQUAD_NAME_RE.fullmatch(name):
        return jsonify(error="Give your squad a name of 2 to %d letters, numbers or spaces." % SQUAD_NAME_MAX), 400
    now = time.time()
    try:
        with db() as conn:
            if squad_of(conn, me) is not None:
                return jsonify(error="You are already in a squad. Leave it first."), 409
            sid = conn.execute("INSERT INTO squads (name, created_by) VALUES (?, ?)", (name, me)).lastrowid
            conn.execute("INSERT INTO squad_members (squad_id, username, joined_date) VALUES (?, ?, ?)",
                         (sid, me, today_ist()))
            sent, skipped = send_squad_invites(conn, sid, me, data.get("invite"), now)
            state = squad_payload(conn, me)
    except sqlite3.IntegrityError:
        return jsonify(error="You are already in a squad. Leave it first."), 409
    for u in sent:
        push_squad_invites(u)
    return jsonify(ok=True, sent=sent, skipped=skipped, state=state)


@app.route("/api/squad/invite", methods=["POST"])
@login_required
def squad_invite_send():
    """JSON: invite (a list of usernames). Any member of the squad can invite while there is room."""
    if not csrf_ok():
        return jsonify(error="bad csrf token"), 400
    me = session["username"]
    data = request.get_json(silent=True) or {}
    with db() as conn:
        sq = squad_of(conn, me)
        if sq is None:
            return jsonify(error="You are not in a squad."), 404
        sent, skipped = send_squad_invites(conn, sq["id"], me, data.get("invite"), time.time())
        state = squad_payload(conn, me)
    for u in sent:
        push_squad_invites(u)
    if sent:
        notify_squad_later(sq["id"])
    return jsonify(ok=True, sent=sent, skipped=skipped, state=state)


@app.route("/api/squad/invites/<int:invite_id>/accept", methods=["POST"])
@login_required
def squad_invite_accept(invite_id):
    """Answers: {"result": "accepted", "state": ...}, {"result": "gone", "reason": "expired" | "answered"},
    {"result": "in_squad"} (you are already in a squad) or {"result": "full"}."""
    if not csrf_ok():
        return jsonify(error="bad csrf token"), 400
    me = session["username"]
    now = time.time()
    with db() as conn:
        inv = conn.execute("SELECT * FROM squad_invites WHERE id = ? AND to_user = ?", (invite_id, me)).fetchone()
        if inv is None:
            return jsonify(error="not found"), 404
        if squad_of(conn, me) is not None:
            return jsonify(result="in_squad")
        # the gate: only ONE request can turn pending into accepted (and only while it is still alive)
        cur = conn.execute("UPDATE squad_invites SET status = 'accepted', responded_at = ? "
                           "WHERE id = ? AND status = 'pending' AND created_at > ?",
                           (now, invite_id, now - SQUAD_INVITE_SECONDS))
        if cur.rowcount != 1:
            return jsonify(result="gone", reason="expired" if inv["status"] == "pending" else "answered")
        try:
            joined = conn.execute(
                "INSERT INTO squad_members (squad_id, username, joined_date) "
                "SELECT ?, ?, ? WHERE (SELECT COUNT(*) FROM squad_members WHERE squad_id = ?) < ?",
                (inv["squad_id"], me, today_ist(), inv["squad_id"], SQUAD_MAX_MEMBERS)).rowcount
        except sqlite3.IntegrityError:
            conn.rollback()
            return jsonify(result="in_squad")
        if joined != 1:
            conn.rollback()                                    # the squad filled up first: undo 'accepted'
            conn.execute("UPDATE squad_invites SET status = 'declined', responded_at = ? WHERE id = ?",
                         (now, invite_id))
            return jsonify(result="full")
        # I am in a squad now: my other open invites are moot
        conn.execute("UPDATE squad_invites SET status = 'declined', responded_at = ? "
                     "WHERE to_user = ? AND status = 'pending'", (now, me))
        state = squad_payload(conn, me)
    notify_squad_later(inv["squad_id"])
    push_squad_invites(me)
    return jsonify(result="accepted", state=state)


@app.route("/api/squad/invites/<int:invite_id>/decline", methods=["POST"])
@login_required
def squad_invite_decline(invite_id):
    if not csrf_ok():
        return jsonify(error="bad csrf token"), 400
    me = session["username"]
    with db() as conn:
        inv = conn.execute("SELECT 1 FROM squad_invites WHERE id = ? AND to_user = ?", (invite_id, me)).fetchone()
        if inv is None:
            return jsonify(error="not found"), 404
        conn.execute("UPDATE squad_invites SET status = 'declined', responded_at = ? "
                     "WHERE id = ? AND status = 'pending'", (time.time(), invite_id))
    push_squad_invites(me)
    return jsonify(result="declined")


@app.route("/api/squad/leave", methods=["POST"])
@login_required
def squad_leave():
    """Leave your squad. The last member out closes it (its open invites go with it)."""
    if not csrf_ok():
        return jsonify(error="bad csrf token"), 400
    me = session["username"]
    with db() as conn:
        sq = squad_of(conn, me)
        if sq is None:
            return jsonify(error="You are not in a squad."), 404
        conn.execute("DELETE FROM squad_members WHERE username = ?", (me,))
        left = conn.execute("SELECT COUNT(*) FROM squad_members WHERE squad_id = ?", (sq["id"],)).fetchone()[0]
        if left == 0:
            conn.execute("DELETE FROM squads WHERE id = ?", (sq["id"],))
        state = squad_payload(conn, me)
    if left:
        notify_squad_later(sq["id"], extra=(me,))
    return jsonify(ok=True, state=state)


def seconds_until_reset():
    """Seconds until the next midnight in India time (when the new question starts)."""
    now = datetime.now(IST)
    midnight = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return max(0, int((midnight - now).total_seconds()))


def daily_for(conn, day):
    """The challenge row for this day (with its question), picking the question if
    nobody has asked yet. None only when there are no questions in the database."""
    sql = ("SELECT d.day, q.id AS question_id, q.image_path, q.correct_option, q.level "
           "FROM daily_challenges d JOIN questions q ON q.id = d.question_id WHERE d.day = ?")
    row = conn.execute(sql, (day,)).fetchone()
    if row is not None:
        return row
    cutoff = (date.fromisoformat(day) - timedelta(days=DAILY_NO_REPEAT_DAYS)).isoformat()
    pick = conn.execute(
        "SELECT id FROM questions WHERE image_path NOT LIKE 'formula/%' AND " + plain_sql() + " AND id NOT IN "
        "(SELECT question_id FROM daily_challenges WHERE day >= ?) ORDER BY RANDOM() LIMIT 1",
        (cutoff,)).fetchone()
    if pick is None:        # every question was used within the window: allow a repeat
        pick = conn.execute("SELECT id FROM questions WHERE image_path NOT LIKE 'formula/%' AND " + plain_sql()
                            + " ORDER BY RANDOM() LIMIT 1").fetchone()
    if pick is None:
        return None
    # OR IGNORE: if two players are the first to ask at the same moment, the first one's
    # question wins and the other simply reads it back, so everybody gets the same one.
    conn.execute("INSERT OR IGNORE INTO daily_challenges (day, question_id) VALUES (?, ?)",
                 (day, pick["id"]))
    return conn.execute(sql, (day,)).fetchone()


def daily_result(conn, d, attempt):
    """What the browser may know once the player has answered (the answer is revealed)."""
    row = conn.execute("SELECT xp FROM users WHERE username = ?", (session["username"],)).fetchone()
    xp_total = row["xp"] if row else 0
    return {"choice": attempt["choice"], "correct": bool(attempt["is_correct"]),
            "question_id": d["question_id"],
            "bookmarked": is_bookmarked(conn, session["username"], d["question_id"]),
            "correct_option": d["correct_option"], "xp_awarded": attempt["xp_awarded"],
            "xp_total": xp_total, "rank": rank_of(conn, xp_total)}


def no_store(response):
    response.headers["Cache-Control"] = "no-store"      # the question changes every day
    return response


@app.route("/api/daily")
@login_required
def daily_state():
    """Today's challenge. The image always; the correct option only after I have answered."""
    day = today_ist()
    with db() as conn:
        d = daily_for(conn, day)
        if d is None:
            return no_store(jsonify(available=False))
        attempt = conn.execute(
            "SELECT choice, is_correct, xp_awarded FROM daily_attempts WHERE day = ? AND username = ?",
            (day, session["username"])).fetchone()
        data = dict(available=True, day=day, xp=DAILY_XP, seconds_left=seconds_until_reset(),
                    image=url_for("static", filename=d["image_path"]), level=d["level"], answered=attempt is not None)
        if attempt is not None:
            data.update(daily_result(conn, d, attempt))
    return no_store(jsonify(data))


@app.route("/api/daily/answer", methods=["POST"])
@login_required
def daily_answer():
    """Answer today's challenge. JSON: day (the day the page was showing) and choice
    ("a" to "d"). One attempt only: later calls just return the first result."""
    data = request.get_json(silent=True) or {}
    day, choice = data.get("day"), data.get("choice")
    choice = choice.lower() if isinstance(choice, str) else None
    if choice not in ("a", "b", "c", "d") or not isinstance(day, str):
        return jsonify(error="bad request"), 400

    me = session["username"]
    today = today_ist()
    with db() as conn:
        d = daily_for(conn, today)
        if d is None:
            return jsonify(error="no challenge today"), 404

        def first_attempt():
            return conn.execute(
                "SELECT choice, is_correct, xp_awarded FROM daily_attempts WHERE day = ? AND username = ?",
                (today, me)).fetchone()

        if day != today:
            # The page was left open past midnight: it was showing yesterday's question.
            # Grading it against today's question would be wrong, so ask for a reload.
            return no_store(jsonify(result="expired"))
        attempt = first_attempt()
        if attempt is None:
            is_correct = int(choice == d["correct_option"])
            award = DAILY_XP if is_correct else 0
            try:
                conn.execute(
                    "INSERT INTO daily_attempts (day, username, choice, is_correct, xp_awarded, answered_at) "
                    "VALUES (?, ?, ?, ?, ?, ?)", (today, me, choice, is_correct, award, time.time()))
            except sqlite3.IntegrityError:
                attempt = first_attempt()           # another tab got in first: no second payment
                if attempt is None:
                    raise
            else:
                if award:                           # the attempt and the XP are saved together
                    add_xp(conn, me, award)
                return no_store(jsonify(result="correct" if is_correct else "wrong",
                                        **daily_result(conn, d, first_attempt())))
        return no_store(jsonify(result="already", **daily_result(conn, d, attempt)))


# ---------------------------------------------------------------- leagues
# The week is closed by the first request that sees it is over (no background job):
# league_tick() is called before any XP is added, and by every page that shows leagues.
# schema.sql keeps the rules even if this code has a bug: a closed league can't be
# entered, leagues open in order, and an open league can't be closed again.
def next_league_reset(now=None):
    """The next Monday 00:00 India time after `now` (a time.time() value), as a time.time() value."""
    t = datetime.fromtimestamp(time.time() if now is None else now, IST)
    days = (7 - t.weekday()) % 7 or 7              # Monday is 0; on a Monday this gives 7, not 0
    return (t + timedelta(days=days)).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()


def league_move_counts(n_players, n_active, tier, top_open):
    """(how many move up, how many move down) when a week closes in a league like this.
    Nobody moves in a league with too few active players. Nobody moves up from the top
    open league, and nobody moves down from Bronze."""
    if n_active < LEAGUE_MIN_ACTIVE:
        return 0, 0
    up = max(1, int(n_active * LEAGUE_PROMOTE_SHARE + 1e-9)) if tier < top_open else 0
    down = max(1, int(n_players * LEAGUE_DEMOTE_SHARE + 1e-9)) if tier > 1 else 0
    return up, down


def close_league_week(conn, week_no):
    """Move players up / down, write what happened to league_history, start everybody's
    weekly XP from 0. Only called once per week (see league_tick)."""
    open_tiers = [r["tier"] for r in conn.execute("SELECT tier FROM leagues WHERE unlocked = 1 ORDER BY tier")]
    if not open_tiers:
        return
    top_open = open_tiers[-1]
    moves, history = [], []
    for tier in open_tiers:
        rows = conn.execute(f"SELECT username, league_xp FROM users WHERE league = ? AND banned = 0 AND is_bot = 0 AND is_guest = 0 "
                            f"ORDER BY {LEAGUE_ORDER}", (tier,)).fetchall()
        active = sum(1 for r in rows if r["league_xp"] > 0)
        up, down = league_move_counts(len(rows), active, tier, top_open)
        new_tier = {}
        for r in rows[:up]:
            new_tier[r["username"]] = tier + 1
        if down:
            for r in rows[-down:]:
                new_tier[r["username"]] = tier - 1
        for place, r in enumerate(rows, 1):
            to = new_tier.get(r["username"], tier)
            if to != tier:
                moves.append((to, r["username"]))
            if to != tier or r["league_xp"] > 0:       # players who did nothing and stayed need no row
                history.append((week_no, r["username"], tier, to, place, len(rows), r["league_xp"]))
    conn.executemany("UPDATE users SET league = ? WHERE username = ?", moves)
    conn.executemany("INSERT OR IGNORE INTO league_history "
                     "(week_no, username, from_tier, to_tier, rank, league_size, league_xp) "
                     "VALUES (?, ?, ?, ?, ?, ?, ?)", history)
    conn.execute("UPDATE users SET league_xp = 0 WHERE league_xp != 0")
    # a Community post for everybody who moved UP this week
    names = {r["tier"]: r["name"] for r in conn.execute("SELECT tier, name FROM leagues")}
    feed_tidy(conn)
    for r in conn.execute("SELECT id, username, from_tier, to_tier FROM league_history "
                          "WHERE week_no = ? AND to_tier > from_tier", (week_no,)).fetchall():
        post_feed_event(conn, r["username"], "league_up", None, r["id"],
                        {"from_tier": r["from_tier"], "to_tier": r["to_tier"],
                         "league": names.get(r["to_tier"])}, tidy=False)


def league_tick(conn):
    """Close the league week if it is over. When nothing is due this is one small SELECT."""
    now = time.time()
    st = conn.execute("SELECT week_no, week_ends_at FROM league_state WHERE id = 1").fetchone()
    if st is None:                                      # init_db.py has not been run yet
        return
    if st["week_ends_at"] is None:                      # the very first time: week 1 starts now
        conn.execute("UPDATE league_state SET week_ends_at = ? WHERE id = 1 AND week_ends_at IS NULL",
                     (next_league_reset(now),))
        return
    if now < st["week_ends_at"]:
        return
    # The week is over. Only the request whose UPDATE really changes the row closes it,
    # so two requests arriving together can't move everybody twice.
    cur = conn.execute("UPDATE league_state SET week_no = week_no + 1, week_ends_at = ? "
                       "WHERE id = 1 AND week_no = ?", (next_league_reset(now), st["week_no"]))
    if cur.rowcount == 1:
        close_league_week(conn, st["week_no"])


def add_xp(conn, username, amount, league=True):
    """The ONE place XP is paid out. It counts for the all-time XP and (unless league=False,
    used for referral XP) for this week's league XP. The week is closed first if it is
    over, so the XP lands in the right week."""
    if amount <= 0:
        return
    league_tick(conn)
    conn.execute("UPDATE users SET xp = xp + ?, league_xp = league_xp + ? WHERE username = ?",
                 (amount, amount if league else 0, username))


def deduct_xp(conn, username, amount):
    """Takes XP off (doubles tab-away penalty). add_xp only pays; this is its opposite. The all-time XP and this week's
    league XP stop at 0, so a profile never shows a negative total."""
    if amount <= 0:
        return
    league_tick(conn)
    conn.execute("UPDATE users SET xp = MAX(0, xp - ?), league_xp = MAX(0, league_xp - ?) WHERE username = ?",
                 (amount, amount, username))


def league_info(conn):
    """The five leagues (open or closed), the top open one, and the weekly clock."""
    leagues = [dict(r) for r in conn.execute("SELECT tier, name, unlocked FROM leagues ORDER BY tier")]
    st = conn.execute("SELECT week_no, week_ends_at FROM league_state WHERE id = 1").fetchone()
    open_tiers = [l["tier"] for l in leagues if l["unlocked"]]
    ends = st["week_ends_at"] if st else None
    return {"leagues": leagues, "top_open": max(open_tiers) if open_tiers else 1,
            "open_count": len(open_tiers), "week_no": st["week_no"] if st else 1,
            "seconds_left": max(0, int(ends - time.time())) if ends else None}


def build_league_board(conn, me, tier, info):
    """One league's weekly board. `zone` marks who would move up / down if the week closed
    now ("up", "down" or None; only filled in when the league has enough active players).
    `move` is what happened to that player when LAST week closed."""
    rows = conn.execute(f"SELECT username, league_xp, last_seen FROM users WHERE league = ? AND banned = 0 AND is_bot = 0 AND is_guest = 0 "
                        f"ORDER BY {LEAGUE_ORDER}", (tier,)).fetchall()
    active = sum(1 for r in rows if r["league_xp"] > 0)
    elo_best = best_elo_by_user(conn, [r["username"] for r in rows])    # best ranked Elo card per player
    up, down = league_move_counts(len(rows), active, tier, info["top_open"])
    last = {r["username"]: ("up" if r["to_tier"] > r["from_tier"] else "down" if r["to_tier"] < r["from_tier"] else None)
            for r in conn.execute("SELECT username, from_tier, to_tier FROM league_history WHERE week_no = ?",
                                  (info["week_no"] - 1,))}
    board, rank, prev = [], 0, None
    for place, r in enumerate(rows, 1):
        if r["league_xp"] != prev:                      # equal XP shares the same rank
            rank, prev = place, r["league_xp"]
        board.append({"rank": rank, "username": r["username"], "league_xp": r["league_xp"],
                      "me": r["username"] == me, "move": last.get(r["username"]),
                      "elo": elo_best.get(r["username"]),
                      "online": r["username"] == me or is_online(r["last_seen"]),
                      "zone": "up" if place <= up else "down" if down and place > len(rows) - down else None})
    name = next(l["name"] for l in info["leagues"] if l["tier"] == tier)
    return {"tier": tier, "name": name, "board": board, "players": len(rows), "active": active,
            "promote_count": up, "demote_count": down,
            "can_promote": tier < info["top_open"], "can_demote": tier > 1,
            "min_active": LEAGUE_MIN_ACTIVE, "needs_active": max(0, LEAGUE_MIN_ACTIVE - active)}


@app.route("/league")
@login_required
def league_page():
    """The weekly league board. ?tier=N looks at another OPEN league (read-only);
    the default is your own."""
    me = session["username"]
    with db() as conn:
        league_tick(conn)
        info = league_info(conn)
        mine = conn.execute("SELECT league, league_xp FROM users WHERE username = ?", (me,)).fetchone()
        tier = request.args.get("tier", type=int)
        if tier not in [l["tier"] for l in info["leagues"] if l["unlocked"]]:
            tier = mine["league"]
        data = build_league_board(conn, me, tier, info)
        following = {r["followee"] for r in conn.execute(      # for the Follow buttons
            "SELECT f.followee FROM follows f JOIN users u ON u.username = f.followee "
            "WHERE f.follower = ? AND u.banned = 0", (me,))}
        invite = invite_info(conn, me)
    for b in data["board"]:
        b["following"] = b["username"] in following
    return render_template("league.html", me=me, my_tier=mine["league"], my_league_xp=mine["league_xp"],
                           info=info, invite=invite, promote_pct=round(LEAGUE_PROMOTE_SHARE * 100),
                           demote_pct=round(LEAGUE_DEMOTE_SHARE * 100),
                           next_url=request.full_path.rstrip("?"), **data)


# ---------------------------------------------------------------- community feed
# Posts (feed_events) are made by app.py the moment something happens (on_duel_finished,
# close_league_week). A player sees their own posts and those of the players they follow. Every
# change from the page needs the CSRF token (header X-CSRF-Token, from csrf_token()), like invites.
def feed_tidy(conn):
    """Delete posts older than FEED_KEEP_DAYS (their cheers and comments go with them)."""
    conn.execute("DELETE FROM feed_events WHERE created_at < datetime('now', ?)",
                 (f"-{FEED_KEEP_DAYS} days",))


def post_feed_event(conn, actor, kind, other_user, ref_id, detail, tidy=True):
    """Make one post. (kind, ref_id) is UNIQUE and this is INSERT OR IGNORE, so the same duel or
    league move can never post twice. detail is a small dict (stored as JSON). The bot never
    has posts."""
    if kind not in FEED_KINDS or BOT_USERNAME in (actor, other_user):
        return
    if tidy:
        feed_tidy(conn)
    conn.execute("INSERT OR IGNORE INTO feed_events (actor, kind, other_user, ref_id, detail) "
                 "VALUES (?, ?, ?, ?, ?)", (actor, kind, other_user, ref_id, json.dumps(detail)))


# Which posts a player may see: their own and those of the players they follow. Posts of a banned
# player (or where the second player is banned) are left out. Needs the parameter :me.
FEED_FROM = """
    FROM feed_events e
    JOIN users a ON a.username = e.actor AND a.banned = 0 AND a.is_bot = 0 AND a.is_guest = 0
    LEFT JOIN users o ON o.username = e.other_user
    WHERE (e.actor = :me OR e.actor IN (SELECT followee FROM follows WHERE follower = :me))
      AND (e.other_user IS NULL OR o.banned = 0)"""


def visible_post(conn, me, event_id):
    """The post, only if this player is allowed to see it (otherwise None)."""
    return conn.execute(f"SELECT e.id, e.actor {FEED_FROM} AND e.id = :id",
                        {"me": me, "id": event_id}).fetchone()


def feed_json(text):
    try:
        data = json.loads(text) if text else {}
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


@app.route("/community")
@login_required
def community():
    """The Community tab (the page draws the feed and the notifications with its JavaScript)."""
    return render_template("community.html", username=session["username"],
                           comment_max=FEED_COMMENT_MAX)


@app.route("/api/suggested-friends")
@login_required
def suggested_friends():
    """Players to follow, for a player who follows nobody yet (anybody else gets an empty list).
    Banned players, bots, yourself and players you already follow are never suggested."""
    me = session["username"]
    with db() as conn:
        has_follows = conn.execute(
            "SELECT 1 FROM follows f JOIN users u ON u.username = f.followee "
            "WHERE f.follower = ? AND u.banned = 0 LIMIT 1", (me,)).fetchone()
        if has_follows:
            return no_store(jsonify(suggestions=[]))
        rows = conn.execute(
            """WITH recent AS (
                   SELECT host AS player FROM duels
                    WHERE finished_at >= datetime('now', :span) AND host != :bot AND guest != :bot
                   UNION ALL
                   SELECT guest FROM duels
                    WHERE finished_at >= datetime('now', :span) AND host != :bot AND guest != :bot),
               counts AS (SELECT player, COUNT(*) AS n FROM recent GROUP BY player)
               SELECT u.username, u.xp, u.league, u.last_seen, COALESCE(c.n, 0) AS duels
                 FROM users u LEFT JOIN counts c ON c.player = u.username
                WHERE u.banned = 0 AND u.is_bot = 0 AND u.is_guest = 0 AND u.username != :me
                  AND (c.n > 0 OR u.last_seen >= :since)
                  AND u.username NOT IN (SELECT followee FROM follows WHERE follower = :me)
                ORDER BY duels DESC, u.last_seen DESC, u.xp DESC
                LIMIT :pool""",
            {"span": f"-{SUGGEST_DAYS} days", "bot": BOT_USERNAME, "me": me,
             "since": time.time() - SUGGEST_SEEN_DAYS * 86400, "pool": SUGGEST_POOL}).fetchall()
    picked = random.sample(rows, min(SUGGEST_COUNT, len(rows)))
    picked.sort(key=lambda r: (r["duels"], r["last_seen"] or 0), reverse=True)
    return no_store(jsonify(suggestions=[
        {"username": r["username"], "duels_this_week": r["duels"], "xp": r["xp"],
         "league": r["league"] or 1, "online": is_online(r["last_seen"]),
         "avatar": avatar_url(r["username"])} for r in picked]))


@app.route("/api/feed")
@login_required
def feed_list():
    """Newest posts first, FEED_PAGE at a time. ?before=<id of the last post you have> loads the
    next page. has_more says whether there is another page."""
    me = session["username"]
    before = request.args.get("before", type=int)
    with db() as conn:
        rows = conn.execute(f"""
            SELECT e.id, e.actor, e.kind, e.other_user, e.detail,
                   CAST(strftime('%s', 'now') AS INTEGER) - CAST(strftime('%s', e.created_at) AS INTEGER) AS age,
                   (SELECT COUNT(*) FROM feed_cheers c JOIN users cu ON cu.username = c.username
                     WHERE c.event_id = e.id AND cu.banned = 0) AS cheers,
                   EXISTS(SELECT 1 FROM feed_cheers c WHERE c.event_id = e.id AND c.username = :me) AS i_cheered,
                   (SELECT COUNT(*) FROM feed_comments m JOIN users mu ON mu.username = m.username
                     WHERE m.event_id = e.id AND m.hidden = 0 AND mu.banned = 0) AS comments
            {FEED_FROM} AND (:before IS NULL OR e.id < :before)
            ORDER BY e.id DESC LIMIT :n""",
            {"me": me, "before": before, "n": FEED_PAGE + 1}).fetchall()
    return no_store(jsonify(
        has_more=len(rows) > FEED_PAGE,
        posts=[{"id": r["id"], "kind": r["kind"], "actor": r["actor"], "other_user": r["other_user"],
                "detail": feed_json(r["detail"]), "age_seconds": max(0, r["age"]),
                "mine": r["actor"] == me, "cheers": r["cheers"], "i_cheered": bool(r["i_cheered"]),
                "comments": r["comments"], "actor_avatar": avatar_url(r["actor"]),
                "other_avatar": avatar_url(r["other_user"]) if r["other_user"] else None}
               for r in rows[:FEED_PAGE]]))


@app.route("/api/feed/<int:event_id>/cheer", methods=["POST"])
@login_required
def feed_cheer(event_id):
    """The congratulations button: press once to cheer, again to take it back. You can't cheer
    your own post. Answers {"result": "added" | "removed", "cheered": bool, "cheers": int}."""
    if not csrf_ok():
        return jsonify(error="bad csrf token"), 400
    me = session["username"]
    with db() as conn:
        post = visible_post(conn, me, event_id)
        if post is None:
            return jsonify(error="not found"), 404
        if post["actor"] == me:
            return jsonify(result="own"), 400
        removed = conn.execute("DELETE FROM feed_cheers WHERE event_id = ? AND username = ?",
                               (event_id, me)).rowcount == 1
        if not removed:      # (UNIQUE: two fast taps can't count twice)
            conn.execute("INSERT OR IGNORE INTO feed_cheers (event_id, username) VALUES (?, ?)",
                         (event_id, me))
        cheers = conn.execute("SELECT COUNT(*) FROM feed_cheers c JOIN users u ON u.username = c.username "
                              "WHERE c.event_id = ? AND u.banned = 0", (event_id,)).fetchone()[0]
    return jsonify(result="removed" if removed else "added", cheered=not removed, cheers=cheers)


def comment_json(r, me):
    return {"id": r["id"], "username": r["username"], "body": r["body"],
            "age_seconds": max(0, r["age"]), "mine": r["username"] == me,
            "avatar": avatar_url(r["username"])}


@app.route("/api/feed/<int:event_id>/comments")
@login_required
def feed_comments_list(event_id):
    """The newest FEED_COMMENTS_SHOWN comments under a post, oldest first. Hidden comments and
    comments of banned players are left out. The page must show `body` as plain text."""
    me = session["username"]
    with db() as conn:
        if visible_post(conn, me, event_id) is None:
            return jsonify(error="not found"), 404
        rows = conn.execute(
            """SELECT * FROM (
                   SELECT m.id, m.username, m.body,
                          CAST(strftime('%s', 'now') AS INTEGER) - CAST(strftime('%s', m.created_at) AS INTEGER) AS age
                   FROM feed_comments m JOIN users u ON u.username = m.username AND u.banned = 0
                   WHERE m.event_id = ? AND m.hidden = 0 ORDER BY m.id DESC LIMIT ?)
               ORDER BY id""", (event_id, FEED_COMMENTS_SHOWN)).fetchall()
    return no_store(jsonify(comments=[comment_json(r, me) for r in rows]))


@app.route("/api/feed/<int:event_id>/comment", methods=["POST"])
@login_required
def feed_comment_add(event_id):
    """Write a comment. JSON: {"body": "..."}. Line breaks and repeated spaces are squeezed into
    single spaces. Answers {"result": "added", "comment": {...}}, or an error with result
    "slow_down" (comment cooldown) / "limit" (too many in the last hour)."""
    if not csrf_ok():
        return jsonify(error="bad csrf token"), 400
    body = (request.get_json(silent=True) or {}).get("body")
    if not isinstance(body, str):
        return jsonify(error="bad request"), 400
    body = " ".join(body.split())
    if not 1 <= len(body) <= FEED_COMMENT_MAX:
        return jsonify(error="bad comment", max=FEED_COMMENT_MAX), 400
    me = session["username"]
    with db() as conn:
        if visible_post(conn, me, event_id) is None:
            return jsonify(error="not found"), 404
        recent = conn.execute(
            """SELECT COUNT(*) AS n,
                      COALESCE(MIN(CAST(strftime('%s', 'now') AS INTEGER) - CAST(strftime('%s', created_at) AS INTEGER)), 999999) AS since_last
               FROM feed_comments WHERE username = ? AND created_at > datetime('now', '-1 hour')""",
            (me,)).fetchone()
        if recent["since_last"] < FEED_COMMENT_COOLDOWN:
            return jsonify(result="slow_down"), 429
        if recent["n"] >= FEED_COMMENTS_PER_HOUR:
            return jsonify(result="limit"), 429
        cid = conn.execute("INSERT INTO feed_comments (event_id, username, body) VALUES (?, ?, ?)",
                           (event_id, me, body)).lastrowid
        row = conn.execute("SELECT id, username, body, 0 AS age FROM feed_comments WHERE id = ?",
                           (cid,)).fetchone()
    return jsonify(result="added", comment=comment_json(row, me))


@app.route("/api/feed/comments/<int:comment_id>/delete", methods=["POST"])
@login_required
def feed_comment_delete(comment_id):
    """A player deletes their own comment (for real)."""
    if not csrf_ok():
        return jsonify(error="bad csrf token"), 400
    with db() as conn:
        gone = conn.execute("DELETE FROM feed_comments WHERE id = ? AND username = ?",
                            (comment_id, session["username"])).rowcount
    if not gone:
        return jsonify(error="not found"), 404
    return jsonify(result="deleted")


# Notifications are not stored: they are the cheers and comments that happened to YOU, found with
# one query. 'cheer' = somebody congratulated your post, 'comment' = somebody commented on your post,
# 'reply' = somebody commented on a post where you had already commented. Only what is newer than
# feed_state.seen_at counts as new. Hidden comments and banned players are left out; your own
# actions never notify you.
FEED_NOTIFY_SQL = """
    SELECT 'cheer' AS type, c.id AS item_id, c.username AS from_user, c.event_id, e.actor AS owner, c.created_at
      FROM feed_cheers c JOIN feed_events e ON e.id = c.event_id
      JOIN users u ON u.username = c.username AND u.banned = 0
     WHERE e.actor = :me AND c.username != :me
    UNION ALL
    SELECT 'comment', m.id, m.username, m.event_id, e.actor, m.created_at
      FROM feed_comments m JOIN feed_events e ON e.id = m.event_id
      JOIN users u ON u.username = m.username AND u.banned = 0
     WHERE e.actor = :me AND m.username != :me AND m.hidden = 0
    UNION ALL
    SELECT 'reply', m.id, m.username, m.event_id, e.actor, m.created_at
      FROM feed_comments m JOIN feed_events e ON e.id = m.event_id
      JOIN users u ON u.username = m.username AND u.banned = 0
     WHERE e.actor != :me AND m.username != :me AND m.hidden = 0
       AND EXISTS (SELECT 1 FROM feed_comments mine
                    WHERE mine.event_id = m.event_id AND mine.username = :me AND mine.id < m.id)"""
NEVER_SEEN = "1970-01-01 00:00:00"     # for a player who has never opened the Community tab


def feed_seen_at(conn, me):
    row = conn.execute("SELECT seen_at FROM feed_state WHERE username = ?", (me,)).fetchone()
    return row["seen_at"] if row else NEVER_SEEN


def unread_count(conn, me):
    """How many notifications are newer than the last time this player opened the tab."""
    return conn.execute(f"SELECT COUNT(*) FROM ({FEED_NOTIFY_SQL}) WHERE created_at > :seen",
                        {"me": me, "seen": feed_seen_at(conn, me)}).fetchone()[0]


@app.route("/api/feed/unread")
@login_required
def feed_unread():
    """HTTP fallback for the menu badge (the socket normally pushes this)."""
    me = session["username"]
    with db() as conn:
        n = unread_count(conn, me)
    return no_store(jsonify(unread=n))


@app.route("/api/feed/notifications")
@login_required
def feed_notifications():
    """The newest FEED_NOTIFICATIONS notifications, newest first; `new` marks the ones that
    arrived after the player last opened the tab (see /api/feed/seen)."""
    me = session["username"]
    with db() as conn:
        seen = feed_seen_at(conn, me)
        rows = conn.execute(
            f"""SELECT *, CAST(strftime('%s', 'now') AS INTEGER) - CAST(strftime('%s', created_at) AS INTEGER) AS age
                FROM ({FEED_NOTIFY_SQL}) ORDER BY created_at DESC, item_id DESC LIMIT :n""",
            {"me": me, "n": FEED_NOTIFICATIONS}).fetchall()
        unread = conn.execute(f"SELECT COUNT(*) FROM ({FEED_NOTIFY_SQL}) WHERE created_at > :seen",
                              {"me": me, "seen": seen}).fetchone()[0]
    return no_store(jsonify(unread=unread, notifications=[
        {"type": r["type"], "from": r["from_user"], "post_id": r["event_id"], "post_owner": r["owner"],
         "age_seconds": max(0, r["age"]), "new": r["created_at"] > seen,
         "from_avatar": avatar_url(r["from_user"])} for r in rows]))


@app.route("/api/feed/seen", methods=["POST"])
@login_required
def feed_mark_seen():
    """The player has looked at their notifications: everything so far counts as read."""
    if not csrf_ok():
        return jsonify(error="bad csrf token"), 400
    with db() as conn:
        conn.execute("INSERT OR REPLACE INTO feed_state (username, seen_at) VALUES (?, CURRENT_TIMESTAMP)",
                     (session["username"],))
    return jsonify(result="ok", unread=0)


# ---------------------------------------------------------------- realtime (Socket.IO)
# The pages used to poll for: the duel state (1 s), the waiting lobby (1.5 s), invites (3 s)
# and the unread badge (30 s). They now keep one socket open instead. Actions (answer, skip,
# react, report, accept, decline) still go through the normal HTTP routes, so the existing
# CSRF checks and conditional UPDATEs stay exactly as they are.
#
# The game itself is still driven by the clock in advance(): the realtime loop below is the
# thing that used to be every page's poll. It calls advance() for each open duel and pushes a
# new snapshot only when something actually changed. It also keeps the old poll's other job:
# touch()/host_seen is the heartbeat that stops a player from forfeiting.
_rt_lock = threading.RLock()
_user_sids = {}          # username -> set of socket ids (one per open page)
_duel_rooms = {}         # code -> {sid: username}
_lobby_rooms = {}        # code -> {sid: username}
_duel_hidden = {}        # (code, username) -> set of sids whose tab is hidden
_duel_keys = {}          # (code, sid) -> fingerprint of the last state sent
_lobby_keys = {}         # (code, sid) -> fingerprint of the last lobby payload sent
_dbl_rooms = {}          # doubles match code -> {sid: username}
_dbl_keys = {}           # (code, sid) -> fingerprint of the last doubles state sent
_dbl_hidden = {}         # (doubles code, username) -> set of sids whose tab is hidden
_invite_keys = {}        # username -> fingerprint of the pending invites last sent
_unread_last = {}        # username -> last unread count sent
_rt_started = False


def _fp(value):
    """A stable, hashable fingerprint for "did this payload change?" checks."""
    return json.dumps(value, sort_keys=True, default=str)


def _state_fingerprint(state):
    """Ignore the values that tick on their own: the browser already runs those clocks from the
    last seconds_to_start / seconds_to_next / elapsed / lock_left / lockout_seconds_left it was given.
    (Without lock_left and lockout_seconds_left the full state was re-sent every 0.5 s while they ran.)"""
    out = {k: v for k, v in state.items()
           if k not in ("seconds_to_start", "seconds_to_next", "elapsed",
                        "lock_left", "lockout_seconds_left")}
    for key in ("my_reaction", "opp_reaction"):
        r = out.get(key)
        out[key] = r.get("id") if r else None
    rx = out.get("reactions")                      # doubles: {username: {id, key, age}}
    if rx is not None:
        out["reactions"] = {u: r.get("id") for u, r in rx.items()}
    return _fp(out)


def _lobby_fingerprint(payload):
    inv = payload.get("invite") or {}
    return _fp({"status": payload.get("status"), "id": inv.get("id"),
                "invite": inv.get("status"), "to": inv.get("to")})


def _invites_fingerprint(payload):
    return _fp([(i.get("id"), i.get("from"), i.get("subject"),
                 i.get("syllabus"), i.get("chapters") is not None)
                for i in (payload or {}).get("invites", [])])


def mark_user_seen(conn, me, now=None):
    """Presence ("Online" on profiles) for socket activity. Writes at most every
    PRESENCE_WRITE_SECONDS, like check_account() does for normal requests."""
    now = time.time() if now is None else now
    conn.execute("UPDATE users SET last_seen = ? WHERE username = ? "
                 "AND (last_seen IS NULL OR last_seen <= ?)",
                 (now, me, now - PRESENCE_WRITE_SECONDS))


def _socket_me():
    """The logged-in player for a socket event, or None. before_request (check_account) does
    not run for Socket.IO events, so the banned/deleted check has to happen here too."""
    me = session.get("username")
    if not me:
        return None
    with db() as conn:
        row = conn.execute("SELECT banned FROM users WHERE username = ?", (me,)).fetchone()
        if row is None or row["banned"]:
            return None
        mark_user_seen(conn, me)
    return me


def _current_or_logout():
    me = _socket_me()
    if me is None:
        emit("force_logout", {})
    return me


def _push_user_snapshot(me):
    """Invites + unread count to every page this player has open (initial load / reconnect)."""
    now = time.time()
    with db() as conn:
        invites = pending_invites_payload(conn, me, now)
        unread = unread_count(conn, me)
    with _rt_lock:
        _invite_keys[me] = _invites_fingerprint(invites)
        _unread_last[me] = unread
    room = "user-" + me
    socketio.emit("invites", invites, to=room)
    socketio.emit("unread", {"unread": unread}, to=room)


def _apply_away(code, user):
    """Recompute the player's away flag from ALL their tabs (one hidden tab still counts)."""
    with _rt_lock:
        hidden = bool(_duel_hidden.get((code, user)))
    try:
        with db() as conn:
            d = conn.execute("SELECT * FROM lobbies WHERE code = ?", (code,)).fetchone()
            if d is not None and user in (d["host_id"], d["guest_id"]):
                set_away(conn, d, user, hidden)
    except Exception:
        app.logger.exception("could not update the away flag for %s", user)


def _apply_doubles_away(code, user):
    """Recompute the doubles player's away flag from ALL their tabs (one hidden tab still counts)."""
    with _rt_lock:
        hidden = bool(_dbl_hidden.get((code, user)))
    try:
        with db() as conn:
            d = conn.execute("SELECT * FROM doubles_matches WHERE code = ?", (code,)).fetchone()
            if d is not None and d["status"] == "playing":
                doubles_set_away(conn, d["id"], user, hidden)
    except Exception:
        app.logger.exception("could not update the doubles away flag for %s", user)


def _forget_dbl_hidden(code, sid=None):
    """Forget the hidden-tab record of one socket (sid) or, with no sid, of the whole match. Needs _rt_lock."""
    for key in [k for k in _dbl_hidden if k[0] == code]:
        if sid is None:
            _dbl_hidden.pop(key, None)
            continue
        _dbl_hidden[key].discard(sid)
        if not _dbl_hidden[key]:
            _dbl_hidden.pop(key, None)


def _drop_duel_sid(code, sid):
    with _rt_lock:
        members = _duel_rooms.get(code)
        if not members or sid not in members:
            return
        user = members.pop(sid)
        _duel_keys.pop((code, sid), None)
        hidden = _duel_hidden.get((code, user))
        if hidden is not None:
            hidden.discard(sid)
            if not hidden:
                _duel_hidden.pop((code, user), None)
        if not members:
            _duel_rooms.pop(code, None)


def _drop_duel_room(code):
    with _rt_lock:
        members = _duel_rooms.pop(code, {})
        for sid in members:
            _duel_keys.pop((code, sid), None)
        for user in set(members.values()):
            _duel_hidden.pop((code, user), None)


def _drop_lobby_sid(code, sid):
    with _rt_lock:
        members = _lobby_rooms.get(code)
        if not members or sid not in members:
            return
        members.pop(sid)
        _lobby_keys.pop((code, sid), None)
        if not members:
            _lobby_rooms.pop(code, None)


def _drop_lobby_room(code):
    with _rt_lock:
        members = _lobby_rooms.pop(code, {})
        for sid in members:
            _lobby_keys.pop((code, sid), None)


def _cancel_abandoned_invite_lobby(code, user):
    """The old lobby poll was also the "I am still on this page" signal: closing the page
    cancelled an invite. Give a reconnect a few seconds, then do the same over the socket."""
    socketio.sleep(5)
    with _rt_lock:
        if any(u == user for u in _lobby_rooms.get(code, {}).values()):
            return
    try:
        invited = None
        with db() as conn:
            d = conn.execute("SELECT * FROM lobbies WHERE code = ?", (code,)).fetchone()
            if (d is None or d["host_id"] != user or d["status"] != "waiting"
                    or not d["invited"]):
                return
            invited = d["invited"]
            cancel_invites_from(conn, user)
            conn.execute("DELETE FROM lobbies WHERE id = ? AND status = 'waiting' AND guest_id IS NULL",
                         (d["id"],))
        if invited:
            _push_user_snapshot(invited)
    except Exception:
        app.logger.exception("could not cancel the invite of %s", user)


@socketio.on("connect")
def on_connect(*args):
    _start_realtime()
    me = _socket_me()
    if me is None:
        raise ConnectionRefusedError("login required")
    join_room("user-" + me)
    with _rt_lock:
        _user_sids.setdefault(me, set()).add(request.sid)
    _push_user_snapshot(me)


@socketio.on("disconnect")
def on_disconnect(*args):
    sid = request.sid
    user = duel_hit = lobby_hit = dbl_hit = None
    duel_still_here = dbl_still_here = False        # does this player still have another socket open in the same duel / doubles match?
    with _rt_lock:
        for name, sids in list(_user_sids.items()):
            if sid in sids:
                sids.discard(sid)
                if not sids:
                    _user_sids.pop(name, None)
                    _invite_keys.pop(name, None)
                    _unread_last.pop(name, None)
                user = name
                break
        for code, members in list(_duel_rooms.items()):
            if sid in members:
                duel_hit = (code, members.pop(sid))
                _duel_keys.pop((code, sid), None)
                hidden = _duel_hidden.get(duel_hit)
                if hidden is not None:
                    hidden.discard(sid)
                    if not hidden:
                        _duel_hidden.pop(duel_hit, None)
                duel_still_here = any(u == duel_hit[1] for u in members.values())
                if not members:
                    _duel_rooms.pop(code, None)
                break
        for code, members in list(_lobby_rooms.items()):
            if sid in members:
                lobby_hit = (code, members.pop(sid))
                _lobby_keys.pop((code, sid), None)
                if not members:
                    _lobby_rooms.pop(code, None)
                break
        for code, members in list(_dbl_rooms.items()):
            if sid in members:
                dbl_hit = (code, members.pop(sid))
                _dbl_keys.pop((code, sid), None)
                _forget_dbl_hidden(code, sid)
                dbl_still_here = any(u == dbl_hit[1] for u in members.values())
                if not members:
                    _dbl_rooms.pop(code, None)
                break
    # Recompute the away flag only while the player still has another tab in this duel. If this was
    # their last socket, leave the flag as it was: a hidden tab whose connection drops keeps its
    # away time (clearing it here let a dropped connection erase the penalty). It is cleared when
    # they rejoin with a visible tab (join_duel), or the duel forfeits them.
    if duel_hit and duel_still_here:
        _apply_away(*duel_hit)
    if dbl_hit and dbl_still_here:                    # doubles: same rule (the flag stays when their last tab closes)
        _apply_doubles_away(*dbl_hit)
    if lobby_hit:
        socketio.start_background_task(_cancel_abandoned_invite_lobby, *lobby_hit)


@socketio.on("join_duel")
def on_join_duel(data):
    me = _current_or_logout()
    if me is None:
        return
    data = data if isinstance(data, dict) else {}
    code = str(data.get("code") or "")
    away = bool(data.get("away"))
    with db() as conn:
        d = conn.execute("SELECT * FROM lobbies WHERE code = ?", (code,)).fetchone()
        if d is None or me not in (d["host_id"], d["guest_id"]):
            emit("duel_gone", {})
            return
        if d["status"] == "waiting":
            emit("duel_waiting", {})
            return
        touch(conn, d, me)
        state = build_state(conn, d, me)
    join_room("duel-" + code)
    with _rt_lock:
        _duel_rooms.setdefault(code, {})[request.sid] = me
        hidden = _duel_hidden.setdefault((code, me), set())
        if away:
            hidden.add(request.sid)
        else:
            hidden.discard(request.sid)
        _duel_keys[(code, request.sid)] = _state_fingerprint(state)
    emit("state", state)
    _apply_away(code, me)


@socketio.on("join_doubles")
def on_join_doubles(data):
    """The doubles match screen joins its room. Each player gets THEIR OWN state (their team's picks only)."""
    me = _current_or_logout()
    if me is None:
        return
    data = data if isinstance(data, dict) else {}
    code = str(data.get("code") or "")
    away = bool(data.get("away"))
    with db() as conn:
        d = conn.execute("SELECT * FROM doubles_matches WHERE code = ?", (code,)).fetchone()
        mine = (conn.execute("SELECT team FROM doubles_players WHERE match_id = ? AND username = ?", (d["id"], me)).fetchone()
                if d is not None else None)
        if d is None or mine is None:
            emit("doubles_gone", {})
            return
        doubles_touch(conn, d["id"], me)
        state = doubles_state(conn, d, me)
        chat = doubles_chat_history(conn, d["id"], mine["team"])
    join_room("doubles-" + code)
    with _rt_lock:
        _dbl_rooms.setdefault(code, {})[request.sid] = me
        hidden = _dbl_hidden.setdefault((code, me), set())
        if away:
            hidden.add(request.sid)
        else:
            hidden.discard(request.sid)
        _dbl_keys[(code, request.sid)] = _state_fingerprint(state)
    emit("state", state)
    emit("doubles_chat_history", {"messages": chat})
    _apply_doubles_away(code, me)


@socketio.on("join_lobby")
def on_join_lobby(data):
    me = _current_or_logout()
    if me is None:
        return
    data = data if isinstance(data, dict) else {}
    code = str(data.get("code") or "")
    now = time.time()
    with db() as conn:
        payload = lobby_payload(conn, code, me, now)
    if payload is None:
        emit("lobby_closed", {})
        return
    join_room("lobby-" + code)
    with _rt_lock:
        _lobby_rooms.setdefault(code, {})[request.sid] = me
        _lobby_keys[(code, request.sid)] = _lobby_fingerprint(payload)
    emit("lobby", payload)


@socketio.on("away")
def on_away(data):
    me = _current_or_logout()
    if me is None:
        return
    data = data if isinstance(data, dict) else {}
    code = str(data.get("code") or "")
    with _rt_lock:
        if _duel_rooms.get(code, {}).get(request.sid) != me:
            return
        hidden = _duel_hidden.setdefault((code, me), set())
        if bool(data.get("away")):
            hidden.add(request.sid)
        else:
            hidden.discard(request.sid)
    _apply_away(code, me)


@socketio.on("doubles_away")
def on_doubles_away(data):
    """The doubles screen reports its tab going hidden / visible (same as "away" for 1v1)."""
    me = _current_or_logout()
    if me is None:
        return
    data = data if isinstance(data, dict) else {}
    code = str(data.get("code") or "")
    with _rt_lock:
        if _dbl_rooms.get(code, {}).get(request.sid) != me:
            return
        hidden = _dbl_hidden.setdefault((code, me), set())
        if bool(data.get("away")):
            hidden.add(request.sid)
        else:
            hidden.discard(request.sid)
    _apply_doubles_away(code, me)


@socketio.on("ping")
def on_ping(data=None):
    """Presence heartbeat from presence.js (only while the tab is visible)."""
    _socket_me()


@socketio.on("sync")
def on_sync(data=None):
    me = _current_or_logout()
    if me is not None:
        _push_user_snapshot(me)


def kick_user(me):
    """Drop every open socket of this player (logout, ban, delete)."""
    with _rt_lock:
        sids = list(_user_sids.get(me, ()))
    for sid in sids:
        try:
            socketio.server.disconnect(sid, namespace="/")
        except Exception:
            pass


def _tick_duels():
    with _rt_lock:
        rooms = {code: dict(members) for code, members in _duel_rooms.items()}
    for code, members in rooms.items():
        gone, out, finished = [], [], False
        try:
            with db() as conn:
                d = conn.execute("SELECT * FROM lobbies WHERE code = ?", (code,)).fetchone()
                if d is None:
                    gone = list(members)
                    members = {}
                else:
                    keep = {}
                    for sid, me in members.items():
                        if me in (d["host_id"], d["guest_id"]):
                            keep[sid] = me
                        else:
                            gone.append(sid)
                    members = keep
                    if members:
                        for me in set(members.values()):
                            touch(conn, d, me, min_interval=5)
                            mark_user_seen(conn, me)
                        d = advance(conn, code)
                        finished = d["status"] == "finished"
                        for sid, me in members.items():
                            out.append((sid, build_state(conn, d, me)))
        except Exception:
            app.logger.exception("duel realtime tick failed for %s", code)
            continue
        for sid in gone:
            socketio.emit("duel_gone", {}, to=sid)
            _drop_duel_sid(code, sid)
        for sid, state in out:
            fp = _state_fingerprint(state)
            with _rt_lock:
                if _duel_keys.get((code, sid)) == fp:
                    continue
                _duel_keys[(code, sid)] = fp
            socketio.emit("state", state, to=sid)
        if finished:
            _drop_duel_room(code)
        elif not members:
            with _rt_lock:
                if not _duel_rooms.get(code):
                    _duel_rooms.pop(code, None)


def _tick_doubles():
    """Same job as _tick_duels for the doubles matches that have a page open: move the match by the clock, keep the
    players' heartbeats, and push each player their own state when it changed."""
    with _rt_lock:
        rooms = {code: dict(members) for code, members in _dbl_rooms.items()}
    for code, members in rooms.items():
        gone, out, finished = [], [], False
        try:
            with db() as conn:
                d = conn.execute("SELECT * FROM doubles_matches WHERE code = ?", (code,)).fetchone()
                if d is None:
                    gone = list(members)
                    members = {}
                else:
                    names = {r["username"] for r in conn.execute(
                        "SELECT username FROM doubles_players WHERE match_id = ?", (d["id"],))}
                    keep = {}
                    for sid, me in members.items():
                        if me in names:
                            keep[sid] = me
                        else:
                            gone.append(sid)
                    members = keep
                    if members:
                        for me in set(members.values()):
                            doubles_touch(conn, d["id"], me, min_interval=5)
                            mark_user_seen(conn, me)
                        d = doubles_advance(conn, code)
                        finished = d["status"] == "finished"
                        for sid, me in members.items():
                            out.append((sid, doubles_state(conn, d, me)))
        except Exception:
            app.logger.exception("doubles realtime tick failed for %s", code)
            continue
        for sid in gone:
            socketio.emit("doubles_gone", {}, to=sid)
            with _rt_lock:
                (_dbl_rooms.get(code) or {}).pop(sid, None)
                _dbl_keys.pop((code, sid), None)
                _forget_dbl_hidden(code, sid)
        for sid, state in out:
            fp = _state_fingerprint(state)
            with _rt_lock:
                if _dbl_keys.get((code, sid)) == fp:
                    continue
                _dbl_keys[(code, sid)] = fp
            socketio.emit("state", state, to=sid)
        if finished or not members:
            with _rt_lock:
                if finished:
                    for sid in list(_dbl_rooms.get(code, {})):
                        _dbl_keys.pop((code, sid), None)
                    _dbl_rooms.pop(code, None)
                    _forget_dbl_hidden(code)
                elif not _dbl_rooms.get(code):
                    _dbl_rooms.pop(code, None)


def _tick_lobbies():
    with _rt_lock:
        rooms = {code: dict(members) for code, members in _lobby_rooms.items()}
    for code, members in rooms.items():
        gone, out, terminal = [], [], False
        try:
            with db() as conn:
                for sid, me in members.items():
                    payload = lobby_payload(conn, code, me, time.time(), touch_interval=5)
                    if payload is None:
                        gone.append(sid)
                    else:
                        mark_user_seen(conn, me)
                        out.append((sid, payload))
                        if payload.get("status") in ("playing", "finished", "closed"):
                            terminal = True
        except Exception:
            app.logger.exception("lobby realtime tick failed for %s", code)
            continue
        for sid in gone:
            socketio.emit("lobby_closed", {}, to=sid)
            _drop_lobby_sid(code, sid)
        for sid, payload in out:
            fp = _lobby_fingerprint(payload)
            with _rt_lock:
                if _lobby_keys.get((code, sid)) == fp:
                    continue
                _lobby_keys[(code, sid)] = fp
            socketio.emit("lobby", payload, to=sid)
        if terminal:
            _drop_lobby_room(code)
        elif not members:
            with _rt_lock:
                if not _lobby_rooms.get(code):
                    _lobby_rooms.pop(code, None)


def _tick_users(do_invites, do_unread):
    with _rt_lock:
        users = list(_user_sids)
    now = time.time()
    for me in users:
        payload = count = None
        try:
            with db() as conn:
                mark_user_seen(conn, me)
                if do_invites:
                    payload = pending_invites_payload(conn, me, now)
                if do_unread:
                    count = unread_count(conn, me)
        except Exception:
            app.logger.exception("user realtime tick failed for %s", me)
            continue
        if do_invites:
            fp = _invites_fingerprint(payload)
            with _rt_lock:
                changed = _invite_keys.get(me) != fp
                if changed:
                    _invite_keys[me] = fp
            if changed:
                socketio.emit("invites", payload, to="user-" + me)
        if do_unread:
            with _rt_lock:
                changed = _unread_last.get(me) != count
                if changed:
                    _unread_last[me] = count
            if changed:
                socketio.emit("unread", {"unread": count}, to="user-" + me)


def _realtime_loop():
    tick = 0
    while True:
        try:
            # build_state() uses url_for() for question images; give the loop a request
            # context so Flask can build those paths (there is no browser request here).
            with app.test_request_context("/"):
                _tick_duels()
                _tick_doubles()
                _tick_lobbies()
                _tick_users(do_invites=(tick % 2 == 0), do_unread=(tick % 10 == 0))
        except Exception:
            app.logger.exception("realtime loop failed")
        tick += 1
        socketio.sleep(0.5)


def _start_realtime():
    global _rt_started
    with _rt_lock:
        if _rt_started:
            return
        _rt_started = True
    socketio.start_background_task(_realtime_loop)


# ---------------------------------------------------------------- admin
# Everything under /admin. Only users with is_admin = 1 (set by make_admin.py) get in;
# anybody else logged in gets a plain "not found", so the page's existence isn't revealed.
FLAG_KINDS = ("tab_away", "fast_answers", "steady_pace", "report")
FLAG_STATUSES = ("new", "reviewed", "dismissed")
PLAYER_LIMIT = 100         # rows on the overview


def csrf_token():
    """A secret that every admin form sends back. A page on another site can't
    know it, so it can't make a logged-in admin ban or delete somebody."""
    if "csrf" not in session:
        session["csrf"] = secrets.token_hex(16)
    return session["csrf"]


def verify_csrf():
    expected = session.get("csrf")
    if not expected or not hmac.compare_digest(request.form.get("csrf", ""), expected):
        abort(400)


def admin_required(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        if "username" not in session:
            return redirect(url_for("login"))
        if not g.get("is_admin"):          # set for every request by check_account()
            abort(404)
        return f(*args, **kwargs)
    return wrapper


def log_admin(conn, action, target, reason=None):
    conn.execute("INSERT INTO admin_log (admin, action, target, reason) VALUES (?, ?, ?, ?)",
                 (session["username"], action, target, reason))


def back_to_player(username):
    return redirect(url_for("admin_player", username=username))


def flag_filters(args):
    """WHERE clause for the flags overview, from the query string. Every value is
    checked against a fixed list, so nothing the browser sends goes into the SQL."""
    kind, status = args.get("kind", "all"), args.get("status", "new")
    days, name = args.get("days", "all"), args.get("q", "").strip()[:20]
    where, params = ["1 = 1"], []
    if kind in FLAG_KINDS:
        where.append("f.kind = ?"); params.append(kind)
    else:
        kind = "all"
    if status in FLAG_STATUSES:
        where.append("f.status = ?"); params.append(status)
    else:
        status = "all"
    if days in ("1", "7", "30"):
        where.append("f.created_at >= datetime('now', ?)"); params.append(f"-{days} days")
    else:
        days = "all"
    if name:
        where.append("instr(lower(f.username), lower(?)) > 0"); params.append(name)
    return " AND ".join(where), params, {"kind": kind, "status": status, "days": days, "q": name}


@app.route("/admin")
@admin_required
def admin_home():
    """Flagged players, one row each (fast-answer flags repeat after every duel, so the
    raw table is noisy). Players with more kinds of flags, then more flags, come first."""
    where, params, filters = flag_filters(request.args)
    with db() as conn:
        players = conn.execute(f"""
            SELECT f.username,
                   COUNT(*) AS total,
                   SUM(f.kind = 'tab_away')     AS tab_away,
                   SUM(f.kind = 'fast_answers') AS fast_answers,
                   SUM(f.kind = 'steady_pace')  AS steady_pace,
                   SUM(f.kind = 'report')       AS reports,
                   COUNT(DISTINCT CASE WHEN f.kind = 'report' THEN f.reporter END) AS reporters,
                   ((SUM(f.kind = 'tab_away') > 0) + (SUM(f.kind = 'fast_answers') > 0)
                    + (SUM(f.kind = 'steady_pace') > 0) + (SUM(f.kind = 'report') > 0)) AS kinds,
                   SUM(f.status = 'new')        AS unreviewed,
                   MAX(f.created_at)            AS last_flag,
                   COALESCE(MAX(u.banned), 0)   AS banned,
                   MAX(u.username IS NULL)      AS deleted
            FROM cheat_flags f LEFT JOIN users u ON u.username = f.username
            WHERE {where}
            GROUP BY f.username
            ORDER BY kinds DESC, total DESC, last_flag DESC
            LIMIT {PLAYER_LIMIT}""", params).fetchall()
        one = lambda sql: conn.execute(sql).fetchone()[0]
        summary = {
            "new_flags": one("SELECT COUNT(*) FROM cheat_flags WHERE status = 'new'"),
            "new_reports": one("SELECT COUNT(*) FROM cheat_flags WHERE status = 'new' AND kind = 'report'"),
            "new_question_reports": one("SELECT COUNT(*) FROM question_reports WHERE status = 'new'"),
            "new_doubles_reports": one("SELECT COUNT(*) FROM doubles_reports WHERE status = 'new'"),
            "flagged_week": one("SELECT COUNT(DISTINCT username) FROM cheat_flags "
                                "WHERE created_at >= datetime('now', '-7 days')"),
            "banned": one("SELECT COUNT(*) FROM users WHERE banned = 1"),
        }
        doubles_reports = conn.execute(
            """SELECT r.id, r.target, r.reporter, r.relation, r.reason, r.status, r.created_at, m.code
               FROM doubles_reports r LEFT JOIN doubles_matches m ON m.id = r.match_id
               ORDER BY (r.status = 'new') DESC, r.id DESC LIMIT 50""").fetchall()
    return render_template("admin.html", players=players, summary=summary, filters=filters,
                           kinds=FLAG_KINDS, statuses=FLAG_STATUSES, limit=PLAYER_LIMIT,
                           doubles_reports=doubles_reports, reason_names=DOUBLES_REASON_NAMES)


@app.route("/admin/questions")
@admin_required
def admin_questions():
    """Questions players flagged from the result page, grouped by question so one bad answer
    key shows up as one row with all its reporters. New reports first, then the most reported."""
    status = request.args.get("status", "new")
    if status not in FLAG_STATUSES:
        status = "all"
    where, params = "", []
    if status != "all":
        where, params = "WHERE r.status = ?", [status]
    with db() as conn:
        rows = conn.execute(f"""
            SELECT q.id AS question_id, q.subject, q.chapter, q.grade, q.image_path, q.correct_option,
                   q.answer_type, q.level,
                   COUNT(*)                     AS reports,
                   COUNT(DISTINCT r.username)   AS reporters,
                   SUM(r.status = 'new')        AS unreviewed,
                   MAX(r.created_at)            AS last_report,
                   GROUP_CONCAT(DISTINCT r.username) AS who
            FROM question_reports r JOIN questions q ON q.id = r.question_id
            {where}
            GROUP BY q.id
            ORDER BY unreviewed DESC, reports DESC, last_report DESC
            LIMIT 200""", params).fetchall()
        one = lambda sql: conn.execute(sql).fetchone()[0]
        summary = {
            "new": one("SELECT COUNT(*) FROM question_reports WHERE status = 'new'"),
            "questions": one("SELECT COUNT(DISTINCT question_id) FROM question_reports"),
            "all": one("SELECT COUNT(*) FROM question_reports"),
        }
    rows = [dict(r, key_text=advanced.pretty_key(r["answer_type"], r["correct_option"])) for r in rows]
    return render_template("admin_questions.html", rows=rows, summary=summary,
                           status=status, statuses=FLAG_STATUSES)


@app.route("/admin/questions/<int:qid>/review", methods=["POST"])
@admin_required
def admin_question_review(qid):
    """Mark every new report on one question as reviewed or dismissed (the admin's verdict)."""
    verify_csrf()
    action = request.form.get("action", "reviewed")
    if action not in ("reviewed", "dismissed"):
        abort(400)
    with db() as conn:
        cur = conn.execute("UPDATE question_reports SET status = ?, reviewed_by = ?, "
                           "reviewed_at = CURRENT_TIMESTAMP WHERE question_id = ? AND status = 'new'",
                           (action, session["username"], qid))
        if cur.rowcount:
            log_admin(conn, "review_question", str(qid), action)
            flash(f"Question {qid}: {cur.rowcount} report(s) marked {action}.")
        else:
            flash(f"Question {qid} has no new reports.")
    return redirect(url_for("admin_questions", status=request.args.get("status", "new")))


@app.route("/admin/questions/<int:qid>/answer", methods=["POST"])
@admin_required
def admin_question_answer(qid):
    """Fix a wrong answer key. Refused while the question is in a duel that is still playing,
    because the reveal reads correct_option live and a change would move the point."""
    verify_csrf()
    with db() as conn:
        q = conn.execute("SELECT correct_option, answer_type FROM questions WHERE id = ?", (qid,)).fetchone()
        if q is None:
            abort(404)
        atype = request.form.get("answer_type") or q["answer_type"]
        text = request.form.get("answer")
        if text is None:                                   # the old form: one radio button, a to d
            text = request.form.get("correct_option", "")
        try:
            key = advanced.clean_key(atype, text)
        except ValueError as e:
            flash(f"Question {qid}: {e}. Examples: B, A or B, A C D, 8, 1.70 to 1.75.")
            return redirect(url_for("admin_questions", status=request.args.get("status", "new")))
        busy = conn.execute("SELECT 1 FROM lobbies WHERE status = 'playing' "
                            f"AND ? IN ({QUESTION_COLS}) LIMIT 1", (qid,)).fetchone()
        daily = conn.execute("SELECT 1 FROM daily_challenges WHERE question_id = ? AND day >= ?",
                             (qid, datetime.now(IST).date().isoformat())).fetchone()
        now_plain = atype == "single" and len(key) == 1
        if busy:
            flash(f"Question {qid} is in a duel that is still playing. Try again after it ends.")
        elif daily and not now_plain:
            flash(f"Question {qid} is today's (or a future) daily challenge, which only takes a single A-D answer.")
        elif q["correct_option"] == key and q["answer_type"] == atype:
            flash(f"Question {qid} already has answer {advanced.pretty_key(atype, key)}.")
        else:
            conn.execute("UPDATE questions SET correct_option = ?, answer_type = ? WHERE id = ?", (key, atype, qid))
            log_admin(conn, "fix_question_answer", str(qid), f"{q['answer_type']} {q['correct_option']} -> {atype} {key}")
            flash(f"Question {qid}: answer changed from {advanced.pretty_key(q['answer_type'], q['correct_option'])} "
                  f"to {advanced.pretty_key(atype, key)}.")
    return redirect(url_for("admin_questions", status=request.args.get("status", "new")))


@app.route("/admin/player/<username>")
@admin_required
def admin_player(username):
    status = request.args.get("status", "all")
    with db() as conn:
        user = conn.execute("SELECT username, grade, xp, is_admin, banned, ban_reason, banned_at, "
                            "banned_by FROM users WHERE username = ?", (username,)).fetchone()
        has_flags = (conn.execute("SELECT 1 FROM cheat_flags WHERE username = ? OR reporter = ?",
                                  (username, username)).fetchone()
                     or conn.execute("SELECT 1 FROM doubles_reports WHERE target = ? OR reporter = ?",
                                     (username, username)).fetchone())
        if user is None and not has_flags:
            abort(404)                     # (a deleted user still shows if they have flags)
        st = conn.execute(
            """SELECT COUNT(*) AS played,
                      COALESCE(SUM(winner = :u), 0) AS wins,
                      COALESCE(SUM(winner IS NULL), 0) AS draws,
                      COALESCE(SUM(reason = 'forfeit'), 0) AS forfeits
               FROM duels WHERE host = :u OR guest = :u""", {"u": username}).fetchone()
        stats = {"played": st["played"], "wins": st["wins"], "draws": st["draws"],
                 "losses": st["played"] - st["wins"] - st["draws"], "forfeits": st["forfeits"]}
        times = [r["seconds"] for r in conn.execute(
            "SELECT seconds FROM answer_times WHERE username = ? AND is_correct = 1 "
            "ORDER BY id DESC LIMIT 50", (username,))]
        speed = None
        if times:
            fast = sum(1 for t in times if t < FAST_SECONDS)
            speed = {"n": len(times), "avg": round(sum(times) / len(times), 1), "fast": fast,
                     "share": round(100 * fast / len(times))}
        duels = conn.execute(
            "SELECT lobby_id, code, host, guest, host_score, guest_score, winner, reason, finished_at "
            "FROM duels WHERE host = ? OR guest = ? ORDER BY id DESC LIMIT 15",
            (username, username)).fetchall()
        flag_sql = ("SELECT id, kind, q_no, lobby_id, detail, reporter, status, reviewed_by, "
                    "reviewed_at, created_at FROM cheat_flags WHERE username = ?")
        flag_params = [username]
        if status in FLAG_STATUSES:
            flag_sql += " AND status = ?"; flag_params.append(status)
        else:
            status = "all"
        flags = conn.execute(flag_sql + " ORDER BY id DESC LIMIT 200", flag_params).fetchall()
        flag_counts = conn.execute(
            "SELECT kind, COUNT(*) AS n, SUM(status = 'new') AS new FROM cheat_flags "
            "WHERE username = ? GROUP BY kind", (username,)).fetchall()
        # who THIS player reports (someone who reports everybody is worth knowing about)
        reports_made = conn.execute(
            "SELECT username, lobby_id, status, created_at FROM cheat_flags "
            "WHERE kind = 'report' AND reporter = ? ORDER BY id DESC LIMIT 20", (username,)).fetchall()
        reports_made_total = conn.execute(
            "SELECT COUNT(*) FROM cheat_flags WHERE kind = 'report' AND reporter = ?",
            (username,)).fetchone()[0]
        actions = conn.execute("SELECT admin, action, reason, created_at FROM admin_log "
                               "WHERE target = ? ORDER BY id DESC LIMIT 20", (username,)).fetchall()
        doubles_reports = conn.execute(
            """SELECT r.id, r.reporter, r.relation, r.reason, r.status, r.reviewed_by, r.reviewed_at, r.created_at, m.code
               FROM doubles_reports r LEFT JOIN doubles_matches m ON m.id = r.match_id
               WHERE r.target = ? ORDER BY r.id DESC LIMIT 100""", (username,)).fetchall()
        doubles_reports_made = conn.execute("SELECT COUNT(*) FROM doubles_reports WHERE reporter = ?",
                                            (username,)).fetchone()[0]
        ratings = rating_summary(conn, username) if user is not None else []
        # raw counts: admins see every follow, including ones with banned players
        follows = {"followers": conn.execute("SELECT COUNT(*) FROM follows WHERE followee = ?",
                                             (username,)).fetchone()[0],
                   "following": conn.execute("SELECT COUNT(*) FROM follows WHERE follower = ?",
                                             (username,)).fetchone()[0]}
    return render_template("admin_player.html", username=username, user=user, stats=stats,
                           follows=follows,
                           speed=speed, fast_seconds=FAST_SECONDS, duels=duels, flags=flags,
                           flag_counts=flag_counts, status=status, statuses=FLAG_STATUSES,
                           reports_made=reports_made, reports_made_total=reports_made_total,
                           actions=actions, is_me=username == session["username"],
                           doubles_reports=doubles_reports, doubles_reports_made=doubles_reports_made,
                           reason_names=DOUBLES_REASON_NAMES,
                           ratings=ratings,
                           subjects=SUBJECTS, elo_floor=ELO_FLOOR)


@app.route("/admin/player/<username>/xp", methods=["POST"])
@admin_required
def admin_set_xp(username):
    """Testing tool: set a player's all-time XP to an exact number (admins may do it to themselves).
    This week's league XP moves by the same amount (never below 0)."""
    verify_csrf()
    try:
        new = int(request.form.get("xp", "").strip())
    except ValueError:
        new = -1
    if not 0 <= new <= 10_000_000:
        flash("XP must be a whole number from 0 to 10,000,000.")
        return back_to_player(username)
    with db() as conn:
        league_tick(conn)
        u = conn.execute("SELECT xp, league_xp FROM users WHERE username = ?", (username,)).fetchone()
        if u is None:
            abort(404)
        delta = new - (u["xp"] or 0)
        conn.execute("UPDATE users SET xp = ?, league_xp = MAX(0, league_xp + ?) WHERE username = ?",
                     (new, delta, username))
        log_admin(conn, "set_xp", username, f"{u['xp']} -> {new}")
    flash(f"{username}'s XP is now {new}.")
    return back_to_player(username)


@app.route("/admin/player/<username>/elo", methods=["POST"])
@admin_required
def admin_set_elo(username):
    """Testing tool: set a player's Elo rating in one subject (admins may do it to themselves).
    Their rated-duel count is raised to ELO_RANKED_AFTER if lower, so the rating and tier show."""
    verify_csrf()
    subject = request.form.get("subject", "")
    try:
        new = float(request.form.get("rating", "").strip())
    except ValueError:
        new = -1
    if subject not in SUBJECTS or not ELO_FLOOR <= new <= 5000:
        flash(f"Pick a subject and a rating from {ELO_FLOOR} to 5000.")
        return back_to_player(username)
    with db() as conn:
        if conn.execute("SELECT 1 FROM users WHERE username = ?", (username,)).fetchone() is None:
            abort(404)
        old, games = get_rating(conn, username, subject)
        conn.execute("INSERT INTO ratings (username, subject, rating, games) VALUES (?, ?, ?, ?) "
                     "ON CONFLICT (username, subject) DO UPDATE SET rating = excluded.rating, "
                     "games = excluded.games", (username, subject, new, max(games, ELO_RANKED_AFTER)))
        log_admin(conn, "set_elo", username, f"{subject}: {round(old)} -> {round(new)}")
    flash(f"{username}'s {subject} rating is now {round(new)}.")
    return back_to_player(username)


@app.route("/admin/player/<username>/ban", methods=["POST"])
@admin_required
def admin_ban(username):
    verify_csrf()
    reason = request.form.get("reason", "").strip()
    if not 3 <= len(reason) <= 200:
        flash("Write a reason for the ban (3 to 200 characters).")
        return back_to_player(username)
    me = session["username"]
    with db() as conn:
        user = conn.execute("SELECT is_admin, banned FROM users WHERE username = ?",
                            (username,)).fetchone()
        if user is None:
            abort(404)
        if username == me or user["is_admin"]:
            flash("Admins can't be banned. Remove their admin rights with make_admin.py first.")
        elif user["banned"]:
            flash(f"{username} is already banned.")
        else:
            conn.execute("UPDATE users SET banned = 1, ban_reason = ?, banned_at = CURRENT_TIMESTAMP, "
                         "banned_by = ? WHERE username = ?", (reason, me, username))
            # nobody should be matched into a lobby the banned player is waiting in.
            # (A duel in progress needs nothing: their requests stop, so they forfeit.)
            conn.execute("DELETE FROM lobbies WHERE host_id = ? AND status = 'waiting'", (username,))
            log_admin(conn, "ban", username, reason)
            flash(f"{username} is banned.")
    kick_user(username)
    return back_to_player(username)


@app.route("/admin/player/<username>/unban", methods=["POST"])
@admin_required
def admin_unban(username):
    verify_csrf()
    with db() as conn:
        cur = conn.execute("UPDATE users SET banned = 0, ban_reason = NULL, banned_at = NULL, "
                           "banned_by = NULL WHERE username = ? AND banned = 1", (username,))
        if cur.rowcount == 1:
            log_admin(conn, "unban", username)
            flash(f"{username} is unbanned.")
        else:
            flash(f"{username} isn't banned.")
    return back_to_player(username)


@app.route("/admin/player/<username>/delete", methods=["POST"])
@admin_required
def admin_delete(username):
    """Permanent. Lobbies the user hosted go with them (foreign-key cascade); the duel
    history, flags and answer times stay, because they only keep the name as text."""
    verify_csrf()
    if request.form.get("confirm", "").strip() != username:
        flash("Type the username exactly to confirm the delete.")
        return back_to_player(username)
    reason = request.form.get("reason", "").strip()[:200] or None
    with db() as conn:
        user = conn.execute("SELECT is_admin FROM users WHERE username = ?", (username,)).fetchone()
        if user is None:
            abort(404)
        if username == session["username"] or user["is_admin"]:
            flash("Admins can't be deleted. Remove their admin rights with make_admin.py first.")
            return back_to_player(username)
        conn.execute("DELETE FROM users WHERE username = ?", (username,))
        log_admin(conn, "delete_user", username, reason)
    kick_user(username)
    flash(f"{username} was deleted.")
    return redirect(url_for("admin_home"))


@app.route("/admin/player/<username>/review", methods=["POST"])
@admin_required
def admin_review(username):
    """Mark flags as reviewed or dismissed: the ticked ones (ids), else all the new ones."""
    verify_csrf()
    action = request.form.get("action", "reviewed")
    if action not in ("reviewed", "dismissed"):
        abort(400)
    ids = [int(x) for x in request.form.getlist("ids") if x.isdigit()][:200]
    sql = ("UPDATE cheat_flags SET status = ?, reviewed_by = ?, reviewed_at = CURRENT_TIMESTAMP "
           "WHERE username = ?")
    params = [action, session["username"], username]
    if ids:
        sql += f" AND id IN ({','.join('?' * len(ids))})"; params += ids
    else:
        sql += " AND status = 'new'"
    with db() as conn:
        cur = conn.execute(sql, params)
        if cur.rowcount:
            log_admin(conn, "review_flags", username, f"{cur.rowcount} flag(s) marked {action}")
            flash(f"{cur.rowcount} flag(s) marked {action}.")
        else:
            flash("Nothing to update.")
    return back_to_player(username)


@app.route("/admin/player/<username>/doubles-review", methods=["POST"])
@admin_required
def admin_doubles_review(username):
    """Mark doubles reports about this player as reviewed or dismissed: the ticked ones (ids), else all the new ones."""
    verify_csrf()
    action = request.form.get("action", "reviewed")
    if action not in ("reviewed", "dismissed"):
        abort(400)
    ids = [int(x) for x in request.form.getlist("ids") if x.isdigit()][:200]
    sql = ("UPDATE doubles_reports SET status = ?, reviewed_by = ?, reviewed_at = CURRENT_TIMESTAMP "
           "WHERE target = ?")
    params = [action, session["username"], username]
    if ids:
        sql += f" AND id IN ({','.join('?' * len(ids))})"; params += ids
    else:
        sql += " AND status = 'new'"
    with db() as conn:
        cur = conn.execute(sql, params)
        if cur.rowcount:
            log_admin(conn, "review_doubles_reports", username, f"{cur.rowcount} doubles report(s) marked {action}")
            flash(f"{cur.rowcount} doubles report(s) marked {action}.")
        else:
            flash("Nothing to update.")
    return back_to_player(username)


def duel_detail(conn, lobby_id):
    """Everything known about one duel. While its lobby still exists (about a day) that
    includes the questions and every answer; after that only the saved summary is left."""
    d = conn.execute("SELECT * FROM lobbies WHERE id = ?", (lobby_id,)).fetchone()
    rec = conn.execute("SELECT * FROM duels WHERE lobby_id = ?", (lobby_id,)).fetchone()
    if d is None and rec is None:
        return None
    out = {"lobby_id": lobby_id, "lobby_exists": d is not None, "questions": [],
           "flags": conn.execute("SELECT id, kind, q_no, username, reporter, detail, status, "
                                 "created_at FROM cheat_flags WHERE lobby_id = ? ORDER BY id",
                                 (lobby_id,)).fetchall()}
    if d is not None:
        host, guest = d["host_id"], d["guest_id"]
        host_score, guest_score = scores(d, host) if host else (0, 0)
        out.update(code=d["code"], host=host, guest=guest, subject=d["subject"],
                   syllabus=d["syllabus"], num_questions=d["num_questions"], status=d["status"],
                   reason=d["finish_reason"], winner=d["winner"], host_score=host_score,
                   guest_score=guest_score, when=d["created_at"])
        for i in range(1, min(d["cur_q"], MAX_SLOTS) + 1):
            if d[f"q{i}_id"] is None:
                continue
            q = conn.execute("SELECT image_path, correct_option, answer_type FROM questions WHERE id = ?",
                             (d[f"q{i}_id"],)).fetchone()
            answers = conn.execute(
                """SELECT a.username, a.choice, a.is_correct, t.seconds
                   FROM answers a LEFT JOIN answer_times t
                        ON t.lobby_id = a.lobby_id AND t.q_no = a.q_no AND t.username = a.username
                   WHERE a.lobby_id = ? AND a.q_no = ? ORDER BY a.answered_at""",
                (lobby_id, i)).fetchall()
            out["questions"].append({
                "slot": i, "image": q["image_path"] if q else None,
                "correct": advanced.pretty_key(q["answer_type"], q["correct_option"]) if q else None,
                "winner": d[f"w{i}_id"], "skipped": bool(d[f"sk{i}"]),
                "answers": [dict(a, choice=advanced.pretty_choice(q["answer_type"] if q else "single", a["choice"]))
                            for a in answers]})
    else:
        out.update(code=rec["code"], host=rec["host"], guest=rec["guest"], subject=rec["subject"],
                   syllabus=rec["syllabus"], num_questions=rec["num_questions"], status="finished",
                   reason=rec["reason"], winner=rec["winner"], host_score=rec["host_score"],
                   guest_score=rec["guest_score"], when=rec["finished_at"])
    if rec is not None:
        out.update(host_xp=rec["host_xp"], guest_xp=rec["guest_xp"])
    return out


@app.route("/admin/duel")
@admin_required
def admin_duel():
    """Look a duel up by lobby code (?code=0042) or by id (?lobby_id=17, which is what the
    flags link to). Codes are only 4 digits and get reused, so a code can match several
    duels: the live lobby with that code is shown, and the older ones are listed."""
    code = request.args.get("code", "").strip()
    lobby_id = request.args.get("lobby_id", "").strip()
    error, past, detail = None, [], None
    with db() as conn:
        if code:
            if not code.isdigit() or len(code) > 4:
                error = "Lobby codes are 4 digits."
            else:
                code = code.zfill(4)
                live = conn.execute("SELECT id FROM lobbies WHERE code = ?", (code,)).fetchone()
                past = conn.execute(
                    "SELECT lobby_id, host, guest, host_score, guest_score, winner, reason, finished_at "
                    "FROM duels WHERE code = ? ORDER BY id DESC LIMIT 20", (code,)).fetchall()
                if live:
                    lobby_id = str(live["id"])
                    past = [p for p in past if p["lobby_id"] != live["id"]]
                elif len(past) == 1:
                    lobby_id = str(past[0]["lobby_id"])
                elif not past:
                    error = f"No duel found with code {code}."
        if lobby_id:
            if lobby_id.isdigit():
                detail = duel_detail(conn, int(lobby_id))
            if detail is None and error is None:
                error = "Duel not found."
    return render_template("admin_duel.html", code=code, past=past, detail=detail, error=error)


@app.route("/admin/log")
@admin_required
def admin_log_page():
    target = request.args.get("target", "").strip()
    with db() as conn:
        rows = conn.execute(
            "SELECT admin, action, target, reason, created_at FROM admin_log "
            + ("WHERE target = ? " if target else "") + "ORDER BY id DESC LIMIT 200",
            (target,) if target else ()).fetchall()
    return render_template("admin_log.html", rows=rows, target=target)


@app.route("/admin/leagues")
@admin_required
def admin_leagues():
    """The five leagues: which are open, how many players each has, and the button that
    opens the NEXT one."""
    with db() as conn:
        league_tick(conn)
        info = league_info(conn)
        counts = {r["league"]: r["n"] for r in conn.execute(
            "SELECT league, COUNT(*) AS n FROM users WHERE banned = 0 AND is_bot = 0 AND is_guest = 0 GROUP BY league")}
        leagues = [{**dict(r), "players": counts.get(r["tier"], 0)} for r in conn.execute(
            "SELECT tier, name, unlocked, unlocked_at, unlocked_by FROM leagues ORDER BY tier")]
    next_tier = next((l["tier"] for l in leagues if not l["unlocked"]), None)
    return render_template("admin_leagues.html", leagues=leagues, next_tier=next_tier, info=info,
                           promote_pct=round(LEAGUE_PROMOTE_SHARE * 100),
                           demote_pct=round(LEAGUE_DEMOTE_SHARE * 100), min_active=LEAGUE_MIN_ACTIVE)


@app.route("/admin/leagues/unlock", methods=["POST"])
@admin_required
def admin_unlock_league():
    """Open the next league. Only the next one in order can be opened (the form sends its
    tier, so a double click or an old page can't open two), and it can't be closed again."""
    verify_csrf()
    try:
        tier = int(request.form.get("tier", ""))
    except ValueError:
        abort(400)
    with db() as conn:
        league_tick(conn)
        nxt = conn.execute("SELECT tier, name FROM leagues WHERE unlocked = 0 ORDER BY tier LIMIT 1").fetchone()
        if nxt is None:
            flash("All five leagues are already open.")
        elif nxt["tier"] != tier:
            flash(f"{nxt['name']} is the next league to open. Nothing was changed.")
        else:
            try:
                conn.execute("UPDATE leagues SET unlocked = 1, unlocked_at = CURRENT_TIMESTAMP, "
                             "unlocked_by = ? WHERE tier = ? AND unlocked = 0", (session["username"], tier))
            except sqlite3.IntegrityError:                  # the database's own safety net said no
                flash("That league can't be opened right now.")
            else:
                log_admin(conn, "unlock_league", nxt["name"])
                flash(f"{nxt['name']} is open. The first players move into it when this league week ends.")
    return redirect(url_for("admin_leagues"))

@app.route("/admin/waitlist.csv")
@admin_required
def admin_waitlist_csv():
    """The waitlist as a CSV file (email, class, when). A cell that starts with = + - @ gets a quote in front, so a
    spreadsheet never runs it as a formula."""
    with db() as conn:
        conn.execute(WAITLIST_SQL)
        rows = conn.execute("SELECT email, grade, created_at FROM waitlist ORDER BY id").fetchall()

    def safe(v):
        v = "" if v is None else str(v)
        return "'" + v if v[:1] in ("=", "+", "-", "@") else v
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["email", "class", "joined_at_utc"])
    for r in rows:
        w.writerow([safe(r["email"]), safe(r["grade"]), r["created_at"]])
    return Response(out.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": "attachment; filename=waitlist.csv"})


@app.route("/favicon.ico")
def favicon():
    return app.send_static_file("favicon.png")

if __name__ == "__main__":
    check_schema()
    _start_realtime()
    # debug=True is fine on localhost. Turn it OFF before sharing the site
    # through a tunnel or hosting it: debug mode lets visitors run code.
    # One process only: the rooms and the realtime loop live in memory.
    socketio.run(app, host="127.0.0.1", port=5000, debug=False,
                 allow_unsafe_werkzeug=True)