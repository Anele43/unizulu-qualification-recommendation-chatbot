# Software Requirements Specification
## UNIZULU UniGuide

**Project:** Intelligent Qualification Recommendation System  
**Version:** 1.0  
**Date:** 24 September 2026  
**Institution:** University of Zululand  

## 1. Purpose

UniGuide helps a South African high-school learner understand UNIZULU study options. It accepts questions about faculties, qualifications, subjects, marks and interests. It calculates APS and subject eligibility using deterministic application rules, then returns recommendations and explanations.

The language model is optional and is used only to improve wording. It is not the source of qualification facts.

## 2. Scope

### In scope

- Learner registration, login, logout and account deletion.
- Password reset using a one-time code.
- Chat questions about faculties, qualifications and recommendations.
- Recognition of subjects and marks in learner messages.
- APS calculation using the catalogue scale.
- Qualification recommendations based on APS, subject levels and interests.
- Grade 10 subject advice.
- Grade 11 and 12 progress tracking by report period.
- English chatbot support and language detection for six configured languages.
- Catalogue browsing for faculties, departments, subjects and qualifications.
- Optional Gemini wording grounded in deterministic facts.
- A plain HTML, CSS and JavaScript frontend served by FastAPI.

### Out of scope

- University application submission.
- Admission decisions made by UNIZULU.
- Fees, accommodation, financial aid and closing dates unless added to verified catalogue data.
- Automatic translation or verification of non-English content.
- Persistent anonymous conversation history across server restarts.

## 3. Users

| User | Description |
|---|---|
| Learner | Provides subjects, marks, interests and study goals. |
| Administrator/developer | Maintains catalogue data, intent corpora and application configuration. |
| Demonstrator/marker | Uses the frontend and API documentation to inspect system behaviour. |

## 4. Functional Requirements

| ID | Requirement | Acceptance condition |
|---|---|---|
| FR-01 | Register an account | Valid first name, surname, email, grade and password create an account and return a session token. |
| FR-02 | Authenticate a learner | Correct credentials return a token; incorrect credentials do not reveal whether the email exists. |
| FR-03 | Manage a session | The learner can log out and delete the account. Account deletion removes dependent marks, targets and sessions. |
| FR-04 | Reset a password | A reset code expires, has limited attempts, works once, and ends existing sessions after a successful reset. |
| FR-05 | Send a chatbot message | `POST /chat` returns a reply, detected language, intent, extracted facts, recommendations and a trace. |
| FR-06 | Remember conversation marks | Messages using the same `session_id` accumulate and update subjects and marks. |
| FR-07 | Detect language | The system supports codes `en`, `zu`, `xh`, `ss`, `st` and `af`; unsupported API language codes are rejected. |
| FR-08 | Extract marks | The system recognizes common formats such as `maths 72`, `72 for maths` and `mathematics was 68`. |
| FR-09 | Calculate APS | APS is derived from percentages and excludes Life Orientation according to the configured rule. |
| FR-10 | Recommend qualifications | Results are ranked using APS, required subjects and interest tags; ineligible results include reasons. |
| FR-11 | Advise grade 10 learners | A named qualification returns required subjects as actionable percentages and warns about Mathematics/Mathematical Literacy conflicts. |
| FR-12 | Track progress | A named target returns APS gap, subject gaps, verdict, strengths and advice. |
| FR-13 | Browse catalogue | The API exposes qualifications, faculties, departments, subjects and subject-to-qualification relationships. |
| FR-14 | Use optional LLM wording | Gemini may rewrite a reply only when the facts block is supplied; failures fall back to templates. |
| FR-15 | Serve the frontend | FastAPI serves the static UniGuide pages and API from the same origin. |

## 5. Non-functional Requirements

- **Correctness:** Qualification facts must come from the imported catalogue or verified project data, not model memory.
- **Explainability:** Recommendation results contain reasons and the chatbot response contains a pipeline trace.
- **Security:** Passwords are stored as scrypt material, tokens as SHA-256 hashes, and marks are accessed using the authenticated learner ID.
- **Privacy:** Personal data sent to Gemini is limited to the learner's first name, grade and relevant academic facts. Email and surname are excluded.
- **Availability:** The chatbot works without an API key or internet connection by using deterministic templates.
- **Maintainability:** Catalogue content and intent patterns are stored as data files rather than embedded in routing code.
- **Usability:** The frontend must work on desktop and mobile screens and provide clear validation messages.
- **Performance:** Normal catalogue queries should complete within the time required for an interactive page request on the demonstration machine.
- **Compatibility:** The backend runs with Python 3.11, FastAPI, Pydantic, SQLite and the project virtual environment.

## 6. External Interfaces

### HTTP API

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/chat` | Process one chatbot message. |
| DELETE | `/chat/session/{session_id}` | Clear in-memory chat state. |
| POST | `/auth/register` | Create an account. |
| POST | `/auth/login` | Sign in. |
| POST | `/auth/logout` | End one session. |
| GET | `/me` | Read the authenticated learner. |
| DELETE | `/me` | Delete the authenticated learner. |
| POST | `/auth/forgot-password` | Start password reset. |
| POST | `/auth/verify-otp` | Exchange a valid code for a reset token. |
| POST | `/auth/reset-password` | Set a new password. |
| GET | `/subjects` | List accepted subject names. |
| POST/GET/DELETE | `/me/marks...` | Store, read and delete reports. |
| GET | `/me/goal` | Read the current qualification target. |
| GET | `/me/progress` | Read progress against the target. |
| GET | `/qualifications` | List catalogue qualifications. |
| GET | `/faculties` | List catalogue faculties. |
| GET | `/departments` | List catalogue departments. |
| GET | `/subjects/{subject}/qualifications` | Find qualifications requiring a subject. |
| GET | `/health` | Report service and catalogue status. |
| GET | `/languages` | Report supported languages and corpus availability. |

### Data interfaces

- `app/data/qualifications.json`: faculties, departments, subjects, qualifications and APS scale.
- `app/data/intents/en.json`: English intent patterns.
- `app/data/responses.json`: response templates.
- SQLite database: learner-owned data and chat records.

## 7. Business Rules

1. The rule engine decides eligibility; the language model only explains.
2. A required subject is met only when the learner has that subject at or above the required level.
3. Mathematical Literacy is not accepted where Mathematics is required.
4. Life Orientation is excluded from APS according to `EXCLUDED_SUBJECTS`.
5. Ineligible qualifications are returned with reasons instead of being hidden.
6. A missing or unavailable language corpus must not crash the chatbot.
7. Non-English catalogue wording must be verified by first-language speakers before submission.
8. Catalogue APS values and admission requirements must be verified against the current official UNIZULU prospectus.

## 8. Assumptions and Limitations

- The imported catalogue contains 4 faculties, 36 departments, 35 subjects and 109 unique qualifications.
- The repeated commerce records in the supplied SQL dump were imported once.
- Only the English intent corpus is currently present; other languages can be detected but do not yet have complete question patterns.
- In-memory chatbot sessions are lost when the server restarts.
- UniGuide is an educational guidance tool and not an official admission authority.

## 9. Traceability

| Requirement area | Main implementation |
|---|---|
| Chat orchestration | `app/services/chat_service.py` |
| Qualification scoring | `app/core/recommender.py` |
| APS | `app/core/aps_calculator.py` |
| Mark extraction | `app/core/entity_extractor.py` |
| Progress | `app/core/progress_tracker.py` |
| Accounts and reset | `app/services/auth_service.py`, `app/api/accounts.py` |
| Persistence | `app/db/schema.sql`, `app/db/repository.py` |
| Catalogue | `app/data/qualifications.json`, `app/core/catalogue.py` |
| Web API | `app/main.py` |
| Web interface | `../frontend/` |
