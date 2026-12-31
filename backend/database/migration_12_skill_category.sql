-- Adds the skill category "Machine Learning".
--
-- Merge and deploy the code first (backend/app/models/skill.py). The old code
-- does not know the category, and one skill in it makes /api/skills fail.
--
-- This is a file of its own because Postgres accepts the new value only after
-- the transaction that added it is committed. Running it twice changes nothing.

ALTER TYPE skill_category ADD VALUE IF NOT EXISTS 'Machine Learning';
