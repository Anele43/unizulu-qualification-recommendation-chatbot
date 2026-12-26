# UniGuide: Project Brief for Writing the SDD, SRS and STD

This file briefs an AI assistant (you) on a finished university software project, so that you can help the project group write and correct its design documents. Everything below was checked against the actual code on 28 September 2026. Where this brief and the existing documents disagree, **this brief reflects the current code**; the existing documents are out of date (see section 15).

---

## 0. Read this first: who you are helping and the rules you must work within

**The group.** A second-year software engineering group at the University of Zululand (UNIZULU), module **4CPS212**. Their project is "UNIZULU Intelligent Qualification Recommendation System", branded **UniGuide**. **The documents are due 30 September 2026.** One member built the backend and frontend; the other members are responsible for the documentation.

**The academic integrity rule (non-negotiable).** The project brief states that **plagiarism of AI-generated content means a mark of zero for every group member**, and copied documentation also means zero for everyone. Marks are individual and peer-reviewed, and group members may be questioned on the work in a viva. Therefore:

- Help the group **understand** the system and **structure** their documents: explain designs, propose section outlines, list what each diagram must contain, check their drafts for technical errors, and answer questions.
- Do **not** produce finished prose for them to paste in as their own. When they ask for text, give them the points to cover and let them write it; then review what they wrote.
- UML diagrams: explain what belongs in each diagram and check theirs for correctness. If they ask you for diagram code (PlantUML/Mermaid) as a starting point, say plainly that they must understand every element and be able to redraw and defend it.
- If a request would have you ghost-write a whole document, point out the zero-mark rule and offer the outline-and-review approach instead.

**Marking rubric (100 marks)**

| Section | Marks |
|---|---|
| Documentation: organisation and structure | 10 |
| Documentation: professionalism | 10 |
| Documentation: technical correctness (**UML**) | **40** |
| Demonstration: system functionality | 30 |
| Overall presentation and discussion | 10 |

UML is the single biggest component. Bonus marks exist for best practice in chatbot design, functional accuracy and variety of recommendations, and support for additional South African indigenous languages (this system supports six languages; isiZulu is required, the other four are for bonus).

**Placeholders the group must fill in themselves:** group name/number, member names and student numbers, lecturer's name, who wrote which section, and who verified each non-English language (see section 14).

---

## 1. What the system is (one paragraph)

UniGuide is a web-based, multilingual chatbot and study-planning website that helps South African high-school learners (grades 10 to 12) decide what to study at the University of Zululand. A learner types questions in any of six languages (English, isiZulu, isiXhosa, siSwati, Sesotho, Afrikaans) and their subjects and marks in any format ("maths 72, english 65"). The system calculates the learner's Admission Point Score (APS), checks every UNIZULU programme's APS and subject requirements, recommends programmes with reasons, tracks whether the learner is on track for a chosen goal, advises grade 10 learners on subject choice, maps careers to programmes ("I want to be a lawyer"), explains how to apply through the Central Applications Office (CAO), and politely redirects off-topic or inappropriate messages. A separate APS Calculator page does the same calculation through a form.

**The central design rule, which the documents must explain:**
> **The rule engine decides. The language model only explains.**

All facts (APS, eligibility, subject gaps, programme requirements) are computed by deterministic Python code from the project's own data. The large language model (Anthropic's Claude) is given those facts and only turns them into a natural reply in the learner's language. It is never allowed to invent an APS or requirement. If the model is unavailable (no API key, no internet, timeout), the chatbot still works fully using its own template replies.

---

## 2. Technology stack

| Layer | Technology | Why (for the design rationale) |
|---|---|---|
| Frontend | Plain HTML, CSS, JavaScript. No framework, no build step | Every line defensible in a viva; pages served by the backend so site and API share one origin (no CORS issues) |
| Web/API | Python 3.11, **FastAPI**, Uvicorn, Pydantic v2 | Automatic request validation and interactive API docs at `/docs` |
| Fuzzy matching | **rapidfuzz** | Intent classification tolerant of phone typing and typos |
| Language model | **Anthropic Claude** via the official `anthropic` Python SDK. Model is configurable in `.env` (`LLM_MODEL`; currently `claude-sonnet-5`, code default `claude-haiku-4-5-20251001`) | Rewording, multilingual replies, career mapping, backup intent classification |
| Database | **SQLite** (file `backend/db/unizulu.db`), raw parameterised SQL | No database server needed for a demonstration; SQL visible for the ER design |
| Catalogue data | JSON files (`qualifications.json`, `intents.json`, `responses.json`) | Non-programmers in the group can edit data without touching Python |
| Testing | pytest, httpx (FastAPI TestClient) | 374 test functions (531 test cases after parametrisation) |
| Config | python-dotenv, `backend/.env` | API key and switches kept out of code |

---

## 3. Architecture

### 3.1 Layers (for the component/package diagram)

Four backend layers plus the frontend. Each layer only calls the layer below it.

```
frontend/                 Presentation: static pages, served by FastAPI
backend/app.py, api/      Web layer: HTTP routes, JSON in/out, validation, no business logic
backend/chatbot.py,       Orchestration/service layer: runs the chat pipeline, talks to Claude,
        services/         handles accounts and the APS calculator page
backend/core/             Domain layer: single-purpose deterministic modules (no network, no DB)
backend/db/               Data layer: every SQL statement lives in repository.py
backend/data/             Catalogue and language data (JSON), read-only at runtime
```

External system: the **Anthropic Claude API** (optional; called only from `services/llm_service.py`).

### 3.2 Folder and file map

```
project2/
├── frontend/
│   ├── index.html                 Home page (hero, how it works, faculties, courses, about, FAQ, contact)
│   ├── pages/chatbot.html         The chat page
│   ├── pages/aps-calculator.html  APS calculator form
│   └── assets/
│       ├── css/theme.css          Design system: colour tokens, type scale, spacing, components
│       ├── css/home.css, chat.css, aps.css
│       ├── js/api.js              The ONLY file that talks to the backend (works out the API address)
│       ├── js/components.js       Builds the shared navigation bar and footer on every page
│       ├── js/home.js             Home page: faculties, course list with filter and "show more", language banner
│       ├── js/chat.js             Chat page: messages, suggestions, recommendation cards, trace view
│       └── js/aps.js              APS calculator page
├── backend/
│   ├── app.py                     FastAPI app: chat, catalogue, calculator, health routes; serves frontend
│   ├── api/accounts.py            Account API router (/auth/*, /me/*) - kept, but not used by the website
│   ├── chatbot.py                 ChatService: the whole chat pipeline (the heart of the system)
│   ├── config.py                  All settings and thresholds in one place
│   ├── core/
│   │   ├── language_detector.py   Custom 6-language detector
│   │   ├── corpus_loader.py       Loads intent patterns from intents.json
│   │   ├── intent_classifier.py   Fuzzy intent matching (rapidfuzz)
│   │   ├── entity_extractor.py    Pulls subjects and marks out of free text
│   │   ├── aps_calculator.py      Percentage -> level -> APS total
│   │   ├── recommender.py         Scores and ranks every qualification
│   │   ├── progress_tracker.py    Grade 10 subject advice and grade 11/12 progress verdicts
│   │   ├── response_generator.py  Renders template replies in the right language
│   │   ├── catalogue.py           Subject-to-qualification lookups
│   │   └── security.py            Password hashing and token generation
│   ├── services/
│   │   ├── llm_service.py         Every call to Claude: facts block, system prompt, fallbacks
│   │   ├── aps_service.py         Backs the APS calculator page
│   │   ├── auth_service.py        Register, login, logout, password reset
│   │   └── email_service.py       Sends password reset codes (SMTP; optional)
│   ├── models/schemas.py, account_schemas.py   Pydantic request/response models
│   ├── db/schema.sql, database.py, repository.py
│   ├── data/qualifications.json, intents.json, responses.json
│   ├── tests/                     16 test files
│   └── docs/SDD.md, SRS.md, STD.md   Existing documents - OUT OF DATE (section 15)
└── _removed_account_pages/        Login/register/dashboard pages removed from the site, kept for reference
```

### 3.3 Deployment (for the deployment diagram)

- One machine runs **one process**: Uvicorn serving the FastAPI app, which serves both the API and the static frontend.
- Started with `python -m uvicorn app:app --host 0.0.0.0 --port 8000` from `backend/` (VS Code "UniGuide: website + API" launch configuration does this). Listening on `0.0.0.0` lets phones and laptops on the same Wi-Fi open the site at `http://<computer's IP>:8000`.
- SQLite database file on the same machine, created automatically at start-up from `schema.sql`.
- Outbound HTTPS from the server to the Anthropic API (optional).
- Clients: any browser on desktop, tablet or phone. The layout is responsive (checked at 360px, 768px, 1024px and desktop widths).

---

## 4. The chat pipeline in detail (for sequence and activity diagrams)

Entry point: `POST /chat` with `{message, session_id, language?}` → `ChatService.handle_message()` in `chatbot.py`.

`handle_message()` runs `_run_pipeline()` and then records the exchange in the session's short conversation history.

**Stages of `_run_pipeline()`:**

0. **Session and learner context.** Get or create the in-memory `ChatSession` for this `session_id` (remembers subjects and marks, interests, last language, goal, and the last 12 messages). If a signed-in learner is attached (account API only), load their saved marks and goal from the database.
1. **Language decision** (`_decide_language`). Priority: explicit language from the caller → confident detection by `language_detector.detect()` → the language the session was already using → English. (The website no longer sends a language; the learner just types.)
2. **Corpus check.** Does `intents.json` have patterns for that language? (Currently English and isiZulu do.)
3. **Intent classification** (`intent_classifier.classify`). Fuzzy-matches the message against that language's patterns; below the confidence threshold it returns `fallback`.
4. **Entity extraction** (`entity_extractor.extract`). Finds subjects and marks in many phrasings and languages (aliases such as "maths", "izibalo", "wiskunde"), subjects mentioned without marks, and numbers it could not place. Also finds interests (e.g. "computers", "animals").
5. **Rescue rules.** If the classifier said `fallback` but an extractor found something concrete, trust the extractor:
   1. Subjects and marks were extracted → treat as "here are my marks".
   2. A qualification was named → answer its entry requirements. (2b: a faculty or department named plainly → list its programmes.)
   3. An interest was named → give recommendations.
   4. A mark with no recognisable subject → tell the learner which number could not be placed.
6. **Claude backup classifier.** If still `fallback`, `llm_service.classify_intent()` shows Claude the project's own intent names (with example phrases) and the message. Claude may only answer with one of those names; any other answer is discarded.
7. **Rule 5, used only when Claude is unavailable.** If still `fallback` and the language has no corpus, reply that the system can read the language but cannot yet parse questions in it. (With Claude available, the message instead goes to the fallback handler and Claude answers it in the learner's language.)
8. **Handler.** One handler method per intent computes the facts and a template reply (see the table below).
9. **Language model wording** (`_polish_with_llm`). Builds the FACTS block and asks Claude to write the final reply. Skipped (template kept) if Claude is unavailable or fails, or if the reply is a complete long list the learner asked for (so no programme is dropped).
10. **Result.** A `ChatResult` goes back as JSON: reply, language, intent and confidence, subjects, APS, recommendations, target and progress, `used_llm`, and a **trace** (one line per stage, which the chat page can show so a marker can see how an answer was reached).

**Intents and their handlers** (English and isiZulu corpora both have all of these):

| Intent | What it does |
|---|---|
| `greeting`, `goodbye`, `thanks` | Social replies |
| `ask_faculties` | Lists UNIZULU's faculties |
| `ask_how_to_apply` | CAO application guidance |
| `ask_entry_requirements` | Requirements of a named programme, plus the learner's standing if marks are known |
| `ask_recommendation`, `provide_subjects_and_marks` | Calculate APS and recommend programmes |
| `state_career_goal` | Record a target programme ("I want to study nursing") and give next steps |
| `ask_subject_advice` | Grade 10: which subjects to choose for a programme |
| `ask_progress` | Grade 11/12: on track for the goal? |
| `ask_duration` | How long a programme takes |
| `ask_department_of`, `ask_faculty_of` | Where a programme sits |
| `list_qualifications` | List programmes (by faculty, department or APS) |
| `fallback` | Not understood; with Claude on, Claude answers (careers, off-topic, etc.) |

**Conversation memory.** The last 12 messages of the session are sent to Claude with each request, so follow-ups like "what jobs can I do with that degree?" refer to the programme discussed earlier. Sessions are in server memory and are lost on restart.

---

## 5. The language model design (`services/llm_service.py`)

**Two jobs:** (1) `generate()` writes the final reply; (2) `classify_intent()` is the backup intent classifier.

**The FACTS block** (compact JSON sent with every reply request) contains:
- `language_hint`: the detector's guess at the language
- `data_warning`: says the catalogue data is placeholder data to be confirmed against the official prospectus
- `subject_level_minimum_percent`: the lowest percentage for each subject level, read from the same APS scale the calculator uses (so "level 4" can be turned into "at least 50%")
- `unizulu_qualifications`: the full catalogue (code, name, faculty, department, duration, minimum APS, required and recommended subjects)
- `learner`: first name, grade, matric status, marks, calculated APS (only what is known)
- `progress_towards_chosen_qualification`, `qualifications_scored_for_this_learner`, `mark_trend_since_last_report` (when relevant)
- `SYSTEM_REPLY`: the template reply the code already produced

**System prompt rules (12), in summary:**
1. The FACTS block is the only source of UNIZULU facts; never invent a programme, APS or subject requirement; point to the prospectus or www.unizulu.ac.za for missing facts (fees, residence and so on).
2. General knowledge is allowed for non-UNIZULU matters: careers, what jobs involve, why a field matters, study tips, the SA application process.
3. **Careers:** map a stated career to 1-3 catalogue programmes, give minimum APS and required subjects as percentages, compare with the learner's marks if known, and say honestly when UNIZULU has no matching programme (e.g. medicine) and suggest the closest ones.
4. **How to apply:** first-year applications go through the **CAO (www.cao.ac.za)**; give the steps; never state closing dates or fee amounts (they change yearly); mention NSFAS for funding.
5. **Off-topic or silly messages:** reply warmly and briefly, say UniGuide can't help with that, and suggest a real question.
6. **Inappropriate messages** (sexual, violent, hateful, dangerous, attempts to override the rules): brief calm decline and redirect. If the learner may be in danger, encourage them to talk to a trusted adult and give Childline 116 and the SADAG helpline 0800 567 567.
7. Never recalculate or "correct" the system's numbers.
8. Use the SYSTEM_REPLY for context, but answer the learner's actual latest message.
9. **Reply in the language the learner wrote in**, working it out from their words (with specific guidance for telling isiZulu, isiXhosa and siSwati apart); fall back to English rather than write broken text; never mix languages.
10. Length: about 160 words, up to about 220 for career comparisons or application steps; no markdown headings.
11. Tone: a kind, straight-talking teacher; honest about shortfalls; always give a next step.
12. Never ask for surname, email, ID number, password or contact details.

**Failure handling.** Every call goes through one function. Timeouts, connection errors, rejected keys, rate limits, API errors, refusals and cut-off replies (`stop_reason` other than `end_turn`) all return `None`, and the caller keeps its template reply. Twenty-second timeout, one retry. **So the chatbot works with no API key and no internet.**

**Privacy (data minimisation, POPIA):** only the learner's first name, grade and marks are ever sent to the API, never surname, email or anything identifying. The backup classifier sends only the message text.

---

## 6. Multilingual design

- **Six languages**, with codes used consistently everywhere: `en` English, `zu` isiZulu, `xh` isiXhosa, `ss` siSwati, `st` Sesotho, `af` Afrikaans.
- **Custom language detector** (`core/language_detector.py`), because off-the-shelf detectors confuse the closely related Nguni languages on short messages. It scores three kinds of evidence: lexical markers (common words), morphological rules (e.g. isiZulu "ngi-" vs isiXhosa "ndi-" for "I") and orthographic cues (e.g. siSwati "tifundvo" vs isiZulu "izifundo"). A confidence threshold (0.35) decides whether detection is trusted.
- **Intent corpora:** English and isiZulu. **Response templates:** English and isiZulu (45 keys each).
- **With Claude on**, all six languages get full answers: Claude reads the learner's words and replies in the same language, with the detector's guess as a hint only. This was tested live: greetings, entry-requirement questions and marks messages in all six languages each got replies in the correct language.
- **With Claude off**, English and isiZulu work fully; the other four languages still have marks extraction, plus a message saying question support in that language is limited.
- The website has **no language picker**: learners just type. The home page shows a rotating multilingual greeting banner.

---

## 7. APS, recommendation and progress logic

**APS** (`core/aps_calculator.py`): each subject percentage is converted to a level using the `aps_scale` table in `qualifications.json` (101 entries, one per percentage 0-100), and the levels are added up. **Life Orientation is excluded** (`EXCLUDED_SUBJECTS`). The group should verify UNIZULU's exact rule against the prospectus. `level_to_minimum_percentage()` converts back from a level to a target percentage.

**Recommendation scoring** (`core/recommender.py`), out of 100 per qualification:
- APS: **50** points (meets the programme's minimum APS)
- Required subjects: **35** points (proportion of required subjects held at the required level)
- Interests: **15** points (overlap between the learner's interests and the programme's interest tags)

**Eligibility is separate from the ranking score:**
```
eligible = APS achieved >= APS required
           AND no required subject is missing
           AND no required subject is below its minimum level
```
Eligible programmes are listed first. Ineligible ones keep their reasons ("APS 26, needs 30", "Mathematics level 3, needs 4"). Mathematical Literacy is not accepted where Mathematics is required.

**Progress tracking** (`core/progress_tracker.py`):
- **Grade 10** (`subject_advice`): which subjects to take for a chosen programme, with required levels as percentages and warnings (e.g. choosing Maths Literacy blocks a programme needing Mathematics).
- **Grades 11/12** (`progress_against`): APS now vs required, per-subject gaps, and a verdict: `meets`, `needs_work` (APS fine but a subject short), `on_track` (within 3 APS points, `ON_TRACK_APS_TOLERANCE`) or `off_track`, plus concrete advice.
- The same code backs the chatbot and the APS Calculator page, so they can never disagree.

---

## 8. Data design

**Catalogue (`backend/data/qualifications.json`)**, imported from a supplied SQL dump:

| Collection | Count |
|---|---|
| Faculties | 4 |
| Departments | 36 |
| Subjects | 35 |
| Qualification rows | 109 (105 unique names; duplicates from the dump are shown once) |
| APS scale entries | 101 |

Programmes by faculty: Science, Agriculture and Engineering 52; Commerce, Administration and Law 32; Humanities and Social Sciences 22; Education 3. Minimum APS ranges from 22 to 30.

Each qualification has: `code`, `name`, `faculty`, `faculty_name`, `department`, `department_code`, `duration_years`, `min_aps`, `admission_requirements` (original text), `required_subjects` (subject → minimum level), `recommended_subjects`, `interests` (tags), `keywords`.

**The catalogue data is placeholder data for a student project and has not been verified against the official UNIZULU prospectus.** The system says so to learners.

**`intents.json`**: intent names with example patterns for `en` and `zu`. **`responses.json`**: reply templates for `en` and `zu`, several phrasings per key (chosen at random so the bot does not repeat itself).

**SQLite database (`db/schema.sql`)**, holding learner-owned data only (the catalogue is not in the database):

| Table | Purpose / key columns |
|---|---|
| `learners` | id PK, email (unique), first_name, surname, grade, matric_status, password_hash, password_salt |
| `marks` | id PK, learner_id FK, subject, percentage, grade, term (term 0 = final result) |
| `learner_targets` | id PK, learner_id FK, qualification_code, is_current (history of goals kept) |
| `auth_sessions` | token_hash PK, learner_id FK, expires_at |
| `chat_messages` | id PK, learner_id FK, session_key, role, message |
| `password_reset_codes` | hashed one-time codes, expiry, attempt count |
| `password_reset_tokens` | short-lived reset tokens |

Deleting a learner cascades to all their dependent rows. **Important:** the website no longer has accounts (see section 10), so on the live site these tables are used only through the account API and its tests.

---

## 9. HTTP API (for interface design and the SRS)

**Used by the website:**

| Method | Path | Purpose |
|---|---|---|
| POST | `/chat` | Send one chat message; returns reply, language, intent, subjects, APS, recommendations, trace |
| DELETE | `/chat/session/{session_id}` | Forget a conversation (the "start over" button) |
| GET | `/qualifications` | Full catalogue |
| GET | `/faculties` | Faculties |
| GET | `/departments` | Departments |
| GET | `/subjects/{subject}/qualifications` | Programmes that require a subject |
| GET | `/calculator/subjects` | Subject list for the calculator drop-downs |
| POST | `/calculator` | Marks in → APS, level breakdown, matching programmes |
| GET | `/languages` | The six languages and whether each has a corpus |
| GET | `/health` | Service status and what data loaded |

**Account API (still implemented and tested, not used by the website):** `POST /auth/register`, `/auth/login`, `/auth/logout`, `/auth/forgot-password`, `/auth/verify-otp`, `/auth/reset-password`; `GET/DELETE /me`; `PATCH /me/matric-status`, `/me/grade`; `POST/GET /me/marks`, `DELETE /me/marks/{grade}/{term}`; `PUT/GET /me/goal`; `GET /me/progress`; `GET /subjects`; `GET /qualifications/{code}/subjects`.

Interactive API documentation is generated by FastAPI at `/docs`.

---

## 10. Frontend (for use cases, UI design and acceptance tests)

- **No accounts on the website.** Every visitor is anonymous. The chatbot remembers marks and goal for the conversation only. The register, login, forgot-password and dashboard pages were removed (kept in `_removed_account_pages/`).
- **Navigation bar:** Home, APS Calculator, Faculties, Courses, About, FAQ, Contact. The chatbot is reached from the home page's "Ask UniGuide" buttons. On small screens the links collapse into a hamburger menu.
- **Home page (`index.html`):** hero with the UNIZULU crest and "Find Your Future with UniGuide"; a **multilingual banner** ("Say Sawubona, UniGuide replies in your language", cycling through the six greetings and highlighting each language); live statistics (programme and faculty counts from the API); "How it works" in three steps; **Faculties** cards; **Courses** list with faculty filter buttons, showing **6 programmes at a time** with "Show 6 more", "Show all" and "Show fewer"; About section with language chips; FAQ; Contact; footer with a placeholder-data notice.
- **Chat page (`pages/chatbot.html`):** opens with "Hello! 👋 I'm UniGuide..."; suggestion chips; recommendation cards (up to 5); an info button that reveals the reasoning trace for each answer; a restart button that clears the session.
- **APS Calculator (`pages/aps-calculator.html`):** subject drop-downs and percentage boxes; results show the APS, a level-by-level breakdown and every matching programme grouped by faculty.
- **Visual design:** colours taken from the UNIZULU crest: midnight navy `#0A1F44`, royal blue `#13398A`, badge yellow `#F5C518`, silver-grey neutrals. All colours are CSS variables in `theme.css`.
- **Frontend rules worth defending:** no APS arithmetic in JavaScript (one implementation, on the server); everything from outside is inserted with `textContent`, never `innerHTML` (prevents script injection through chat messages); `api.js` is the only file that knows the backend's address.
- **Responsive:** works on phones, tablets and desktops; respects the "reduce motion" accessibility setting.

---

## 11. Security and privacy design

- Passwords hashed with **scrypt** (N=2^14, r=8, p=1) and a 16-byte random salt per password.
- Login tokens come from OS randomness; only their **SHA-256 hashes** are stored; sessions expire after 12 hours.
- Account routes take the learner id from the verified token, never from the URL or body.
- All SQL uses parameter binding (no SQL injection).
- Password reset: 6-digit one-time code, 10-minute expiry, 5 attempts, single use, stored hashed; a successful reset ends existing sessions; the response does not reveal whether an email is registered.
- Frontend uses `textContent` for all external text (XSS prevention).
- Language model: data minimisation (first name, grade and marks only); prompt rules resist attempts to override them; inappropriate content is declined.
- The Anthropic API key lives in `backend/.env`, never in code or the frontend.
- Known gaps to state honestly: CORS is open (`*`) for development, and the site runs over plain HTTP on the local network.

---

## 12. Testing (for the STD)

- **Framework:** pytest; API tests use FastAPI's TestClient (httpx).
- **Size:** 16 test files, 374 test functions, **531 test cases** after parametrisation.
- **All tests run with the language model switched off**, which proves the system works without Claude.
- **Current result: 517 pass, 14 fail.** These 14 were failing before the latest changes. They appear to be tests whose expected values were written against an earlier version of the catalogue: for example, one expects the name "Bachelor of Nursing Science" where the re-imported data says "B Nursing Science". Two concern how the APS level is returned from the account API. The exact cause of each has not been confirmed yet; the group should check each one, fix the test or the code, and record the outcome honestly in the STD:
  - `test_accounts_api::test_marks_come_back_with_their_aps_level`
  - `test_chat_service`: `test_ambiguous_qualification_asks_the_learner_which`, `test_faculties_are_listed_from_the_data_file`, `test_find_qualification_reports_a_tie_rather_than_guessing`, `test_interests_change_the_ranking`, `test_named_qualification_gets_its_requirements`, `test_requirements_do_not_repeat_the_qualification_name`
  - `test_llm_service::test_facts_include_the_qualification_catalogue`
  - `test_progress_tracker::test_progress_agrees_with_the_recommender`
  - `test_recommender`: `test_comfortable_margin_outranks_borderline`, `test_interests_change_the_ranking`, `test_missing_subject_is_reported`
  - `test_repository::test_the_aps_level_is_derived_not_stored`
- **Test files and what they cover:** `test_language_detector`, `test_intent_classifier`, `test_entity_extractor`, `test_calculator` (APS), `test_recommender`, `test_progress_tracker`, `test_response_templates`, `test_chat_service` (pipeline and rescue rules), `test_chat_with_account`, `test_llm_service` (facts block, prompt rules, fallbacks, history), `test_api`, `test_accounts_api`, `test_password_reset`, `test_security`, `test_repository`.
- **Manual/live tests carried out (28 Sept 2026), with Claude on:**
  - Six-language test: 3 messages in each of the 6 languages (greeting, nursing APS question, marks); all 18 replies came back in the correct language.
  - Behaviour test: career questions ("I want to be a lawyer" → LLB with APS 30 and subject percentages; follow-up "what jobs can I do with that degree?" answered using conversation memory; "I want to become a doctor" → honest "no MBChB at UNIZULU" plus Nursing); "I love computers" → Computer Science and Information Systems programmes; off-topic ("can I get a dog?", "asdfghjkl") → friendly redirect; inappropriate message → calm decline; "how do I apply?" in English and isiZulu → CAO steps.
  - Screen-size checks at 360px, 768px, 1024px and desktop widths.
  - Network test: site and chat reached from another device on the same Wi-Fi.
- Run the tests: from `backend/`, `venv\Scripts\python -m pytest -q`.

---

## 13. Key design decisions and trade-offs (for the SDD's rationale section)

| Decision | Reason | Cost / limitation |
|---|---|---|
| Rule engine decides, LLM only explains | Prevents invented APS values and requirements; functional accuracy is marked | More code than "just ask the AI" |
| LLM optional with template fallback | Works offline and without a key; a demo cannot fail on bad Wi-Fi | Without Claude, 4 of the 6 languages only get limited answers |
| Custom language detector | Generic detectors confuse Nguni languages on short texts | Word lists need first-language review |
| Fuzzy intent matching + rescue rules + Claude backup | Tolerates typos; extractors catch what patterns miss; Claude catches the rest | Three layers to explain |
| JSON catalogue, not database | Group members can edit data without SQL; easy to review | No admin interface |
| SQLite + raw SQL | No DB server; queries visible for the ER design | Single-machine only |
| Plain HTML/CSS/JS, served by FastAPI | No build tools; one origin, no CORS | More manual DOM code |
| Anonymous website (accounts removed) | Grade 10 learners shouldn't need to register; less personal data (POPIA) | Marks forgotten when the chat restarts; account API unused |
| In-memory chat sessions with 12-message history | Simple; enables follow-up questions | Lost on server restart |
| Full catalogue sent to Claude each turn | Lets Claude map any career to a real programme | Larger requests (about 30 KB) |

---

## 14. Known limitations and honesty notes (must appear in the documents)

- Catalogue data is **placeholder** and must be checked against the official UNIZULU prospectus (APS values, subject levels, the Life Orientation rule).
- **All non-English wording (isiZulu templates and corpus, detector word lists) was AI-generated and must be verified by first-language speakers.** Record who verified each language. Never present unverified translations as final.
- Chat sessions are in memory only; a server restart forgets them.
- The account API exists but the website does not use it.
- 14 tests fail because of data drift (section 12).
- The language model's replies cannot be fully predicted; the facts behind them can be.
- The site runs over HTTP on a local network; it is not deployed publicly.

---

## 15. What is wrong in the existing documents (`backend/docs/`)

The existing SDD.md, SRS.md and STD.md (version 1.0, 24 September 2026) predate major changes. When helping, flag and correct these:

- They name **Gemini** as the language model → it is **Anthropic Claude**.
- They use wrong paths: `app/main.py`, `app/api/accounts.py`, `app/services/chat_service.py`, `app/core/...`, `app/data/intents/en.json` → actually `backend/app.py`, `backend/api/accounts.py`, `backend/chatbot.py` (`ChatService`), `backend/core/...`, `backend/data/intents.json`.
- The SRS lists registration, login, reset and dashboard as website features → **the website is anonymous now**; the account API remains but is unused.
- The SRS says "English chatbot support" and that other languages have no question patterns → **all six languages are answered** (with Claude); isiZulu also has a full corpus and templates.
- The SRS lists university application process guidance as out of scope → **the chatbot now gives CAO application guidance** (without dates or fees).
- Missing features: career-to-programme mapping, "jobs for this degree", off-topic and inappropriate-message handling, conversation memory, Claude backup classifier, APS Calculator page and `/calculator` endpoints, the multilingual home banner, the paged course list, network access.
- Rescue rule 5 now applies only when Claude is unavailable.
- The SRS gives 109 unique qualifications → 109 rows, **105 unique names**.
- The deployment command is out of date → `python -m uvicorn app:app --host 0.0.0.0 --port 8000` from `backend/`.
- Test counts and results must be updated (section 12).

---

## 16. UML diagrams the documents need (40 marks: help the group get these right)

Help the group draw each of these and check them against the facts above.

1. **Use case diagram.** Actors: Learner (primary), Claude API (external system), Developer/Administrator (maintains the JSON data). Use cases: Chat with UniGuide; Provide subjects and marks; Get recommendations; Ask entry requirements; Ask career guidance; Ask how to apply; Get grade 10 subject advice; Check progress towards a goal; Calculate APS (calculator page); Browse faculties and courses; Restart conversation; View reasoning trace. «include»: Get recommendations includes Calculate APS; «extend»: Reword reply with Claude extends Chat. (Account use cases only if the group documents the unused account API, clearly marked as not exposed on the website.)
2. **Class diagram.** Main classes: `ChatService` (handle_message, _run_pipeline, _decide_language, _polish_with_llm, _ask_claude_for_intent, one _handle_* per intent), `ChatSession` (subjects, interests, language, target, history, turns; remember_subjects, remember_exchange), `TurnContext`, `ChatResult`; result classes `DetectionResult`, `IntentResult`, `ExtractionResult`, `APSResult`, `Recommendation`, `ProgressReport`, `SubjectGap`, `SubjectAdvice`; Pydantic models `ChatRequest`, `ChatResponse`, `RecommendationOut`, `CalculatorRequest`, `QualificationOut`, `LanguageOut`, `HealthResponse`. The core modules and `llm_service` are function-based, so show them as «module» / «utility» classes. Relationships: ChatService has many ChatSessions (composition, keyed by session_id); ChatService uses the core modules and llm_service; ChatResult contains Recommendations.
3. **Sequence diagrams:** (a) a marks message through the full pipeline with Claude rewording; (b) the same with Claude failing and the template fallback; (c) a career question ("I want to be a lawyer") showing the FACTS block going to Claude; (d) the APS Calculator (`POST /calculator` → aps_service → aps_calculator/recommender).
4. **Activity diagram:** the intent-resolution flow: classify → rescue rules 1-4 → Claude backup → rule 5 (only if Claude off) → handler → Claude wording or template.
5. **State machine diagram:** the chat session: New → Language known → Marks known → Goal set, with Restart back to New; or the learner's progress verdict states (off_track / on_track / needs_work / meets).
6. **Component diagram:** Frontend (home, chat, calculator) → Web API (app.py, accounts router) → ChatService / aps_service / auth_service / llm_service → core modules → repository → SQLite; llm_service → Claude API; core → JSON data files.
7. **Deployment diagram:** Client device (browser) ⇄ HTTP over local Wi-Fi ⇄ Server PC [Uvicorn/FastAPI process, static frontend files, SQLite file, JSON data, .env] ⇄ HTTPS ⇄ Anthropic API.
8. **ER diagram:** the seven tables in section 8 with their relationships (learners 1-to-many marks, learner_targets, auth_sessions, chat_messages, reset codes and tokens).

---

## 17. Suggested document outlines

**SRS (IEEE 830 style):** 1 Introduction (purpose, scope, definitions, references, overview) · 2 Overall description (product perspective, functions, user classes, operating environment, constraints, assumptions) · 3 Functional requirements (numbered FR-xx with acceptance conditions: chat, languages, marks extraction, APS, recommendations, careers, applying, off-topic handling, progress, subject advice, calculator, catalogue browsing, session reset, reasoning trace, optional LLM with fallback) · 4 Non-functional requirements (correctness, availability without LLM, privacy/POPIA, security, usability and responsiveness, performance, maintainability, portability) · 5 External interfaces (UI, API, Claude API, data files) · 6 Business rules · 7 Use case diagram and descriptions · 8 Traceability.

**SDD (IEEE 1016 style):** 1 Introduction · 2 Design goals and the "rule engine decides" principle · 3 Architecture (layers, component diagram, deployment diagram) · 4 Detailed design (chat pipeline with sequence and activity diagrams; each core module; llm_service with the FACTS block and prompt rules; aps_service) · 5 Class diagram · 6 Data design (catalogue JSON, ER diagram) · 7 Interface design (API table, UI pages) · 8 Multilingual design · 9 Security and privacy design · 10 State diagram · 11 Design trade-offs · 12 Limitations.

**STD (IEEE 829 style):** 1 Purpose and scope · 2 Test strategy and levels (unit, integration, API, system/live, acceptance, responsive UI) · 3 Environment and how to run · 4 Test cases (ID, requirement traced, input, expected, actual, pass/fail), including the live multilingual and behaviour tests · 5 Security tests · 6 Results summary (531 cases: 517 pass, 14 fail, with analysis) · 7 Traceability matrix (FR → test) · 8 Defects and known limitations.

---

## 18. Glossary

- **APS:** Admission Point Score; the sum of subject levels (excluding Life Orientation) that universities use for admission.
- **Level:** a 1-7 band a subject percentage is converted to.
- **NSC:** National Senior Certificate (the matric certificate).
- **CAO:** Central Applications Office, which handles first-year applications for KwaZulu-Natal universities including UNIZULU (www.cao.ac.za).
- **NSFAS:** National Student Financial Aid Scheme.
- **Intent:** what a message is asking for (e.g. `ask_entry_requirements`).
- **Corpus:** the example phrases per intent per language.
- **Rescue rule:** a rule that overrides a `fallback` classification when an extractor found concrete evidence.
- **FACTS block:** the JSON of verified facts sent to Claude; its only source of UNIZULU information.
- **Fallback (template) reply:** the reply the system's own code produced, used whenever Claude is unavailable.
- **POPIA:** Protection of Personal Information Act (South Africa).
- **LLM:** large language model (here, Anthropic Claude).
