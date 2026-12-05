---
name: model-route
description: "Recommend the best model tier for the current task based on complexity, risk, and budget. Use when working on model route."
metadata:
  origin: ECC
  kind: command
---
# Model Route Command

Recommend the best model tier for the current task by complexity and budget.

## Usage

`/model-route [task-description] [--budget low|med|high]`

## Routing Heuristic

- `haiku`: deterministic, low-risk mechanical changes
- `sonnet`: default for implementation and refactors
- `opus`: architecture, deep review, ambiguous requirements

## Required Output

- recommended model
- confidence level
- why this model fits
- fallback model if first attempt fails

## Arguments

**Entrada del usuario:** (el texto que acompana a la invocacion):
- `[task-description]` optional free-text
- `--budget low|med|high` optional
