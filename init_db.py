import os
import sqlite3
import sys

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
conn = sqlite3.connect(os.path.join(BASE_DIR, "duel.db"))
conn.execute("PRAGMA foreign_keys = ON")

# Use this ONCE after updating schema.sql: it throws away old test lobbies and
# answers. Users and questions are NOT touched.
#     python init_db.py --reset-games
#
# REQUIRED for the skip feature: lobbies gets a 4th question slot and answers
# must accept q_no = 4. SQLite cannot change an existing CHECK, so both tables
# have to be dropped and recreated.
if "--reset-games" in sys.argv:
    conn.executescript("DROP TABLE IF EXISTS bot_plans; DROP TABLE IF EXISTS answers; DROP TABLE IF EXISTS lobbies;")
    print("Old lobbies and answers deleted")

# JEE Advanced: questions get level ('main' / 'advanced') and answer_type ('single' / 'multiple' / 'numerical'),
# and answers / practice_answers / bot_plans accept more than a-d. The tables are rebuilt with all their rows kept
# (users, games, answers and practice runs are NOT touched) and a backup copy of duel.db is written first.
# Safe to run again. No --reset-games needed for this.
conn.commit()
import advanced
if advanced.upgrade(os.path.join(BASE_DIR, "duel.db")):
    print("Advanced question support added")

def add_column_if_missing(table, column, definition):
    """CREATE TABLE IF NOT EXISTS never changes a table that already exists, so
    add new columns to old databases here. Does nothing on a fresh database
    (the table doesn't exist yet) or when the column is already there."""
    cols = [r[1] for r in conn.execute(f"PRAGMA table_info({table})")]
    if cols and column not in cols:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
        print(f"Added {table}.{column}")


# Must run BEFORE schema.sql (its new indexes use these columns).
# Old duels / lobbies count as full-syllabus ('JE'), which is what they were.
add_column_if_missing("questions", "grade", "INTEGER CHECK (grade IN (11, 12))")
add_column_if_missing("lobbies", "syllabus", "TEXT NOT NULL DEFAULT 'JE' CHECK (syllabus IN ('11', '12', 'JE'))")
add_column_if_missing("duels", "syllabus", "TEXT NOT NULL DEFAULT 'JE' CHECK (syllabus IN ('11', '12', 'JE'))")
# Anti-cheating (tab-away) columns: plain nullable columns, so no reset is needed.
add_column_if_missing("lobbies", "host_away_since", "REAL")
add_column_if_missing("lobbies", "guest_away_since", "REAL")
add_column_if_missing("cheat_flags", "reporter", "TEXT")      # "Report player" button
add_column_if_missing("cheat_flags", "detail", "TEXT")        # numbers behind answer-speed flags

# Admin page (all plain columns, so no reset is needed). Existing users start as
# normal, not banned. Existing flags start as 'new'.
add_column_if_missing("users", "is_admin", "INTEGER NOT NULL DEFAULT 0 CHECK (is_admin IN (0, 1))")
add_column_if_missing("users", "banned", "INTEGER NOT NULL DEFAULT 0 CHECK (banned IN (0, 1))")
add_column_if_missing("users", "ban_reason", "TEXT")
add_column_if_missing("users", "banned_at", "TEXT")
add_column_if_missing("users", "banned_by", "TEXT")
add_column_if_missing("users", "last_seen", "REAL")   
add_column_if_missing("cheat_flags", "status", "TEXT NOT NULL DEFAULT 'new' CHECK (status IN ('new', 'reviewed', 'dismissed'))")
add_column_if_missing("cheat_flags", "reviewed_by", "TEXT")
add_column_if_missing("cheat_flags", "reviewed_at", "TEXT")
add_column_if_missing("duels", "code", "TEXT")
add_column_if_missing("users", "invite_declines", "INTEGER NOT NULL DEFAULT 0 CHECK (invite_declines >= 0)")
add_column_if_missing("users", "invite_locked_until", "REAL")
# Practice bot: a plain column, so no reset is needed. Existing users are not bots.
add_column_if_missing("users", "is_bot", "INTEGER NOT NULL DEFAULT 0 CHECK (is_bot IN (0, 1))")
add_column_if_missing("lobbies", "invited", "TEXT")              # lobby code for the admin lookup
# Elo ratings: nullable columns on duels, so no reset is needed. The ratings table
# itself is created by schema.sql. Older duels simply have no Elo values.
add_column_if_missing("duels", "host_elo_before", "REAL")
add_column_if_missing("duels", "guest_elo_before", "REAL")
add_column_if_missing("duels", "host_elo_after", "REAL")
add_column_if_missing("duels", "guest_elo_after", "REAL")
# Daily streak columns: plain nullable/DEFAULT columns, no reset needed.
add_column_if_missing("users", "current_streak", "INTEGER NOT NULL DEFAULT 0 CHECK (current_streak >= 0)")
add_column_if_missing("users", "longest_streak", "INTEGER NOT NULL DEFAULT 0 CHECK (longest_streak >= 0)")
add_column_if_missing("users", "last_active_date", "TEXT")
conn.commit()

# Safety check: an old lobbies table (no skip columns) can't be upgraded with
# ALTER TABLE, so stop here instead of starting the app on a broken database.
lobby_cols = [r[1] for r in conn.execute("PRAGMA table_info(lobbies)")]
if lobby_cols and "skips_used" not in lobby_cols:
    conn.close()
    sys.exit("The lobbies table is from before the skip feature. "
             "Run:  python init_db.py --reset-games")

with open(os.path.join(BASE_DIR, "database", "schema.sql"), encoding="utf-8") as f:
    conn.executescript(f.read())

conn.commit()
# WAL lets the polling requests read while another request writes
print("journal mode:", conn.execute("PRAGMA journal_mode=WAL").fetchone()[0])
conn.close()
print("Database ready")