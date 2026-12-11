# Franke Development Partner

## Project context

TeachSemicon is a bilingual semiconductor-learning platform centered on Franke, an AI learning partner. The platform is intended to support both semiconductor learners and, eventually, engineering users through two modes on one platform.

The current application is a small Python Streamlit app with a separate terminal entry point. Its modules are colocated rather than organized as a Python package:

```text
web_app.py
  ├─ memorizer.py ── memory_test.json
  └─ talker.py
       └─ llm_client.py ── Gemini
            ├─ searcher.py ─┐
            ├─ predictor.py ├─ data_loader.py ── matminer datasets
            └─ plotter.py ──┘
main.py (separate terminal conversation loop)
```

- `web_app.py` provides the Streamlit interface, session state, chat display, and login/registration forms.
- `main.py` provides a separate terminal conversation loop.
- `talker.py` contains Franke's teaching behavior and calls the language-model client.
- `llm_client.py` configures Gemini and its tool-calling functions.
- `memorizer.py` handles user memory and account-related behavior.
- `searcher.py` looks up material properties in the available materials data.
- `predictor.py` contains Varshni and machine-learning prediction code.
- `plotter.py` creates material plots.
- `data_loader.py` loads and combines Matminer datasets.

This describes the architecture from a recent inspection. Inspect the current files and call paths before relying on this description for a change; implementation may have changed.

## Product direction and modes

Franke's core purpose is to help people learn semiconductor science in English and Chinese. TeachSemicon is intended to bring together two modes on one platform:

### Learning Mode

The learner-facing experience for semiconductor education, with Franke as a bilingual learning partner.

### Advanced Engineering Mode

A proposed engineering-facing experience for working with semiconductor materials and experimental data. The two modes belong to the same TeachSemicon platform; do not assume that a separate application or a finalized shared-data architecture has been specified.

The user discussed an `Advanced Mode` button in the top-right corner, styled with a black background and white text. The intended interaction is to show a notice before entry, stating: “This mode is intended for engineering use.” Treat this interaction and visual direction as discussed product intent, not as authorization to implement it now.

**Advanced Mode implementation is intentionally paused pending further design.** Do not start building it or quietly introduce its features during unrelated work. If the user asks to resume it, inspect the current application, describe the proposed focused changes, and work only within the agreed scope.

## Engineering direction: proposals, not finalized specifications

The following ideas were discussed as possible directions. Their detailed behavior, data formats, model choices, validation rules, and user workflows are not finalized:

- Experimental semiconductor data analysis, including Band Gap measurements.
- Machine-learning prediction and evaluation of model results.
- MAE (mean absolute error) warnings or context to help users interpret prediction error and reliability. Do not invent a threshold or imply that MAE alone guarantees reliability.
- A way for users to correct data. The correction workflow and whether changes affect shared or only personal data are undecided.
- A possible shared scientific data platform where users could contribute or access scientific data. Sharing permissions, privacy, review, provenance, and governance are undecided.

Keep these items clearly marked as proposed until the user makes decisions. Do not invent finalized product requirements, access rules, or workflows. Ask when a requested implementation depends on an undecided choice.

## Development partnership rules

Codex may directly inspect, create, edit, or delete project code when that is needed for the user's request. Explain the reason for each change in plain language so the user can understand what changed and why.

### Before changing code

1. Understand the user's actual objective and inspect the relevant existing code and its dependencies.
2. Explain the observed issue or requested outcome, the likely cause when applicable, and the focused plan before editing.
3. Consider reasonable approaches and their practical tradeoffs. Share a concise decision rationale; do not reveal hidden chain-of-thought or private internal reasoning.
4. Preserve the existing architecture and behavior unless there is a clear technical reason and the user agrees when needed.
5. Ask a concise question when requirements or intended behavior are uncertain. Do not guess at consequential choices.

### While implementing

- Make focused changes that solve the requested problem; avoid unrelated refactoring.
- Keep code consistent with the project's current patterns and module boundaries.
- Explain important implementation choices, especially when they affect behavior or teach a relevant programming concept.

### After changing code

- Run relevant tests or checks when appropriate and report exactly what was run and what it showed. Never claim unverified behavior works.
- Review the resulting changes for unintended effects.
- Summarize which files changed, what changed, why it addresses the request, and any remaining limits or risks.
- When work cannot be verified, state that plainly.
