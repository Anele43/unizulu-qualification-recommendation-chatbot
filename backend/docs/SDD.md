# Software Design Description
## UNIZULU UniGuide

**Version:** 1.0  
**Date:** 24 September 2026

## 1. Design Goals

UniGuide is designed around four goals:

1. Keep admission decisions deterministic and explainable.
2. Keep the web layer separate from chatbot and academic logic.
3. Protect learner records, especially because many users may be minors.
4. Allow catalogue and language data to change without rewriting Python logic.

## 2. Architecture

The system uses a layered architecture:

```mermaid
flowchart TD
    Browser[Plain HTML CSS JavaScript frontend]
    Web[FastAPI web layer\napp/main.py and app/api/accounts.py]
    Services[Service layer\nchat_service auth_service llm_service]
    Core[Core logic\nlanguage intent extraction APS recommender progress]
    Data[Data layer\nrepository.py database.py]
    Catalogue[Catalogue files\nqualifications.json intents responses]
    SQLite[(SQLite database)]
    Gemini[Optional Gemini API]

    Browser --> Web
    Web --> Services
    Services --> Core
    Services --> Data
    Core --> Catalogue
    Data --> SQLite
    Services -. optional grounded wording .-> Gemini
```

### 2.1 Frontend layer

The frontend is plain HTML, CSS and JavaScript. `assets/js/api.js` is the only frontend file that constructs backend requests. `components.js` injects the shared navigation and footer. This avoids a build step and keeps the site usable with the same origin as FastAPI.

### 2.2 Web layer

`app/main.py` creates the FastAPI application, initializes the database, loads data at startup, serves chatbot routes and serves the frontend. `app/api/accounts.py` owns account, marks, target and progress routes. These modules validate input and convert internal results to API response models; they do not calculate eligibility.

### 2.3 Service layer

- `ChatService.handle_message()` orchestrates one conversational turn.
- `auth_service.py` handles registration, login, logout and reset workflows.
- `llm_service.py` builds a facts block and calls Gemini only when configured. Any failure returns `None`, allowing a template response to continue.

### 2.4 Core layer

- `language_detector.py`: detects one of six language codes.
- `corpus_loader.py`: loads and caches intent JSON.
- `intent_classifier.py`: matches a message against intent patterns.
- `entity_extractor.py`: resolves subject aliases and percentage marks.
- `aps_calculator.py`: maps percentages to levels and totals APS.
- `recommender.py`: scores all qualifications.
- `progress_tracker.py`: produces grade-specific advice and progress verdicts.
- `response_generator.py`: renders deterministic response templates.
- `catalogue.py`: resolves catalogue subject names and subject-to-qualification relationships.

### 2.5 Data layer

All SQL is in `app/db/repository.py`. `database.py` opens SQLite connections and initializes `schema.sql`. The database stores learner-owned information, not the academic catalogue. The catalogue remains JSON so it can be reviewed and extended by the project team without database migrations.

## 3. Chat Message Design

```mermaid
sequenceDiagram
    actor Learner
    participant UI as Frontend
    participant API as POST /chat
    participant Chat as ChatService
    participant Detect as Language detector
    participant Intent as Intent classifier
    participant Extract as Entity extractor
    participant Rules as APS/Recommender/Progress
    participant Reply as Response generator
    participant LLM as Optional Gemini

    Learner->>UI: Enter message and session_id
    UI->>API: JSON request
    API->>Chat: handle_message()
    Chat->>Detect: detect language
    Chat->>Intent: classify intent
    Chat->>Extract: extract subjects and marks
    Chat->>Rules: calculate facts and recommendations
    Chat->>Reply: render deterministic reply
    opt Gemini configured
        Chat->>LLM: Rewrite supplied facts only
        LLM-->>Chat: Safe wording or failure
    end
    Chat-->>API: ChatResult
    API-->>UI: ChatResponse JSON
    UI-->>Learner: Display reply and optional action
```

### Five rescue rules

The orchestrator handles evidence that a fuzzy intent classifier may miss:

1. Extracted subjects imply a marks message.
2. A named qualification implies an entry-requirements question.
3. A named interest implies a recommendation question.
4. An unplaced number is reported instead of silently discarded.
5. A detected language without a corpus receives a clear limitation message.

## 4. Recommendation Design

Each qualification receives three scores:

- APS score: 50 points.
- Required-subject score: 35 points.
- Interest score: 15 points.

Eligibility is independent of the ranking score:

```text
eligible = APS achieved >= APS required
           AND no required subject is missing
           AND no required subject is below its minimum level
```

Eligible results are shown before ineligible results. Ineligible results retain reasons such as an APS shortfall, missing subject or weak subject.

## 5. Catalogue Design

`qualifications.json` contains:

- `faculties`: faculty IDs, names and codes.
- `departments`: department IDs, names, codes and faculty IDs.
- `subjects`: subject names imported from the supplied catalogue.
- `qualifications`: qualification code, name, faculty, department, duration, APS, admission text and normalized required subjects.
- `aps_scale`: percentage-to-level mapping.

The supplied SQL dump had duplicate commerce rows. The import keeps one copy of equivalent rows. `catalogue.py` normalizes `physical science` to `physical sciences` when linking subjects to requirements.

## 6. Database Design

```mermaid
erDiagram
    LEARNERS ||--o{ MARKS : records
    LEARNERS ||--o{ LEARNER_TARGETS : chooses
    LEARNERS ||--o{ AUTH_SESSIONS : owns
    LEARNERS ||--o{ CHAT_MESSAGES : creates
    LEARNERS ||--o{ PASSWORD_RESET_CODES : requests
    LEARNERS ||--o{ PASSWORD_RESET_TOKENS : receives

    LEARNERS {
        integer id PK
        text email UK
        text first_name
        text surname
        integer grade
        text matric_status
        text password_hash
        text password_salt
    }
    MARKS {
        integer id PK
        integer learner_id FK
        text subject
        integer percentage
        integer grade
        integer term
    }
    LEARNER_TARGETS {
        integer id PK
        integer learner_id FK
        text qualification_code
        integer is_current
    }
    AUTH_SESSIONS {
        text token_hash PK
        integer learner_id FK
        text expires_at
    }
    CHAT_MESSAGES {
        integer id PK
        integer learner_id FK
        text session_key
        text role
        text message
    }
```

The academic catalogue is intentionally not in this learner database. It is read-only JSON data used by the chatbot and public catalogue endpoints.

## 7. Security Design

- Passwords use scrypt with a random per-password salt.
- Bearer tokens are generated from operating-system randomness and only their SHA-256 hashes are stored.
- Account routes take the learner ID from the verified token, never from the URL or request body.
- SQL values use parameter binding.
- Password reset codes are hashed, expire after a configured period, allow limited attempts and work once.
- Gemini facts exclude surname and email.
- Account deletion uses database cascade relationships to remove dependent learner data.

## 8. Deployment Design

Development command:

```powershell
venv\Scripts\python.exe -m uvicorn app.main:app --reload --reload-include "*.json"
```

The frontend and API are served from `http://127.0.0.1:8000`. The SQLite database is initialized automatically at startup. Gemini is optional; the system remains usable with no API key.

## 9. Design Trade-offs

| Decision | Reason |
|---|---|
| JSON catalogue | Easy to inspect, update and defend in a viva. |
| SQLite | No separate database server is needed for a university demonstration. |
| Raw SQL | The ER design and queries remain visible and reviewable. |
| Rule engine before Gemini | Prevents invented APS and admission requirements. |
| Plain frontend | No build toolchain and same-origin deployment. |
| In-memory chat sessions | Simple demonstration flow; restart persistence is a known limitation. |
