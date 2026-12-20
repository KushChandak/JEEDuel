CREATE TABLE IF NOT EXISTS users (
  id            INTEGER PRIMARY KEY AUTOINCREMENT,
  username      TEXT NOT NULL UNIQUE,
  password_hash TEXT NOT NULL,             -- '!' = no password (Google sign-in or guest)
  google_sub    TEXT,                      -- Google's id for the account (unique index: app.py)
  grade         TEXT NOT NULL,
  xp            INTEGER NOT NULL DEFAULT 0,

  -- leagues. league = the tier (1 Bronze ... 5 Diamond), everybody starts in Bronze.
  -- league_xp = XP earned in the CURRENT league week; the weekly reset sets it back to 0.
  league        INTEGER NOT NULL DEFAULT 1 CHECK (league BETWEEN 1 AND 5),
  league_xp     INTEGER NOT NULL DEFAULT 0 CHECK (league_xp >= 0),

  -- presence ("Online" / "Offline"). The server's time.time() of the player's last activity
  -- on the site. app.py updates it at most every ~30 seconds, and a player counts as online
  -- if it is within the last ONLINE_SECONDS. NULL = not seen since this was added.
  last_seen     REAL,

  -- duel invites (the "X is inviting you to a duel" popup). invite_declines counts how many of
  -- THIS player's invites were declined in a row. At 3 the player can't send invites for a
  -- minute: invite_locked_until is the server's time.time() when the lock ends (NULL, or a time
  -- in the past, = not locked), and the counter goes back to 0. An accepted invite resets it too.
  invite_declines     INTEGER NOT NULL DEFAULT 0 CHECK (invite_declines >= 0),
  invite_locked_until REAL,

  -- admin page. is_admin is only ever set by make_admin.py on the server, never by the website.
  is_admin      INTEGER NOT NULL DEFAULT 0 CHECK (is_admin IN (0, 1)),
  -- practice bot: 1 = the computer opponent (a fixed row, made below). It never logs in,
  -- and every leaderboard / search / follow query must skip it (WHERE is_bot = 0).
  is_bot        INTEGER NOT NULL DEFAULT 0 CHECK (is_bot IN (0, 1)),
  -- a banned account stays in this table (so the username can't be taken again);
  -- it can't log in and is hidden from the leaderboard. Unbanning clears these.
  banned        INTEGER NOT NULL DEFAULT 0 CHECK (banned IN (0, 1)),
  ban_reason    TEXT,
  banned_at     TEXT,
  banned_by     TEXT,                          -- username of the admin who banned

  -- daily streak: consecutive days with at least one completed activity (duel / practice / bot).
  -- A "day" is a calendar date in Asia/Kolkata (IST). Updated atomically in record_activity().
  current_streak   INTEGER NOT NULL DEFAULT 0 CHECK (current_streak >= 0),
  longest_streak   INTEGER NOT NULL DEFAULT 0 CHECK (longest_streak >= 0),
  last_active_date TEXT                           -- YYYY-MM-DD in IST, nullable
);

CREATE TABLE IF NOT EXISTS questions (
  id             INTEGER PRIMARY KEY AUTOINCREMENT,
  chapter        TEXT NOT NULL,
  subject        TEXT NOT NULL
                 CHECK (subject IN ('math', 'physics', 'chemistry')),
  image_path     TEXT NOT NULL UNIQUE,
  -- The answer key. single: 'b' (or 'a|b' = either is accepted); multiple: 'acd' (exact set; 'bd|d' = either set);
  -- numerical: '8', a range '1.70:1.75' (both ends count) or '8|9'. See advanced.py.
  correct_option TEXT NOT NULL
                 CHECK (length(correct_option) BETWEEN 1 AND 80),
  grade          INTEGER                      -- 11 or 12 (set by putq.py from questions.csv)
                 CHECK (grade IN (11, 12)),
  level          TEXT NOT NULL DEFAULT 'main'          -- 'main' or 'advanced' (JEE Advanced)
                 CHECK (level IN ('main', 'advanced')),
  answer_type    TEXT NOT NULL DEFAULT 'single'
                 CHECK (answer_type IN ('single', 'multiple', 'numerical'))
);

-- One row per duel. Players are stored by username (as before).
CREATE TABLE IF NOT EXISTS lobbies (
  id            INTEGER PRIMARY KEY AUTOINCREMENT,
  code          TEXT NOT NULL UNIQUE,
  host_id       TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE,
  guest_id      TEXT REFERENCES users(username) ON DELETE SET NULL,
  subject       TEXT NOT NULL DEFAULT 'math'
                CHECK (subject IN ('math', 'physics', 'chemistry')),
  num_questions INTEGER NOT NULL DEFAULT 1    -- how many REAL questions the duel must have
                CHECK (num_questions BETWEEN 1 AND 10),  -- random duels draw 3 to 5 (MIN/MAX_QUESTIONS); a friend challenge may pick up to 10 (LOBBY_MAX_QUESTIONS)
  syllabus      TEXT NOT NULL DEFAULT 'JE'    -- '11', '12' or 'JE' (full JEE syllabus)
                CHECK (syllabus IN ('11', '12', 'JE')),
  is_public     INTEGER NOT NULL DEFAULT 0,
  -- duel invites: when set, ONLY this player may take the guest seat (a lobby made by the
  -- Challenge button), so nobody can get in by guessing the 4-digit code. NULL = anyone with
  -- the code, as before. Plain text on purpose, with no foreign key: deleting the invited
  -- player must never delete (or open up) a lobby.
  invited       TEXT,
  -- chapters a player chose for a friend challenge: JSON list, '[]' = all chapters. NULL = the settings
  -- were not chosen by a player (random duel / rematch), so the question count is not shown.
  chapters      TEXT,
  status        TEXT NOT NULL DEFAULT 'waiting'
                CHECK (status IN ('waiting', 'playing', 'finished')),

  -- the questions picked for this duel (same for both players).
  -- Slots = num_questions + MAX_SKIPS. The last slot is a spare that is only
  -- shown if a question gets skipped. 11 columns = the most a duel can need (10 + 1 spare).
  q1_id         INTEGER REFERENCES questions(id),
  q2_id         INTEGER REFERENCES questions(id),
  q3_id         INTEGER REFERENCES questions(id),
  q4_id         INTEGER REFERENCES questions(id),
  q5_id         INTEGER REFERENCES questions(id),
  q6_id         INTEGER REFERENCES questions(id),
  q7_id         INTEGER REFERENCES questions(id),
  q8_id         INTEGER REFERENCES questions(id),
  q9_id         INTEGER REFERENCES questions(id),
  q10_id         INTEGER REFERENCES questions(id),
  q11_id         INTEGER REFERENCES questions(id),

  -- who won the point for each question (NULL = no point; q_ended distinguishes an open question from a resolved draw)
  w1_id         TEXT REFERENCES users(username) ON DELETE SET NULL,
  w2_id         TEXT REFERENCES users(username) ON DELETE SET NULL,
  w3_id         TEXT REFERENCES users(username) ON DELETE SET NULL,
  w4_id         TEXT REFERENCES users(username) ON DELETE SET NULL,
  w5_id         TEXT REFERENCES users(username) ON DELETE SET NULL,
  w6_id         TEXT REFERENCES users(username) ON DELETE SET NULL,
  w7_id         TEXT REFERENCES users(username) ON DELETE SET NULL,
  w8_id         TEXT REFERENCES users(username) ON DELETE SET NULL,
  w9_id         TEXT REFERENCES users(username) ON DELETE SET NULL,
  w10_id         TEXT REFERENCES users(username) ON DELETE SET NULL,
  w11_id         TEXT REFERENCES users(username) ON DELETE SET NULL,

  -- skipped questions: 1 = this slot was skipped by both players
  sk1           INTEGER NOT NULL DEFAULT 0,
  sk2           INTEGER NOT NULL DEFAULT 0,
  sk3           INTEGER NOT NULL DEFAULT 0,
  sk4           INTEGER NOT NULL DEFAULT 0,
  sk5           INTEGER NOT NULL DEFAULT 0,
  sk6           INTEGER NOT NULL DEFAULT 0,
  sk7           INTEGER NOT NULL DEFAULT 0,
  sk8           INTEGER NOT NULL DEFAULT 0,
  sk9           INTEGER NOT NULL DEFAULT 0,
  sk10           INTEGER NOT NULL DEFAULT 0,
  sk11           INTEGER NOT NULL DEFAULT 0,

  -- skip votes: the slot number each player has voted to skip (NULL = no vote).
  -- A vote only counts if it equals cur_q, so old votes expire by themselves.
  host_skip_q   INTEGER,
  guest_skip_q  INTEGER,
  skips_used    INTEGER NOT NULL DEFAULT 0,   -- skips that have happened in this duel

  -- game clock (all times are the server's time.time())
  cur_q         INTEGER NOT NULL DEFAULT 1,   -- question slot currently being played
  q_started     REAL,                         -- when cur_q is/was shown
  q_ended       REAL,                         -- when cur_q was decided (NULL = open; non-NULL includes a no-point draw)

  -- "is the player still here?" heartbeats
  host_seen     REAL,
  guest_seen    REAL,

  -- anti-cheating: when the player's tab went hidden (NULL = tab is visible).
  -- Time away only counts from the moment the current question opened.
  host_away_since  REAL,
  guest_away_since REAL,

  -- final result
  winner        TEXT REFERENCES users(username) ON DELETE SET NULL,  -- NULL = draw
  finish_reason TEXT,                                                -- 'completed' or 'forfeit'

  created_at    TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Every answer a player submits. UNIQUE = one attempt per player per question slot.
-- q_no is the SLOT number (1 to 11), not the number the player sees on screen.
CREATE TABLE IF NOT EXISTS answers (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  lobby_id    INTEGER NOT NULL REFERENCES lobbies(id) ON DELETE CASCADE,
  q_no        INTEGER NOT NULL CHECK (q_no BETWEEN 1 AND 11),
  username    TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE,
  choice      TEXT NOT NULL CHECK (length(choice) BETWEEN 1 AND 20),   -- 'b', 'acd' or '-1.5' (see advanced.py)
  is_correct  INTEGER NOT NULL,
  answered_at REAL NOT NULL,
  UNIQUE (lobby_id, q_no, username)
);

-- Anti-cheating log: one row per offence. Names are text copies and there is no
-- foreign key, so rows survive when old lobbies are cleaned up (for later review).
-- UNIQUE = the same offence on the same question is only recorded once.
CREATE TABLE IF NOT EXISTS cheat_flags (
  id         INTEGER PRIMARY KEY AUTOINCREMENT,
  lobby_id   INTEGER NOT NULL,
  q_no       INTEGER NOT NULL,                -- question slot
  username   TEXT NOT NULL,
  kind       TEXT NOT NULL,                   -- 'tab_away', 'report', 'fast_answers', 'steady_pace'
  detail     TEXT,                            -- the numbers behind the flag, for whoever reviews it
  reporter   TEXT,                            -- only for kind = 'report': who reported (username = the reported player, q_no = 0)
  -- admin review: 'new' until an admin has looked at it
  status      TEXT NOT NULL DEFAULT 'new' CHECK (status IN ('new', 'reviewed', 'dismissed')),
  reviewed_by TEXT,                           -- username of the admin
  reviewed_at TEXT,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE (lobby_id, q_no, username, kind)
);
CREATE INDEX IF NOT EXISTS idx_flags_user ON cheat_flags(username);
CREATE INDEX IF NOT EXISTS idx_flags_reporter ON cheat_flags(reporter);   -- "who does this player report?"
CREATE INDEX IF NOT EXISTS idx_flags_status ON cheat_flags(status, id);   -- "show me the unreviewed ones"

-- QUESTION REPORTS: the red flag on the result page. One row = one player saying a
-- question (usually its answer key) looks wrong. The admin page groups these by question.
--  * username is a text copy with no foreign key, like cheat_flags: the report survives
--    when the account is deleted, and only the question's own cascade removes it.
--  * UNIQUE (question_id, username): a player can report the same question only once, so
--    two taps or two tabs can't make duplicates. It also answers "did I report this?".
--  * status is the admin review state, the same three values as cheat_flags.
CREATE TABLE IF NOT EXISTS question_reports (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  question_id INTEGER NOT NULL REFERENCES questions(id) ON DELETE CASCADE,
  username    TEXT NOT NULL,                  -- who flagged it
  status      TEXT NOT NULL DEFAULT 'new' CHECK (status IN ('new', 'reviewed', 'dismissed')),
  reviewed_by TEXT,                           -- username of the admin
  reviewed_at TEXT,
  created_at  TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE (question_id, username)
);
CREATE INDEX IF NOT EXISTS idx_qreports_status ON question_reports(status, id);   -- unreviewed first
CREATE INDEX IF NOT EXISTS idx_qreports_question ON question_reports(question_id); -- the admin grouping

-- What admins did, and why. No foreign keys, so the log survives when a user is deleted.
CREATE TABLE IF NOT EXISTS admin_log (
  id         INTEGER PRIMARY KEY AUTOINCREMENT,
  admin      TEXT NOT NULL,                   -- username ('cli' = make_admin.py)
  action     TEXT NOT NULL,                   -- 'ban', 'unban', 'delete_user', 'review_flags', 'make_admin', 'remove_admin', 'unlock_league'
  target     TEXT,                            -- the username (or lobby code) it was done to
  reason     TEXT,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_adminlog_target ON admin_log(target);

-- How long each answer took (seconds from the question opening to the answer).
-- Kept apart from `answers` because lobbies, and their answers, are deleted after a day,
-- and the answer-speed check needs a player's recent answers across many duels.
-- No foreign keys, like duels and cheat_flags.
CREATE TABLE IF NOT EXISTS answer_times (
  id         INTEGER PRIMARY KEY AUTOINCREMENT,
  lobby_id   INTEGER NOT NULL,
  q_no       INTEGER NOT NULL,
  username   TEXT NOT NULL,
  seconds    REAL NOT NULL,
  is_correct INTEGER NOT NULL,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE (lobby_id, q_no, username)
);
CREATE INDEX IF NOT EXISTS idx_times_user ON answer_times(username, id);

CREATE INDEX IF NOT EXISTS idx_questions_subject ON questions(subject);
CREATE INDEX IF NOT EXISTS idx_questions_subject_grade ON questions(subject, grade);
-- matching looks at subject and syllabus only (the question count is random, never chosen)
DROP INDEX IF EXISTS idx_lobbies_matching;
DROP INDEX IF EXISTS idx_lobbies_matching2;
CREATE INDEX IF NOT EXISTS idx_lobbies_matching3
  ON lobbies(is_public, status, subject, syllabus);

-- Permanent record of every finished duel (lobbies get cleaned up after a day).
-- Used for XP, the profile history and the stats. Names are stored as text copies.
CREATE TABLE IF NOT EXISTS duels (
  id            INTEGER PRIMARY KEY AUTOINCREMENT,
  lobby_id      INTEGER NOT NULL UNIQUE,      -- UNIQUE = a duel can only be recorded once
  code          TEXT,                         -- the lobby code, so an admin can still look the duel up after the lobby is deleted (NULL for older duels)
  host          TEXT NOT NULL,
  guest         TEXT NOT NULL,
  subject       TEXT NOT NULL,
  num_questions INTEGER NOT NULL,
  syllabus      TEXT NOT NULL DEFAULT 'JE'    -- '11', '12' or 'JE'
                CHECK (syllabus IN ('11', '12', 'JE')),
  host_score    INTEGER NOT NULL,
  guest_score   INTEGER NOT NULL,
  host_correct  INTEGER NOT NULL,             -- questions each player answered correctly
  guest_correct INTEGER NOT NULL,
  winner        TEXT,                         -- NULL = draw
  reason        TEXT NOT NULL,                -- 'completed' or 'forfeit'
  host_xp       INTEGER NOT NULL,             -- XP each player got from this duel
  guest_xp      INTEGER NOT NULL,
  host_elo_before  REAL,                      -- Elo ratings around this duel (NULL = not rated: bot, double forfeit, older duels)
  guest_elo_before REAL,
  host_elo_after   REAL,
  guest_elo_after  REAL,
  finished_at   TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_duels_code   ON duels(code);
CREATE INDEX IF NOT EXISTS idx_duels_host   ON duels(host);
CREATE INDEX IF NOT EXISTS idx_duels_guest  ON duels(guest);
CREATE INDEX IF NOT EXISTS idx_duels_winner ON duels(winner);
CREATE INDEX IF NOT EXISTS idx_duels_finished ON duels(finished_at);   -- "duels in the last 7 days" (suggested players)
CREATE INDEX IF NOT EXISTS idx_users_xp     ON users(xp);

-- ELO RATINGS: one row per player per subject. A missing row means the player has not
-- played yet (rating 1000, 0 games). games = rated duels, used for the K-factor and for
-- hiding the number until a few duels are played. Names are text copies, no foreign key
-- (like duels). Rows are created by apply_elo() in app.py when a duel finishes.
CREATE TABLE IF NOT EXISTS ratings (
  username TEXT NOT NULL,
  subject  TEXT NOT NULL,
  rating   REAL NOT NULL DEFAULT 1000,
  games    INTEGER NOT NULL DEFAULT 0 CHECK (games >= 0),
  PRIMARY KEY (username, subject)
);
CREATE INDEX IF NOT EXISTS idx_ratings_board ON ratings(subject, rating);

-- ============================================================================
-- SOLO PRACTICE MODE (against the clock)
-- One row per practice run. The SERVER owns the clock: ends_at is fixed when the
-- run starts, and the browser timer is only a display of (ends_at - now).
-- Times are the server's time.time(), like lobbies.q_started.
-- Runs are kept permanently (they are small) so a player can see their history.
-- ============================================================================
CREATE TABLE IF NOT EXISTS practice_sessions (
  id            INTEGER PRIMARY KEY AUTOINCREMENT,
  username      TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE,

  -- what the player chose on the setup screen
  subject       TEXT NOT NULL
                CHECK (subject IN ('math', 'physics', 'chemistry')),
  syllabus      TEXT NOT NULL DEFAULT 'JE'    -- '11' = grade 11 questions, '12' = grade 12, 'JE' = both
                CHECK (syllabus IN ('11', '12', 'JE')),
  chapter       TEXT,                         -- NULL = every chapter of the subject
  num_questions INTEGER NOT NULL
                CHECK (num_questions BETWEEN 1 AND 50),
  time_limit    INTEGER NOT NULL              -- total seconds for the whole run
                CHECK (time_limit BETWEEN 30 AND 10800),

  -- the clock (server time)
  started_at    REAL NOT NULL,
  ends_at       REAL NOT NULL,                -- started_at + time_limit
  finished_at   REAL,                         -- NULL while the run is still active

  status        TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'finished')),
  finish_reason TEXT                          -- 'submitted' (player pressed finish) or 'time_up'
                CHECK (finish_reason IN ('submitted', 'time_up')),

  -- result: filled in once, when the run finishes (NULL while active)
  correct_count INTEGER,
  wrong_count   INTEGER,
  skipped_count INTEGER,                      -- questions left unanswered
  score         INTEGER,                      -- marks, e.g. +4 right / -1 wrong (decided by the backend)

  created_at    TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- A player can only have ONE active run at a time. This also makes "resume after
-- refresh" simple: the active run is the only one. (A run whose time has run out
-- but is still marked 'active' must be finished by the backend before a new one starts.)
CREATE UNIQUE INDEX IF NOT EXISTS idx_practice_one_active
  ON practice_sessions(username) WHERE status = 'active';
CREATE INDEX IF NOT EXISTS idx_practice_user ON practice_sessions(username, id);   -- history page

-- The questions of a run, picked and frozen when it starts (so a refresh can't
-- reshuffle them), plus the player's answer to each. One row per question.
CREATE TABLE IF NOT EXISTS practice_answers (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  session_id  INTEGER NOT NULL REFERENCES practice_sessions(id) ON DELETE CASCADE,
  position    INTEGER NOT NULL CHECK (position BETWEEN 1 AND 50),   -- order shown: 1, 2, 3...
  question_id INTEGER NOT NULL REFERENCES questions(id),

  -- NULL = not answered yet. The player may change a choice until the run finishes.
  choice      TEXT CHECK (length(choice) BETWEEN 1 AND 20),   -- 'b', 'acd' or '-1.5' (see advanced.py)
  is_correct  INTEGER CHECK (is_correct IN (0, 1)),   -- NULL until answered
  answered_at REAL,                                   -- server time of the latest answer
  time_spent  REAL NOT NULL DEFAULT 0,                -- seconds this question was on screen (sent by the browser, for stats only, never used for the clock)

  UNIQUE (session_id, position),
  UNIQUE (session_id, question_id)                    -- no question twice in one run
);

-- setup screen ("which chapters exist?") and random question picking
CREATE INDEX IF NOT EXISTS idx_questions_subject_grade_chapter
  ON questions(subject, grade, chapter);
CREATE INDEX IF NOT EXISTS idx_questions_level
  ON questions(subject, level, grade, chapter);

-- ============================================================================
-- QUICK REACTIONS (preset emojis / messages during a duel, no free text)
-- Foreign key to lobbies: the rows go away with the lobby (the daily cleanup).
-- ============================================================================
CREATE TABLE IF NOT EXISTS duel_reactions (
  id         INTEGER PRIMARY KEY AUTOINCREMENT,
  lobby_id   INTEGER NOT NULL REFERENCES lobbies(id) ON DELETE CASCADE,
  username   TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE,
  reaction   TEXT NOT NULL,          -- a preset key like 'fire' or 'gg' (whitelist in app.py)
  created_at REAL NOT NULL           -- server time.time(), like q_started
);
CREATE INDEX IF NOT EXISTS idx_reactions_lobby ON duel_reactions(lobby_id, username, id);

-- ============================================================================
-- FOLLOWS (one-way, like Instagram: A follows B does NOT mean B follows A)
-- "Friends" is not a table: it is two rows that mirror each other (A->B and B->A),
-- found with a query. Cascade: when a user is deleted, their follows go too.
-- A BANNED user stays in `users`, so their rows stay: the app must hide banned
-- users from the followers / following lists and from the counts.
-- ============================================================================
CREATE TABLE IF NOT EXISTS follows (
  id         INTEGER PRIMARY KEY AUTOINCREMENT,
  follower   TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE,   -- who pressed Follow
  followee   TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE,   -- who is being followed
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE (follower, followee),                -- one follow per pair; also answers "do I follow X?"
  CHECK (follower != followee)                -- you can't follow yourself
);
-- "who does X follow?" and "who follows X?", newest first (id grows with time)
CREATE INDEX IF NOT EXISTS idx_follows_follower ON follows(follower, id);
CREATE INDEX IF NOT EXISTS idx_follows_followee ON follows(followee, id);

-- ============================================================================
-- DAILY CHALLENGE (one question per day, the same for every player)
-- "day" is a date text 'YYYY-MM-DD' in INDIA time (IST); app.py works it out.
-- Nothing here changes an existing table, so python init_db.py is enough.
-- ============================================================================
CREATE TABLE IF NOT EXISTS daily_challenges (
  day         TEXT PRIMARY KEY               -- one row per day = one question for everybody
              CHECK (day GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
  question_id INTEGER NOT NULL REFERENCES questions(id),
  created_at  TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Each player's single answer for a day. UNIQUE (day, username) = ONE attempt per
-- player per day, so double clicks, two tabs or retrying with a different option
-- can never award the XP twice. The correct answer is stored as is_correct, decided
-- by the server (never by the browser). Rows stay when a user is banned; they go
-- when the user is deleted.
CREATE TABLE IF NOT EXISTS daily_attempts (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  day         TEXT NOT NULL REFERENCES daily_challenges(day),
  username    TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE,
  choice      TEXT NOT NULL CHECK (choice IN ('a', 'b', 'c', 'd')),
  is_correct  INTEGER NOT NULL CHECK (is_correct IN (0, 1)),
  xp_awarded  INTEGER NOT NULL DEFAULT 0 CHECK (xp_awarded >= 0),   -- 0 when wrong, DAILY_XP when right
  answered_at REAL NOT NULL,                                        -- server time.time()
  UNIQUE (day, username)
);
-- "which days has this player done?" (profile, streaks later), newest first
CREATE INDEX IF NOT EXISTS idx_daily_user ON daily_attempts(username, day);


-- ============================================================================
-- LEAGUES (Bronze, Silver, Gold, Platinum, Diamond)
-- Players move between leagues once a week, by the XP they earn that week.
-- Leagues are OPENED ONE BY ONE by an admin: only Bronze is open at the start, and
-- nobody can move into a closed league. The top open league has nothing above it,
-- so its players simply stay there. Run  python init_db.py  after updating this file
-- (the two new users columns are added to old databases by init_db.py).
-- ============================================================================
CREATE TABLE IF NOT EXISTS leagues (
  tier        INTEGER PRIMARY KEY CHECK (tier BETWEEN 1 AND 5),   -- 1 = Bronze ... 5 = Diamond
  name        TEXT NOT NULL UNIQUE,
  unlocked    INTEGER NOT NULL DEFAULT 0 CHECK (unlocked IN (0, 1)),
  unlocked_at TEXT,                           -- when an admin opened it (NULL for Bronze)
  unlocked_by TEXT                            -- username of that admin
);
-- OR IGNORE: running init_db.py again never closes a league an admin has opened
INSERT OR IGNORE INTO leagues (tier, name, unlocked) VALUES
  (1, 'Bronze', 1), (2, 'Silver', 0), (3, 'Gold', 0), (4, 'Platinum', 0), (5, 'Diamond', 0);

-- Safety nets, so a bug (or a hand-typed UPDATE) can't break the rules:
-- a league can't be closed again (players would be stuck in it) ...
CREATE TRIGGER IF NOT EXISTS trg_league_no_relock
BEFORE UPDATE OF unlocked ON leagues
WHEN OLD.unlocked = 1 AND NEW.unlocked = 0
BEGIN
  SELECT RAISE(ABORT, 'a league cannot be locked again');
END;
-- ... they open in order ...
CREATE TRIGGER IF NOT EXISTS trg_league_unlock_in_order
BEFORE UPDATE OF unlocked ON leagues
WHEN OLD.unlocked = 0 AND NEW.unlocked = 1 AND NEW.tier > 1
 AND (SELECT unlocked FROM leagues WHERE tier = NEW.tier - 1) = 0
BEGIN
  SELECT RAISE(ABORT, 'open the league below first');
END;
-- ... and nobody can be put into a league that is still closed
CREATE TRIGGER IF NOT EXISTS trg_users_league_is_open
BEFORE UPDATE OF league ON users
WHEN NEW.league > 1 AND (SELECT unlocked FROM leagues WHERE tier = NEW.league) = 0
BEGIN
  SELECT RAISE(ABORT, 'that league is not open yet');
END;

-- "show me this league's board": one league, best weekly XP first
CREATE INDEX IF NOT EXISTS idx_users_league ON users(league, league_xp);

-- The weekly clock. Exactly one row. Nothing runs in the background: the first request
-- after week_ends_at closes the week (and moves week_ends_at a week on).
CREATE TABLE IF NOT EXISTS league_state (
  id           INTEGER PRIMARY KEY CHECK (id = 1),
  week_no      INTEGER NOT NULL DEFAULT 1,    -- the week that is running now
  week_ends_at REAL                           -- server time.time(); NULL = the backend sets the first deadline
);
INSERT OR IGNORE INTO league_state (id, week_no) VALUES (1, 1);

-- What happened to each player when a week closed (promoted, demoted or stayed).
-- Powers the up/down arrows on the leaderboard. Rows go when the user is deleted.
CREATE TABLE IF NOT EXISTS league_history (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  week_no     INTEGER NOT NULL,               -- the week that just ended
  username    TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE,
  from_tier   INTEGER NOT NULL CHECK (from_tier BETWEEN 1 AND 5),   -- league during that week
  to_tier     INTEGER NOT NULL CHECK (to_tier BETWEEN 1 AND 5),     -- league afterwards
  rank        INTEGER NOT NULL CHECK (rank >= 1),                   -- place in that league (1 = best)
  league_size INTEGER NOT NULL CHECK (league_size >= 1),            -- players in that league that week
  league_xp   INTEGER NOT NULL,
  UNIQUE (week_no, username)                  -- a week is only ever closed once per player
);
CREATE INDEX IF NOT EXISTS idx_league_hist_user ON league_history(username, week_no);

-- ============================================================================
-- REFERRALS (invite a friend: the new user and the person who invited them both get XP)
-- Link format: /signup?ref=<username>. One row per account created through a link, so
-- this table is the record of every referral AND of every account made through one.
-- Nothing here changes an existing table, so  python init_db.py  is enough.
--  * referred is UNIQUE: an account can only ever be referred once, so the XP can't be
--    paid twice (two tabs, double click, retry).
--  * referrer_xp is 0 when the referrer is already at the reward cap (the referral is
--    still recorded; the cap itself is checked in app.py). The XP amounts are stored
--    per row, so changing the reward later never rewrites history.
--  * Like duels / cheat_flags / admin_log there are NO foreign keys: names are text
--    copies, so the record survives when an admin deletes a (fake) account. The app
--    must hide banned or deleted users when it shows "friends joined".
-- ============================================================================
CREATE TABLE IF NOT EXISTS referrals (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  referrer    TEXT NOT NULL,                  -- who shared the link
  referred    TEXT NOT NULL UNIQUE,           -- the account that signed up through it
  referrer_xp INTEGER NOT NULL DEFAULT 0 CHECK (referrer_xp >= 0),   -- XP the referrer got
  referred_xp INTEGER NOT NULL DEFAULT 0 CHECK (referred_xp >= 0),   -- XP the new user got
  created_at  TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CHECK (referrer != referred)                -- you can't refer yourself
);
-- "who did X bring in?", newest first; also how many rewarded referrals X already has
CREATE INDEX IF NOT EXISTS idx_referrals_referrer ON referrals(referrer, id);

-- ============================================================================
-- DUEL INVITES: pressing Challenge on a player's profile sends them a popup,
-- "X is inviting you to a duel", with Accept and Decline.
--
-- An invite is a row here PLUS a private lobby that is made at the same moment (the
-- invited player takes its guest seat when they accept). The table is called
-- duel_invites so it is not confused with `referrals` (the "invite friends to the site"
-- links). Rules this table is built for (app.py enforces the rest):
--  * you can only invite players you follow (checked in app.py, using `follows`)
--  * unlimited invites, but only ONE pending invite per pair at a time: the unique index
--    below. A new invite to the same person replaces the old one.
--  * if the receiver declines 3 of your invites in a row you can't send invites for a
--    minute: that counter and the lock live on `users` (invite_declines,
--    invite_locked_until).
--  * a pending invite stops counting after expires_at (about 90 seconds); nothing runs in
--    the background, so app.py marks it 'expired' the next time anybody looks at it.
--  * rows older than a few days can be deleted by app.py; they are only history.
-- python init_db.py adds the three new columns to old databases and creates this table.
-- ============================================================================
CREATE TABLE IF NOT EXISTS duel_invites (
  id            INTEGER PRIMARY KEY AUTOINCREMENT,
  from_user     TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE,   -- who is inviting
  to_user       TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE,   -- who is invited
  -- the private lobby made for this invite. No foreign key: that lobby is deleted when the
  -- invite is declined, cancelled or expires, and the 4-digit code gets reused, so the id
  -- (which never repeats) is what identifies it.
  lobby_id      INTEGER NOT NULL,
  code          TEXT NOT NULL,                -- that lobby's code, to send the invited player to it
  -- the duel's settings, copied from the lobby so the popup never needs the lobby
  subject       TEXT NOT NULL CHECK (subject IN ('math', 'physics', 'chemistry')),
  num_questions INTEGER NOT NULL CHECK (num_questions BETWEEN 1 AND 10),
  syllabus      TEXT NOT NULL CHECK (syllabus IN ('11', '12', 'JE')),
  chapters      TEXT,                         -- copied from the lobby (see lobbies.chapters)
  status        TEXT NOT NULL DEFAULT 'pending'
                CHECK (status IN ('pending', 'accepted', 'declined', 'cancelled', 'expired')),
  created_at    REAL NOT NULL,                -- the server's time.time()
  expires_at    REAL NOT NULL,
  responded_at  REAL,                         -- when it stopped being pending (NULL while pending)
  CHECK (from_user != to_user),               -- no inviting yourself
  CHECK (expires_at > created_at),
  CHECK ((status = 'pending') = (responded_at IS NULL))   -- pending <=> not answered yet
);
-- the popup poll: "my pending invites that haven't expired", newest last
CREATE INDEX IF NOT EXISTS idx_dinv_to ON duel_invites(to_user, status, expires_at);
-- "what did I send?" (the lobby page, the one-pending rule, history)
CREATE INDEX IF NOT EXISTS idx_dinv_from ON duel_invites(from_user, status);
-- the inviter's waiting screen looks its invite up by lobby
CREATE INDEX IF NOT EXISTS idx_dinv_lobby ON duel_invites(lobby_id);
-- ONE pending invite per pair: a second one is refused by the database itself, so two
-- fast clicks (or two tabs) can never put two popups in front of the same person
CREATE UNIQUE INDEX IF NOT EXISTS idx_dinv_one_pending ON duel_invites(from_user, to_user) WHERE status = 'pending';

-- ============================================================================
-- PRACTICE BOT (a computer opponent for the Practice page, "Vs. Bot" mode)
-- The bot is one fixed row in `users` (is_bot = 1). It is a real row because lobbies,
-- answers and duels all store players by username. password_hash '!' is not a valid
-- hash, so no password can ever match it. INSERT OR IGNORE: running init_db.py again
-- never touches it, and nobody can sign up with this name (username is UNIQUE).
-- ============================================================================
INSERT OR IGNORE INTO users (username, password_hash, grade, is_bot)
VALUES ('PracticeBot', '!', '12', 1);

-- What the bot has decided to answer, made when a question opens (all in advance).
-- app.py only checks "has answer_at passed?" when the player's browser asks for the
-- duel state, so nothing runs in the background. done = 1 once the answer was submitted.
-- The rows go away with the lobby (the daily cleanup).
CREATE TABLE IF NOT EXISTS bot_plans (
  lobby_id  INTEGER NOT NULL REFERENCES lobbies(id) ON DELETE CASCADE,
  q_no      INTEGER NOT NULL CHECK (q_no BETWEEN 1 AND 11),  -- question SLOT, like answers.q_no
  choice    TEXT NOT NULL CHECK (length(choice) BETWEEN 1 AND 20),   -- 'b', 'acd' or '-1.5' (see advanced.py)
  answer_at REAL NOT NULL,                    -- server time.time() when the bot "answers"
  done      INTEGER NOT NULL DEFAULT 0 CHECK (done IN (0, 1)),
  UNIQUE (lobby_id, q_no)                     -- one plan per question, even if planned twice
);

-- XP paid for practice-bot matches (reduced, and capped per 24 hours). Bot matches are NOT in
-- duels, so this is their only record. app.py also creates this table by itself at start-up.
CREATE TABLE IF NOT EXISTS bot_xp (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  lobby_id    INTEGER NOT NULL UNIQUE,         -- UNIQUE = a match pays XP only once
  username    TEXT NOT NULL,
  xp          INTEGER NOT NULL DEFAULT 0 CHECK (xp >= 0),       -- what was really paid
  xp_full     INTEGER NOT NULL DEFAULT 0 CHECK (xp_full >= 0),  -- what it would have paid without the daily cap
  finished_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_bot_xp_user ON bot_xp(username, finished_at);

-- ============================================================================
-- MISTAKES NOTEBOOK (bookmark a question while playing, practise it later)
-- One row = one question saved by one player. The row stores only a REFERENCE to the
-- question (the question itself stays in `questions`), plus how that player is doing
-- with it. Tapping the bookmark icon again deletes the row.
-- Nothing here changes an existing table, so  python init_db.py  is enough (no reset).
--  * UNIQUE (username, question_id): a question can only be saved once per player (two
--    fast taps or two tabs can't make a duplicate). It also answers "is this question
--    bookmarked?", which is how the icon is drawn filled or empty.
--  * source is where the player was when they saved it. It has NO CHECK on purpose:
--    SQLite can't change a CHECK later, so the allowed values ('duel', 'solo', 'bot',
--    'daily', 'review' ...) are a whitelist in app.py, like duel_reactions.reaction.
--  * correct_streak = right answers in a row while practising from the notebook; a wrong
--    answer sets it back to 0. When it reaches the limit set in app.py (a constant, so it
--    can be changed without touching the database) the entry becomes 'mastered'.
--    Mastered entries stay in the table (the player can still see them and move them back
--    to 'active'); they are only hidden from the default practice list.
--  * Cascades: the entries go when the user is deleted, or when the question is deleted.
-- ============================================================================
CREATE TABLE IF NOT EXISTS notebook_entries (
  id                INTEGER PRIMARY KEY AUTOINCREMENT,
  username          TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE,
  question_id       INTEGER NOT NULL REFERENCES questions(id) ON DELETE CASCADE,
  source            TEXT NOT NULL,              -- where it was saved (whitelist in app.py)
  note              TEXT                        -- optional one-liner, e.g. "forgot the sign of dH"
                    CHECK (note IS NULL OR length(note) <= 300),

  status            TEXT NOT NULL DEFAULT 'active'
                    CHECK (status IN ('active', 'mastered')),
  correct_streak    INTEGER NOT NULL DEFAULT 0 CHECK (correct_streak >= 0),
  times_practiced   INTEGER NOT NULL DEFAULT 0 CHECK (times_practiced >= 0),
  last_practiced_at TEXT,                       -- NULL = never practised from the notebook yet
  mastered_at       TEXT,                       -- NULL while active

  created_at        TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

  UNIQUE (username, question_id),
  CHECK ((status = 'mastered') = (mastered_at IS NOT NULL))   -- mastered <=> has a mastered date
);
-- the notebook list: one player's entries by status, newest first (id grows with time)
CREATE INDEX IF NOT EXISTS idx_notebook_user ON notebook_entries(username, status, id);

-- ============================================================================
-- COMMUNITY FEED (the Community tab: "X just beat Y in a duel!" posts, with a
-- congratulations button and comments)
-- Nothing here changes an existing table, so  python init_db.py  is enough (no reset).
--  * feed_events: one row = one post. actor is who it is about (the winner), other_user is
--    the second player (the loser), if there is one. app.py creates the row at the moment
--    the thing happens (a duel finishes, a league week closes). Practice-bot matches never
--    make a post.
--  * kind has NO CHECK on purpose: SQLite can't change a CHECK later, so the allowed values
--    ('duel_win', 'league_up' ...) are a whitelist in app.py, like duel_reactions.reaction.
--  * (kind, ref_id) is UNIQUE: ref_id is the id of the thing the post is about (duels.id for
--    'duel_win', league_history.id for 'league_up'), so a duel can only ever make ONE post,
--    even if the code runs twice. There is no foreign key on ref_id (like duels.lobby_id).
--  * detail is a short JSON text the page draws the post from, for example
--    {"subject": "physics", "score": "2-1"}. Keeping it in one column means a new kind of
--    post never needs a new column.
--  * Cascades: a post goes when EITHER player's account is deleted (an admin deleting a fake
--    account also removes the fake wins), and its cheers and comments go with it. A BANNED
--    user stays in `users`, so their rows stay: the app must hide their posts, cheers and
--    comments. The app also deletes posts older than a limit set there (a constant).
-- ============================================================================
CREATE TABLE IF NOT EXISTS feed_events (
  id         INTEGER PRIMARY KEY AUTOINCREMENT,
  actor      TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE,
  kind       TEXT NOT NULL,                     -- whitelist in app.py
  other_user TEXT REFERENCES users(username) ON DELETE CASCADE,
  ref_id     INTEGER,                           -- duels.id / league_history.id (see above)
  detail     TEXT CHECK (detail IS NULL OR length(detail) <= 300),
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE (kind, ref_id),                        -- one post per duel / league move
  CHECK (other_user IS NULL OR other_user != actor)
);
-- the feed: posts of the players you follow, newest first (id grows with time)
CREATE INDEX IF NOT EXISTS idx_feed_actor ON feed_events(actor, id);

-- The congratulations button. One row = one player congratulating one post. Pressing the
-- button again deletes the row. UNIQUE (event_id, username) means two fast taps or two tabs
-- can't count twice; it also answers "did I already congratulate this post?" and is the
-- index for counting a post's cheers. (Whether you can cheer your own post is decided in
-- app.py, not here.)
CREATE TABLE IF NOT EXISTS feed_cheers (
  id         INTEGER PRIMARY KEY AUTOINCREMENT,
  event_id   INTEGER NOT NULL REFERENCES feed_events(id) ON DELETE CASCADE,
  username   TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE (event_id, username)
);

-- Comments under a post, oldest first. body is 1 to 300 characters (app.py also trims it).
-- hidden = 1 is for an admin to hide a comment without deleting it (the app leaves hidden
-- ones out). A comment's own author deletes it for real.
CREATE TABLE IF NOT EXISTS feed_comments (
  id         INTEGER PRIMARY KEY AUTOINCREMENT,
  event_id   INTEGER NOT NULL REFERENCES feed_events(id) ON DELETE CASCADE,
  username   TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE,
  body       TEXT NOT NULL CHECK (length(body) BETWEEN 1 AND 300),
  hidden     INTEGER NOT NULL DEFAULT 0 CHECK (hidden IN (0, 1)),
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_feed_comments_event ON feed_comments(event_id, id);

-- Notifications need no table of their own: a notification is a cheer or a comment on one of
-- your posts (or a comment on a post you commented on) that is NEWER than the time you last
-- opened the Community tab. This table remembers that time, one row per player. It is its
-- own table (not a column on `users`) so that no existing table has to change. A player with
-- no row has never opened the tab. Times are CURRENT_TIMESTAMP text (UTC), like created_at.
CREATE TABLE IF NOT EXISTS feed_state (
  username TEXT PRIMARY KEY REFERENCES users(username) ON DELETE CASCADE,
  seen_at  TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- ---------------------------------------------------------------- squad streak
-- The popup behind the flame in the top bar. app.py creates these tables by itself at start-up
-- (check_schema), so running init_db.py is not required; they are listed here so this file stays complete.
-- The most members a squad may hold is SQUAD_MAX_MEMBERS in app.py (10 now), NOT a limit in this file,
-- so making squads bigger later never needs a table change.

-- One row per player per day they finished an activity (a duel, a practice run, a bot match...). It feeds
-- the week calendar in the popup and the squad check. day is a YYYY-MM-DD date in IST, like last_active_date.
CREATE TABLE IF NOT EXISTS activity_days (
  username TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE,
  day      TEXT NOT NULL,
  PRIMARY KEY (username, day)
);

-- A squad and its shared streak. last_complete_date is the last day every needed member played.
CREATE TABLE IF NOT EXISTS squads (
  id                 INTEGER PRIMARY KEY AUTOINCREMENT,
  name               TEXT NOT NULL,
  created_by         TEXT NOT NULL,
  current_streak     INTEGER NOT NULL DEFAULT 0,
  longest_streak     INTEGER NOT NULL DEFAULT 0,
  last_complete_date TEXT,
  created_at         TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Who is in which squad. username is UNIQUE: a player is in at most ONE squad. joined_date (IST) is how the
-- app knows who a squad needs on a given day: only members who joined BEFORE that day.
CREATE TABLE IF NOT EXISTS squad_members (
  squad_id    INTEGER NOT NULL REFERENCES squads(id) ON DELETE CASCADE,
  username    TEXT NOT NULL UNIQUE REFERENCES users(username) ON DELETE CASCADE,
  joined_date TEXT NOT NULL,
  PRIMARY KEY (squad_id, username)
);

-- "X invited you to a squad". created_at / responded_at are the server's time.time(). An unanswered invite
-- stops counting after SQUAD_INVITE_SECONDS. The partial index allows only ONE open invite per squad and player.
CREATE TABLE IF NOT EXISTS squad_invites (
  id           INTEGER PRIMARY KEY AUTOINCREMENT,
  squad_id     INTEGER NOT NULL REFERENCES squads(id) ON DELETE CASCADE,
  from_user    TEXT NOT NULL,
  to_user      TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE,
  status       TEXT NOT NULL DEFAULT 'pending'
               CHECK (status IN ('pending', 'accepted', 'declined', 'expired')),
  created_at   REAL NOT NULL,
  responded_at REAL
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_squad_invite_open ON squad_invites(squad_id, to_user) WHERE status = 'pending';
CREATE INDEX IF NOT EXISTS idx_squad_invite_to ON squad_invites(to_user, status);

-- ============================================================================
-- SKILL TREE (profile -> View skill tree): a PRIVATE self-reported tracker, like a journal.
-- Nothing here is checked against duels or practice, gives XP, or is shown to other players.
-- Nothing here changes an existing table, so  python init_db.py  is enough (no reset). app.py also creates it
-- by itself at start-up (add_skill_schema), so both ways end with the same table.
--  * One row = one UNLOCKED topic. A locked topic has no row. Chapter / subject / class boxes have no rows:
--    the page lights them up when any topic under them is unlocked.
--  * node_id is a topic id made in skill_syllabus.py (for example 11m-sets-power-set). There is NO foreign key
--    on it: the syllabus is a Python file, not a table. A topic removed from the file keeps its row, unused.
--  * questions is typed by the player (0 to 99999); level is basic / intermediate / mastered.
-- ============================================================================
CREATE TABLE IF NOT EXISTS skill_progress (
  username    TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE,
  node_id     TEXT NOT NULL,
  questions   INTEGER NOT NULL DEFAULT 0 CHECK (questions >= 0 AND questions <= 99999),
  level       TEXT NOT NULL DEFAULT 'basic' CHECK (level IN ('basic', 'intermediate', 'mastered')),
  unlocked_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at  TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (username, node_id)
);
