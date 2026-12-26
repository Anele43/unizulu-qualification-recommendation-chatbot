# Software Test Document
## UNIZULU UniGuide

**Version:** 1.0  
**Date:** 24 September 2026  
**Test environment:** Windows, Python 3.11, project virtual environment

## 1. Test Purpose

This document defines how UniGuide is verified. Testing focuses on the deterministic academic rules, the API contract, learner-data protection, catalogue integration and graceful operation without Gemini.

## 2. Test Levels

| Level | Purpose | Location |
|---|---|---|
| Unit | Test one core function or rule. | `tests/test_*.py` |
| Service | Test chatbot orchestration across core modules. | `tests/test_chat_service.py`, `tests/test_chat_with_account.py` |
| API | Test validation, authentication and JSON responses. | `tests/test_api.py`, `tests/test_accounts_api.py` |
| Repository | Test SQL operations, constraints and isolation. | `tests/test_repository.py` |
| Security | Test password, token and reset-code behaviour. | `tests/test_security.py`, `tests/test_password_reset.py` |
| Manual acceptance | Test the browser workflow and visual presentation. | Frontend pages and `/docs` |

## 3. How to Run Tests

From the `backend` directory:

```powershell
venv\Scripts\python.exe -m pytest -v
```

Run one area:

```powershell
venv\Scripts\python.exe -m pytest tests/test_api.py -q
venv\Scripts\python.exe -m pytest tests/test_chat_service.py -q
venv\Scripts\python.exe -m pytest tests/test_security.py tests/test_password_reset.py -q
```

Start the application for manual testing:

```powershell
venv\Scripts\python.exe -m uvicorn app.main:app --reload --reload-include "*.json"
```

Open `http://127.0.0.1:8000/` for the frontend and `http://127.0.0.1:8000/docs` for Swagger documentation.

## 4. Functional Test Cases

| ID | Test | Steps | Expected result |
|---|---|---|---|
| TC-01 | Health check | `GET /health` | Status is `ok`; catalogue count is greater than zero. |
| TC-02 | Catalogue counts | `GET /faculties`, `/departments`, `/qualifications` | Returns 4 faculties, 36 departments and 109 unique qualifications. |
| TC-03 | Subject catalogue | `GET /subjects` | Returns the imported subject names plus compatible extractor names. |
| TC-04 | Subject relationship | `GET /subjects/mathematics/qualifications` | Returns qualifications that require Mathematics, including Nursing where applicable. |
| TC-05 | Subject alias relationship | `GET /subjects/physical%20science/qualifications` | Resolves the imported singular subject spelling to `physical sciences`. |
| TC-06 | Registration | POST valid data to `/auth/register` | Returns learner details and a bearer token. |
| TC-07 | Duplicate email | Register the same email twice | Second request is rejected without creating a second account. |
| TC-08 | Login | POST valid and invalid credentials to `/auth/login` | Valid login succeeds; invalid login returns a generic failure. |
| TC-09 | Chat greeting | `POST /chat` with `hello` | Returns a non-empty reply and greeting intent. |
| TC-10 | Mark extraction | Send `I got 72 for maths and 65 for english` | Response contains normalized subject keys and percentages. |
| TC-11 | Conversation memory | Send marks, then send `what can I study` with same session ID | Second response retains the first message's marks. |
| TC-12 | APS | Send known percentages | APS is calculated from the configured scale and excludes Life Orientation. |
| TC-13 | Recommendation | Send marks and ask for study options | Recommendations are returned with scores, eligibility and reasons. |
| TC-14 | Missing subject | Ask for a science qualification without Mathematics | Result is ineligible and reports Mathematics as missing. |
| TC-15 | Grade 10 advice | Ask what subjects are needed for Nursing | Required percentages and Mathematics/Mathematical Literacy warning are shown. |
| TC-16 | Progress tracking | Save a target and marks, then call `/me/progress` | Verdict, APS gap, subject gaps and advice are returned. |
| TC-17 | Session reset | Send marks, delete `/chat/session/{id}`, ask another question | The deleted anonymous session no longer contains those marks. |
| TC-18 | Gemini fallback | Run without an API key | Template response still answers; request does not fail. |

## 5. Security Test Cases

| ID | Test | Expected result |
|---|---|---|
| SEC-01 | Inspect learner database password fields | Only password hash and salt exist; plaintext password is absent. |
| SEC-02 | Inspect session table | Only token hashes are stored, not bearer tokens. |
| SEC-03 | Cross-account marks access | Learner A cannot read or modify learner B's marks. |
| SEC-04 | SQL injection input | Text such as `Robert'); DROP TABLE learners;--` is stored as data and cannot alter SQL. |
| SEC-05 | Password reset brute force | The code becomes invalid after the configured wrong-attempt limit. |
| SEC-06 | Password reset reuse | A verified reset token and reset code work only once. |
| SEC-07 | Reset session invalidation | Changing a password invalidates existing sessions. |
| SEC-08 | Unknown email reset | Registered and unregistered addresses receive equivalent public responses. |
| SEC-09 | LLM privacy boundary | Gemini facts do not contain email or surname. |
| SEC-10 | Account deletion | Deleting an account cascades to marks, targets, sessions and reset records. |

## 6. Data Validation Tests

- Every qualification has a code, name, faculty and APS requirement.
- Every requirement subject is normalized to a subject used by the catalogue or a documented compatible alias.
- Duplicate imported qualification rows are not returned twice.
- Nursing, Education, Social Work, Accounting and Computer Science compatibility codes remain available to existing chatbot workflows.
- APS values and admission requirements are flagged for verification against the current official prospectus before submission.
- Non-English corpus content is not treated as verified until checked by first-language speakers.

## 7. Frontend Acceptance Tests

| ID | Action | Expected result |
|---|---|---|
| UI-01 | Open `/` | UniGuide landing page loads with navigation and blue hero background. |
| UI-02 | Scroll to Faculties | Faculty cards load from `GET /faculties`. |
| UI-03 | Open Chatbot | Chat page accepts a message and displays a reply. |
| UI-04 | Register | Valid form submits and redirects to the next learner step. |
| UI-05 | Login | Valid credentials open the learner area. |
| UI-06 | Dashboard | Learner can capture marks, choose a target and view progress. |
| UI-07 | Mobile width | Navigation becomes a usable menu and content does not overlap. |
| UI-08 | Missing image | Fallback crest/background keeps the page usable. |
| UI-09 | API unavailable | A clear data-loading error is shown rather than a broken empty layout. |
| UI-10 | Accessibility | Keyboard focus is visible; buttons and form controls have labels. |

## 8. Traceability Matrix

| Requirement | Test coverage |
|---|---|
| FR-01 to FR-04 accounts and reset | `test_accounts_api.py`, `test_password_reset.py`, `test_security.py` |
| FR-05 to FR-08 chatbot input | `test_api.py`, `test_chat_service.py`, `test_language_detector.py`, `test_entity_extractor.py` |
| FR-09 APS | `test_recommender.py`, `test_progress_tracker.py` |
| FR-10 recommendations | `test_recommender.py`, `test_chat_service.py` |
| FR-11 and FR-12 grade flows | `test_progress_tracker.py`, `test_chat_with_account.py` |
| FR-13 catalogue | `test_api.py` and manual catalogue endpoint checks |
| FR-14 optional Gemini | `test_llm_service.py` |
| FR-15 frontend | Manual frontend acceptance tests |

## 9. Defect and Evidence Recording

For each failed test record:

- Test ID and date.
- Input and expected result.
- Actual result and traceback or screenshot.
- File/module responsible.
- Fix applied and retest result.

A successful demonstration should show the API health response, a chatbot trace, a recommendation with reasons, and a learner progress result. The catalogue source and all prospectus verification gaps must be stated honestly.

## 10. Known Test Limitations

- The current project has a complete English intent corpus but incomplete non-English question corpora.
- Browser acceptance tests are manual unless a browser automation tool is added.
- Catalogue admission data is imported from the supplied dump but still requires confirmation against the current official prospectus.
- In-memory anonymous chat sessions cannot be tested as persistent across a server restart because persistence is intentionally not implemented.
