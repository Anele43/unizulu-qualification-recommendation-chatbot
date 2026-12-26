# UNIZULU Intelligent Qualification Recommendation System

## What this is

A university project (module 4CPS212, second year software engineering,
University of Zululand). A multilingual chatbot that answers questions
about UNIZULU qualifications and recommends study options based on a
high school learner's subjects, marks and interests.

**Due: 30 September 2026.**

I am responsible for the **backend** and the **frontend**. Other group
members handle the documentation.

## Non-negotiable project rules

These come from the project brief and override convenience:

1. **Plagiarism of AI-generated content means a mark of zero for every
   group member.** I must understand and be able to verbally defend
   every line of this codebase without notes. When you write code,
   explain what it does and why. If I can't explain it to my project
   leader, it doesn't ship.
2. **Copied code or documentation means zero for everyone.** No pasting
   from Stack Overflow or GitHub without understanding and rewriting.
3. Marks are individual, not shared. My contribution is peer-reviewed.

## How I want to work with you

- **One step at a time.** Do not send five files at once or batch
  instructions. Give me one file or one change, wait for me to run it
  and report back, then move on.
- **Put code in chat.** I copy it into VS Code myself. Don't silently
  edit files unless I ask you to.
- **Explain after every piece of code** — what it does and why it's
  built that way.
- If something I ask for is a bad idea, say so.

## Marking rubric (100 marks)

| Section | Marks |
|---|---|
| Documentation – organisation and structure | 10 |
| Documentation – professionalism | 10 |
| Documentation – technical correctness (UML) | 40 |
| Demonstration – system functionality | 30 |
| Overall presentation and discussion | 10 |

UML is the single biggest component. Design decisions need to be
explainable and documented, not just working.

Bonus marks are available for: best practices in chatbot design,
functional accuracy and variety of recommendations, and support for
additional SA indigenous languages.

## Languages

Six supported, codes used consistently everywhere (filenames, API
fields, dict keys):

| Code | Language |
|---|---|
| en | English |
| zu | isiZulu |
| xh | isiXhosa |
| ss | siSwati |
| st | Sesotho |
| af | Afrikaans |

isiZulu is required by the brief. The other four are for bonus marks.

**All non-English content must be verified by first-language speakers
before submission.** The word lists and any translations currently in
the repo are AI-generated placeholders and are not trustworthy. Never
generate new isiZulu/isiXhosa/siSwati/Sesotho corpus content and
present it as final — mark it clearly as needing verification.

## The frontend

Lives in `../frontend`, served by FastAPI itself. **Plain HTML, CSS and
JavaScript - no framework, no build step, no node_modules.**

Why that choice, for the viva: every line is defensible, the pages open by
double-clicking if the server ever misbehaves, and FastAPI serving them means
the site and the API share one origin, so there is no CORS to go wrong in
front of a marker. React would have added a bundler, JSX and a toolchain to
explain, and roughly two of the remaining days.

### Pages

| File | What it is |
|---|---|
| `index.html` | Landing page. Faculties, Courses, About, FAQ and Contact are sections on it, reached by the nav scrolling down. |
| `pages/chatbot.html` | The conversation. Dark, with "Powered by Claude" under the assistant's name. |
| `pages/aps-calculator.html` | Subject drop-downs and percentages in; APS, a level-by-level breakdown and every matching programme (grouped by faculty) out. Calls `POST /calculator` (`services/aps_service.py`), which uses the same APS and eligibility code as the chatbot. |

**No accounts on the website.** The register, login, forgot-password and
dashboard pages were removed from the site (kept in
`../_removed_account_pages/` in case they are wanted back). Every visitor is
anonymous: the chatbot remembers their marks and their chosen goal for the
conversation only, in `ChatSession`. The backend account API (`/auth/*`,
`/me/*`) and its tests are still in place but nothing on the site calls them.

### The three files that hold it together

- `assets/css/theme.css` — the design system. Colours, type scale and spacing
  as CSS variables, so the UNIZULU teal is defined once rather than in forty
  places.
- `assets/js/api.js` — the only file that knows the backend exists. Every page
  calls `api.sendMessage(...)`, `api.faculties()`; none of them build a URL.
- `assets/js/components.js` — the nav and footer, written once and injected
  into every page. Built in JavaScript rather than fetched from a partial
  because a browser refuses `fetch()` on a `file://` page, which would leave
  every page with an empty nav when opened by double-clicking.

### Images

Four files go in `frontend/assets/img/` — see the README there for the exact
filenames. **Nothing breaks if they are missing:** the hero falls back to a
teal gradient and the crest falls back to a gold "UZ" circle, so the site can
be demonstrated before the images are in.

### Two frontend rules worth defending

**No arithmetic in JavaScript.** The APS, the verdict and the gap all come
from `GET /me/progress`. If the dashboard did its own sums there would be two
implementations of the APS, and the day they disagreed the learner would be
told one thing on the page and another by the chatbot. The one exception is
the small level chip beside each mark box, which is a live preview and is
labelled as one.

**`textContent`, never `innerHTML`, for anything from outside.** A learner's
own message goes straight back onto the chat page. As HTML it could run
script, and the session token is in `localStorage`. Building every bubble with
`createElement` and `textContent` is what makes that trade-off safe.

## Architecture

Four layers. Each one only talks to the layer below it:

    frontend/              the website, served as static files by FastAPI
    app.py, api/           web layer - JSON in, JSON out, no logic
    chatbot.py, services/  orchestration - runs the pipeline, talks to Claude
    core/                  single-purpose modules, all deterministic
    db/                    SQLite: every SQL statement in the system

### The rule that governs the whole design

**The rule engine decides. The language model only explains.**

Claude does not know UNIZULU's prospectus. Asked for an APS requirement from
its own knowledge it produces a plausible number, and a plausible number is
worse than none - the learner cannot tell it is wrong, and functional accuracy
is a marking criterion.

So every fact is computed first by our own code (`aps_calculator`,
`recommender`, `progress_tracker`), and those results plus the reply our
template engine already produced are handed to Claude inside a FACTS block.
Claude's only job is to reword it warmly in the learner's language. The system
prompt forbids inventing a requirement, forbids contradicting the FACTS block,
and requires it to say "I don't have that" when the block does not cover the
question.

`llm_service.generate()` and `classify_intent()` return None on any failure - no key, no internet, a
timeout, a rate limit, a refusal - and the caller then uses the template reply
it already had. So **the chatbot works completely with no API key**, and a bad
connection cannot break a live demonstration. Every one of the 370 tests runs
with the model switched off, which is the proof.

Message flows through a pipeline, driven by `chatbot.py`:
incoming message (FastAPI)
-> language_detector which of the six languages
-> corpus_loader do we have patterns for that language
-> intent_classifier what is being asked
-> entity_extractor subjects, marks
-> recommender APS + subject matching
-> response_generator reply in the same language


The corpus (intent patterns) feeds the classifier. The qualification
data feeds the recommender. Both are JSON, deliberately kept out of
Python so non-programmers in the group can extend them.

`app.py` contains no chatbot logic on purpose. Everything the chatbot
decides happens in `chatbot.py`, so the whole pipeline can be tested
and demonstrated with no server running, and so the component diagram is
one arrow from the web layer into the service layer.

### The five rescue rules

The single most important design idea in `chatbot.py`. The intent
classifier only knows the corpus patterns; the extractors know things the
corpus does not. When the classifier returns `fallback` but an extractor
found something, the extractor is the better witness. Tried in order of
how concrete the evidence is:

1. Subjects were extracted -> treat as marks being provided.
2. A qualification was named -> answer its requirements.
   2b. A faculty or department was named plainly (its code in capitals, or
   with the word "faculty"/"department") -> list its programmes.
3. An interest was named -> treat as a request for recommendations.
4. A mark with no recognisable subject -> say which mark we could not place.
5. The language has no corpus -> say so, instead of "I didn't understand".

Rule 1 exists because `maths 72, english 65` scores zero in every language
profile and matches no corpus pattern, so without it the chatbot replies
"I didn't understand" to the single most important message in the demo.

### Claude as the backup intent classifier

Between rule 4 and rule 5. When the rapidfuzz classifier AND rules 1-4 all
return `fallback`, `chatbot._ask_claude_for_intent()` calls
`llm_service.classify_intent()`. Claude is shown our own intent names (read
from the English section of `data/intents.json`, a few example phrases
each) plus the learner's message, and must reply with exactly one name.

- Its answer is only used if it is word-for-word one of our intent names
  AND `chatbot.py` has a handler for it. Anything else means `fallback`.
- It only picks WHICH handler runs. The handler still computes every fact,
  so "the rule engine decides" still holds.
- Python goes first because it is free, instant and deterministic; most
  messages never reach Claude, so most messages cost nothing.
- Only the message is sent - no name, no marks.
- `LLM_INTENT_BACKUP=false` in `.env` switches this job off on its own. The
  trace line `intent backup: ...` says what happened on every turn.

## Project layout

    backend/
    ├── app.py                 FastAPI - THE FILE YOU RUN to get the link
    ├── chatbot.py             the chatbot: pipeline, sessions, rescue rules,
    │                          Claude backup classifier (the orchestrator)
    ├── config.py              all tunable values live here
    ├── CLAUDE.md              this file
    ├── .env                   API key and settings - NEVER commit
    ├── .env.example           safe template to commit
    ├── .gitignore             keeps .env and the database out of git
    ├── requirements.txt
    ├── venv/                  virtual environment (never edit)
    ├── api/
    │   └── accounts.py        routes for accounts, marks, goals, progress
    ├── core/                  deterministic logic, no LLM, no database
    │   ├── language_detector.py
    │   ├── corpus_loader.py   reads data/intents.json
    │   ├── intent_classifier.py
    │   ├── aps_calculator.py
    │   ├── entity_extractor.py
    │   ├── recommender.py
    │   ├── catalogue.py
    │   ├── progress_tracker.py subject advice + term-by-term tracking
    │   ├── security.py        password hashing, tokens, timestamps
    │   └── response_generator.py
    ├── db/                    everything to do with the database
    │   ├── schema.sql         THE ER DIAGRAM
    │   ├── database.py        connections, one per operation
    │   ├── repository.py      every SQL statement in the system
    │   └── unizulu.db         SQLite, created on first run (git-ignored)
    ├── models/
    │   ├── schemas.py         chatbot request/response models
    │   └── account_schemas.py account, marks and progress models
    ├── services/
    │   ├── llm_service.py     Claude: rewording + backup intent classifier
    │   ├── aps_service.py     the APS calculator page
    │   ├── auth_service.py    register, login, who-is-this
    │   └── email_service.py   password-reset codes
    ├── data/
    │   ├── intents.json       EVERY language's intent patterns, one file,
    │   │                      one section per language code
    │   ├── qualifications.json
    │   └── responses.json
    └── tests/
        ├── conftest.py        test isolation - every test gets its own database
        └── test_*.py

## What is built and working

The supplied UNIZULU catalogue is imported into
`data/qualifications.json`. It contains 4 faculties, 36 departments,
35 subjects and 109 unique qualifications. Duplicate commerce rows at the
end of the SQL dump are intentionally imported once.

Run the tests with `venv\Scripts\python.exe -m pytest -v`.

The API runs. `python app.py` (or `uvicorn app:app --reload`), then
http://127.0.0.1:8000/docs to talk to the chatbot with no frontend.

Accounts, marks, goals and term-by-term progress all work. The Claude
integration is wired in and switches itself off cleanly when there is no API
key in `.env`.

- `config.py` — languages, paths, thresholds. Single source of truth.
- `language_detector.py` — custom detector scoring three kinds of
  evidence: lexical markers (whole words), morphological prefixes,
  orthographic cues. All six languages detected correctly on test
  sentences.
- `corpus_loader.py` — reads intent JSON, caches it, warns instead of
  crashing when a language file is missing.
- `intent_classifier.py` — rapidfuzz `token_set_ratio` against corpus
  patterns. Falls back rather than guessing below threshold.
- `aps_calculator.py` — percentage to APS level conversion, excludes
  Life Orientation from the total.
- `entity_extractor.py` — three regex patterns plus a subject alias
  table. Handles "72 for maths", "maths 72", "maths: 72", and
  "mathematics and got 68". Fuzzy-matches typos.
- `recommender.py` — scores each qualification out of 100: APS 50,
  subjects 35, interests 15.
- `response_generator.py` — template lookup with random variation and
  English fallback.
- `chatbot.py` — the orchestrator. Runs the pipeline, holds the
  conversation session, routes nine intents through a routing table, and
  applies the five rescue rules. Returns a `ChatResult` carrying the
  reply plus the full reasoning behind it.
- `schemas.py` — pydantic models. Validates incoming requests and defines
  what the outside world sees.
- `progress_tracker.py` — the grade-specific logic. `subject_advice()`
  answers the grade 10 question ("which subjects lead to nursing?") in
  PERCENTAGES rather than APS levels, because a level means nothing to a
  learner. `progress_against()` answers the grade 11/12 question ("am I still
  on track?") with one of four verdicts and per-subject advice.
  `term_trend()` compares the two most recent reports so tracking reads as
  movement, not a snapshot.
- `security.py` — scrypt password hashing with a per-password random salt,
  SHA-256 session-token hashing, and ISO-8601 UTC timestamps.
- `db/schema.sql` — five tables, heavily commented. This file is the ER
  diagram; nothing exists in the database that is not written down there.
- `db/repository.py` — every SQL statement in the project. Nothing above this
  layer writes SQL, and every value travels as a `?` parameter.
- `auth_service.py` — register, login, logout, who-is-this-request.
- `llm_service.py` — Claude, grounded on a FACTS block and always optional. Also the backup intent classifier.
- `email_service.py` — sends the password-reset code. Falls back to
  printing it in the server terminal when no SMTP server is configured, so
  the whole flow works with no mail account and no internet.
- `api/accounts.py` — the account, marks, goal, progress and password-reset
  routes.
- `app.py` — FastAPI, the file you run. `POST /chat`, `DELETE /chat/session/{id}`,
  `/health`, `/languages`, `/qualifications`, `/faculties`, `/subjects`, and
  the interactive docs at `/docs`.

Conversation state works: marks given once are remembered for the rest of
the session, so a learner can send their subjects and then ask several
questions about them. `session_id` in the request is what ties messages
together — the frontend must generate one per learner and send it every
time.

## Accounts, marks and the grade flows

A learner registers with email, first name, surname, grade (10-12) and a
password of at least 8 characters with a letter and a digit. Registration
signs them straight in and returns a token plus a `next_step` telling the
interface what to ask for next.

**Grade 10** — subject choice year. Tell the chatbot the course you want and it
answers with the subjects you need, **in percentages**, plus a warning if your
current choices would block it.

**Grade 11** — capture a report each term. `GET /me/progress` gives a verdict
(`meets`, `on_track`, `needs_work`, `off_track`), the APS gap, per-subject
advice naming the mark needed, and the trend since the last report.

**Grade 12** — asked on registration whether they are still writing matric or
have completed it. Still writing gets term tracking; completed captures final
results as `term: 0`, which beats every term when the system works out their
current marks.

### The Mathematics / Mathematical Literacy trap

The most consequential subject choice in the South African school system and
the one learners most often get wrong: Mathematical Literacy is not accepted
where Mathematics is required, which closes the door on most science,
engineering and commerce degrees.

`progress_tracker.NOT_A_SUBSTITUTE` encodes this. A learner taking Maths Lit
who aims at a qualification needing Mathematics is told plainly, their verdict
is `off_track` regardless of how good their APS is, and grade 10 learners get
the warning while they can still change.

It also changes how marks are read: a learner who took Mathematics in term 2
and switched to Maths Lit in term 3 has rows for both, and
`repository.latest_marks` drops the older one. Without that they appeared to
be taking both subjects and a Mathematics requirement they had stopped meeting
was silently satisfied.

### Privacy — these are minors' academic records

Under-18 learners' personal information and school marks, so POPIA applies.
Four things are structural rather than a habit:

1. **No password is ever stored.** scrypt hash plus a per-password random
   salt. `get_password_material()` is the only function that can read them and
   is named so that any other use stands out in review.
2. **No session token is ever stored** — only its SHA-256 hash, so a copy of
   the database file is not a set of working logins.
3. **Every marks route uses the learner id from the token**, never one from
   the URL or the body. There is no way to ask this API for somebody else's
   marks.
4. **Only first name, grade and marks go to Claude.** Never surname, never
   email. `build_facts()` has no parameter for them, so it is enforced by the
   function signature rather than by remembering — see the test that asserts
   this.

`DELETE /me` erases the account and every mark with one statement, because
every child table declares `ON DELETE CASCADE`.

For the demonstration, **use invented learners, not real classmates.**

## What is NOT built yet

In rough priority order:

1. **Save the four images** into `frontend/assets/img/` — see the README
   there. The site works without them, but the hero is a plain gradient.
2. the `zu` section of `data/intents.json` — without it, isiZulu questions are detected but
   not understood. Must be written by a first-language isiZulu speaker; do not
   let anyone, human or AI, generate it and call it done.
4. `xh`, `ss`, `st` and `af` sections in `data/intents.json` — same, for bonus marks.
5. Non-English subject aliases in `entity_extractor.py` — see the coverage
   table below. Still the biggest accuracy risk.
6. Non-English sections in `responses.json`. A DRAFT `zu` section exists
   (AI-generated, all 45 templates) and must be reviewed by a first-language
   isiZulu speaker. The isiZulu phrases in `_YEARS` and `_SUBJECT_LEVEL` in
   `chatbot.py` need the same review. Other languages: none yet.
7. Rate limiting on `/chat`. Every request with a valid key costs money, and
   nothing currently stops a loop from spending it.
8. Sessions and conversation state are in memory in `ChatService`, so
   restarting the server forgets in-progress conversations. Marks and accounts
   are in SQLite and survive. Fine for the demonstration; worth naming as a
   limitation in the documentation.

## Forgotten password, by one-time code

Three endpoints, three steps:

    POST /auth/forgot-password   email a six-digit code
    POST /auth/verify-otp        exchange a correct code for a reset token
    POST /auth/reset-password    exchange that token for a new password

**Email is optional.** With no `SMTP_HOST` in `.env` the code is printed in
the uvicorn terminal in a box you cannot miss, and the flow works completely.
To send real email, fill in the `SMTP_` settings — with Gmail you need an App
Password, not your normal password, and `config.py` says how to get one.

The properties that make a six-digit code safe, all covered by tests in
`tests/test_password_reset.py`:

- The code is stored as a hash, never in readable form.
- **Five wrong guesses kills it.** That attempt limit, not the length of the
  code, is what makes six digits safe — a million guesses would otherwise get
  through.
- It expires in ten minutes and works exactly once.
- Asking for a new code retires the previous one.
- The reset token from step 2 also works exactly once.
- Changing the password **ends every existing session**. If somebody else had
  got into the account, the reset has to push them out or it fixes nothing.
- `/auth/forgot-password` answers identically for a registered and an
  unregistered address, so it cannot be used to discover which learners exist.

`OTP_ECHO_IN_RESPONSE` in `.env` puts the code in the API response for
development. It is off by default and must stay off — with it on, anybody who
knows an email address can reset that account.

## Data that must be replaced before submission

- `data/qualifications.json` — imported from the supplied UNIZULU
  catalogue dump. Verify every programme, APS minimum and subject requirement
  against the current official prospectus before submission.
- **The APS scale follows the National Senior Certificate bands:**
  80-100 = 7, 70-79 = 6, 60-69 = 5, 50-59 = 4, 40-49 = 3, 30-39 = 2,
  below 30 = 1. Confirm whether UNIZULU excludes or weights Life Orientation
  differently before submission.

  The visible effect: a learner averaging in the fifties currently "meets" a
  qualification requiring APS 30, and a good matric learner comes out eligible
  for five of the six programmes. **A marker who knows the real scale will
  notice.** Correcting the scale is the single highest-value data fix, it is
  one JSON block, and it does not need the prospectus — the NSC scale is
  national. The programme APS minimums still do need the prospectus.
- `EXCLUDED_SUBJECTS` in `aps_calculator.py` assumes Life Orientation
  is fully excluded. UNIZULU's actual rule needs confirming.
- The `keywords` list on each qualification in `qualifications.json` is
  what the chatbot searches for when a learner names a programme. It is
  English-only and was written by guessing at learner phrasing. Extend it
  with words real learners actually use.

### Subject alias coverage — the biggest accuracy risk

`SUBJECT_ALIASES` in `entity_extractor.py` covers 14 canonical subjects.
Non-English coverage as it stands:

| Language | Subjects with an alias |
|---|---|
| Afrikaans | 11 of 14 |
| isiZulu | 2 of 14 |
| isiXhosa | 0 of 14 |
| siSwati | 0 of 14 |
| Sesotho | 0 of 14 |

This matters more than it looks. An isiZulu learner listing six subjects
has at most two recognised, so the APS is built from a third of their
marks and every qualification comes back as out of reach — a confidently
**wrong** answer, not a graceful degradation.

The code now defends against the silent version of this: unrecognised
marks are collected in `ExtractionResult.unmatched_marks` and the chatbot
says which marks it could not place. That makes the gap visible instead of
invisible. It does not close it. Closing it needs real subject names from
first-language speakers.

Also note the extractor's patterns need the English function words
"for", "in", "got", "scored" or "achieved", so only the telegraphic
`subject number` form survives translation. Natural isiZulu phrasing of
marks does not parse yet.

## Code conventions used here

- British spelling in function names (`normalise`, `tokenise`).
- Docstrings explain **why**, not just what — the documentation marks
  depend on decisions being explainable.
- Data (corpus, qualifications, response templates) lives in JSON, never
  hardcoded in Python.
- Every module has an `if __name__ == "__main__":` block with a quick
  manual smoke test.
- Caching via a module-level `_cache` variable with a leading
  underscore.
- Graceful degradation everywhere: missing files warn and return empty,
  missing templates fall back to English, missing placeholders return
  the raw template. The chatbot must never crash mid-demo.
- Confidence thresholds rather than blind guessing. Every classifier
  can return a fallback.
- Regression tests get a docstring naming the bug they prevent.

## Design decisions worth knowing

**Custom language detector instead of langdetect/fastText.** Generic
detectors confuse isiZulu, isiXhosa and siSwati because they are closely
related Nguni languages, and they need long text. Our detector uses the
`ngi-` vs `ndi-` first-person prefix distinction, which is real grammar,
and siSwati's `dv`/`dz` orthography. It is also fully explainable in a
viva, which a neural model is not.

**Ineligible qualifications are still returned, with reasons.** A
learner two APS points short should be told that, not shown an empty
list.

**APS scoring gives 44 base plus up to 6 for margin.** A flat pass/fail
made every qualification the learner met score identically, so the
ranking carried no information. This is our heuristic, not a UNIZULU
rule, and is documented as such.

**Functions don't take parameters they can derive.** For example
`format_recommendations` reads the APS from the recommendations rather
than accepting it separately, because accepting it allowed the header
and the results to disagree.

**Spelling cues corroborate, they never lead.** In `language_detector.py`,
a language's orthographic score is capped at its lexical score, so a
language that matched no whole word and no grammatical prefix scores zero
however many of its letter patterns appear. This was found by a bug: "What
does nursing require?" was detected as Afrikaans, because "does" contains
"oe" and "require" contains "ui" — two letter pairs outvoting the English
word "what". The cap keeps siSwati's `dv`/`dz` evidence working, because
real siSwati sentences also contain siSwati words.

**Intent ties are broken by pattern length.** `token_set_ratio` scores 100
whenever a pattern's words all appear in the message, however long the
message, so the one-word pattern "hello" matched entire questions
perfectly. "Hello, what are the entry requirements for nursing?" was being
answered as a greeting. When two patterns tie, the longer — more specific —
pattern wins. Length is only ever a tie-break.

**Qualification lookup is data, not code.** Each qualification carries a
`keywords` list, matched as whole words and phrases. Ties are broken by
the longest matched keyword, which is what makes "social work" beat the
bare word "work". A genuine tie returns no winner and the chatbot asks
which was meant rather than guessing.

**The interest vocabulary comes from the qualification data.** Rather than
a list of interests written in Python, `find_interests` reads the
`interests` tags out of `qualifications.json`, so adding a qualification
with a new tag immediately extends what the chatbot recognises. It matches
the tags themselves and not synonyms, so "I like computers" finds nothing —
a synonym table in the JSON is the natural next improvement.

**Unrecognised marks are reported, not dropped.** See the alias coverage
section above. An APS built from four of a learner's seven subjects is not
a small error, it is the wrong answer.

**Ineligible results are returned with reasons, and the trace is part of
the response.** Every `/chat` reply carries a `trace` listing what each
pipeline stage decided. It exists for the demonstration: being able to
show which module made which decision is worth more than the answer.

**Advice is given in percentages, never APS levels.** A qualification
requiring "mathematics at level 4" means nothing to a grade 10 learner.
`aps_calculator.level_to_minimum_percentage()` reverses the scale so the
chatbot says "you need at least 40% for mathematics" — something they can act
on. It reads the scale from the data, so correcting the scale corrects the
advice.

**Four progress verdicts, not pass/fail.** "Two points short" and "fifteen
points short" need different advice, and a learner who already qualifies needs
to hear that too. `ON_TRACK_APS_TOLERANCE` in config.py is the boundary, and
it is our heuristic, not a UNIZULU rule.

**`progress_tracker` and `recommender` share one eligibility rule.** A test
asserts they agree, because the chatbot telling a learner they are on track for
something the recommender would refuse is the worst bug this system could have.

**Raw SQL, not an ORM.** Every line has to be defensible in a viva. An ORM
hides the SQL that the ER diagram describes and adds behaviour — lazy loading,
session identity, migrations — that would have to be explained before the
actual design could be. With `sqlite3`, schema.sql and repository.py are the
whole story.

**A connection per operation, not one shared connection.** FastAPI runs sync
endpoints in a thread pool, and a shared sqlite3 connection raises across
threads. `check_same_thread=False` silences that without making anything safe.
Opening a connection is a file handle, not a network round trip.

**scrypt for passwords, plain SHA-256 for tokens.** This looks inconsistent and
is correct: a password is short and human-chosen, so the hash must be slow to
make guessing expensive. A token is 256 bits of OS randomness — there is
nothing to guess, and slowness would be paid on every authenticated request.

**A failed login never says which half was wrong**, and an unknown email still
does the work of hashing a password, so response timing cannot be used to
discover which addresses are registered.

**The APS level is never stored.** The `marks` table holds only the percentage;
the level is derived on read. One fact, one source — the same rule that made us
remove the `aps` parameter from `format_recommendations`. It also means
correcting the APS scale corrects every historical record at once.

## Commands

Run from the backend folder:

```bash
venv\Scripts\activate                  # Windows - activate the environment
pip install -r requirements.txt        # once, to get the anthropic package
python app.py                          # start the site + API on port 8000
uvicorn app:app --reload               # the same, started by uvicorn
python -m pytest -v                    # run all the tests
python -m core.<module>                # run one module's smoke test
python chatbot.py                      # whole conversation, end to end
python -m services.llm_service         # check Claude is reachable
```

Then http://127.0.0.1:8000 for the website, or http://127.0.0.1:8000/docs
for the interactive API page. F5 in VS Code does the same (launch.json).

Note: `--reload` only watches `.py` files. After editing a JSON data file,
restart the server, or start it with
`uvicorn app:app --reload --reload-include "*.json"` — the loaders
cache their data, so a running server will not pick up JSON edits.

Environment: Windows, PowerShell, Python 3.11.9.

## Known outstanding issue

None blocking. The `response_generator.py` issue is closed: the file had a
stray backtick on line 30 that stopped the module importing at all, and
the documented removal of the `aps` parameter had never actually been
applied. Both are fixed and verified — `python -m core.response_generator`
now prints an intro line of "APS of 19" above results reading "yours: 19".

Two things to be aware of rather than fix:

- `INTENT_CONFIDENCE_THRESHOLD` was removed from `config.py` because
  nothing read it. The classifier's only gate is `FUZZY_MATCH_THRESHOLD`
  (82, on rapidfuzz's 0-100 scale). If asked in the viva which threshold
  gates the classifier, that is the answer.
- `recommender.py` calls `calculate_aps()` and then discards its `levels`
  and `excluded` fields, rebuilding the levels itself. Harmless today, but
  it means a recommendation cannot show the Life Orientation exclusion
  without recalculating.

