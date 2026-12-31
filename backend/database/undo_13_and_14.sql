-- Takes back migrations 13 and 14. It also works if only 13 was run.
--
-- Needed before the site goes back to code that does not know the category
-- "Machine Learning": one skill in it makes /api/skills fail there. Migration 12
-- can stay, a category without skills changes nothing.
--
-- The old texts are the ones the site showed on 30 December 2026. What only corrects
-- a mistake stays: GitLab, PostgreSQL, "Europäischen", the issuer of the Cambridge
-- certificate, the technologies of the chatbot and the English names of the
-- spoken languages.
--
-- Embeddings afterwards (from backend/), then restart the backend:
--   python scripts/generate_embeddings.py --slug contact work-novartis-ag-2020 edu-bsc-data-science-fhnw
BEGIN;

-- -----------------------------------------------------
-- Rows that the two migrations added
-- -----------------------------------------------------
CREATE TEMP TABLE added ON COMMIT DROP AS
SELECT 'work_experiences' AS source_table, id FROM work_experiences WHERE slug = 'work-fundyour-club-2024'
UNION ALL
SELECT 'skills', id FROM skills WHERE slug IN (
    'skill-pytorch', 'skill-scikit-learn', 'skill-xgboost', 'skill-shap', 'skill-tsfresh',
    'skill-weights-and-biases', 'skill-rag', 'skill-openai-api')
UNION ALL
SELECT 'projects', id FROM projects WHERE slug IN (
    'project-energy-price-forecast', 'project-liquidity-forecast-llm',
    'project-swiss-roads-dashboard', 'project-newsroom-graph');

DELETE FROM content_translations t USING added
WHERE t.source_table = added.source_table AND t.source_id = added.id;
DELETE FROM work_experiences w USING added WHERE added.source_table = 'work_experiences' AND w.id = added.id;
DELETE FROM skills s USING added WHERE added.source_table = 'skills' AND s.id = added.id;
DELETE FROM projects p USING added WHERE added.source_table = 'projects' AND p.id = added.id;

-- -----------------------------------------------------
-- Texts that migration 13 replaced
-- -----------------------------------------------------
UPDATE contact_info SET availability = 'Verfügbar für neue Projekte :)' WHERE slug = 'contact';

UPDATE work_experiences
SET position = 'IT-Supporter / ICT-Supporter',
    responsibilities = ARRAY[
        'Migration von Windows 7 auf Windows 10 innerhalb der bestehenden IT-Infrastruktur',
        'Isolierung und Integration älterer Windows-Systeme, die an Laborinstrumente gebunden sind, um deren Erreichbarkeit ausserhalb des Netzwerks sicherzustellen',
        'Entwicklung und automatisiertes Testen von Python-Skripten zur SOLR-Datenbank-Indexierung mit separaten Produktiv- und Entwicklungsinstanzen',
        'Interne Webentwicklung und Anpassung bestehender interner Tools'
    ]
WHERE slug = 'work-novartis-ag-2020';

UPDATE education
SET grade = NULL,
    description = 'Bachelorstudium mit Schwerpunkt auf Datenanalyse, Machine Learning, Statistik und Softwareentwicklung. Kombination aus theoretischen Grundlagen und praxisorientierten Projekten in den Bereichen KI, Datenmanagement und angewandter Informatik.',
    achievements = ARRAY[
        'Rang 9 von 97 im Leistungsranking des Studiengangs',
        'Vertiefung in Machine Learning, Datenanalyse und Programmierung'
    ]
WHERE slug = 'edu-bsc-data-science-fhnw';

UPDATE content_translations t
SET value = old.value
FROM (
    SELECT 'contact_info' AS source_table, id, 'availability' AS field,
           to_jsonb('Available for new projects :)'::text) AS value
    FROM contact_info WHERE slug = 'contact'
    UNION ALL
    SELECT 'work_experiences', id, 'position', to_jsonb('IT / ICT Support Specialist'::text)
    FROM work_experiences WHERE slug = 'work-novartis-ag-2020'
    UNION ALL
    SELECT 'work_experiences', id, 'responsibilities', to_jsonb(ARRAY[
        'Migration from Windows 7 to Windows 10 within the existing IT infrastructure',
        'Isolation and integration of legacy Windows systems connected to laboratory instruments to ensure their accessibility from outside the network',
        'Development and automated testing of Python scripts for SOLR database indexing, with separate production and development instances',
        'Internal web development and adaptation of existing internal tools'])
    FROM work_experiences WHERE slug = 'work-novartis-ag-2020'
    UNION ALL
    SELECT 'education', id, 'description', to_jsonb('Bachelor’s degree programme focusing on data analysis, machine learning, statistics and software development. Combines theoretical foundations with practical projects in AI, data management and applied computer science.'::text)
    FROM education WHERE slug = 'edu-bsc-data-science-fhnw'
    UNION ALL
    SELECT 'education', id, 'achievements', to_jsonb(ARRAY[
        'Ranked 9th out of 97 in the degree programme’s performance ranking',
        'Specialisation in machine learning, data analysis and programming'])
    FROM education WHERE slug = 'edu-bsc-data-science-fhnw'
) AS old
WHERE t.source_table = old.source_table AND t.source_id = old.id AND t.locale = 'en' AND t.field = old.field;

DELETE FROM content_translations t USING education e
WHERE t.source_table = 'education' AND t.source_id = e.id AND t.field = 'institution'
  AND e.slug = 'edu-bsc-data-science-fhnw';

-- -----------------------------------------------------
-- What the site shows now. No row may say "Machine Learning".
-- -----------------------------------------------------
SELECT slug, availability AS shows FROM contact_info WHERE slug = 'contact'
UNION ALL
SELECT slug, position FROM work_experiences
UNION ALL
SELECT slug, category::text FROM skills WHERE category::text = 'Machine Learning';

COMMIT;
