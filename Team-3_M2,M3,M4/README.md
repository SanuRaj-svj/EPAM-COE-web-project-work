# Sprint 2 Team 3 RFI Module

This folder contains the RFI business logic used by the consolidated Django backend in the parent `Sprint-2_Team-3` folder.

It includes:

- `services/team2_adapter.py`: validates and adapts Team 2's package-matching output.
- `services/rfi_generator.py`: determines whether an RFI draft is required and builds the structured result.
- `services/html_generator.py`: renders the optional HTML draft.
- `services/supabase_repository.py`: persists the Team 2 snapshot and RFI output.
- `tests/`: unit tests for the RFI and integration contracts.

Run the full service from the parent folder using `python backend\manage.py runserver`. Do not create another `.env` file here. All secrets and settings are loaded from the parent folder's single `.env` file. Install dependencies from the parent folder's single `requirements.txt` file.

Apply database changes from the ordered migration files in `../supabase/migrations/`. The primary README at the parent folder documents the complete Sprint 1 and Sprint 2 API workflow and setup.

The RFI output is a draft. It is not automatically submitted to an insurer and requires review by an authorized person.
