-- Adds Fundyour.club as the current job and the machine learning skills, in
-- German and English.
--
-- NOT READY YET: the values marked with ? are not in the CV. While one of them is
-- open the script stops and changes nothing, so that nothing invented goes live.
--
-- Run it after migration 12. The result shows the command for the embeddings that
-- the search needs. Restart the backend after that. To take everything back, see
-- undo_13_and_14.sql.
BEGIN;

DO $$
DECLARE
    -- Replace every ? and leave the quotes.

    -- Vollzeit, Teilzeit, Freelance, Praktikum or Werkstudent
    job_type text := '?';
    -- The first day, written as YYYY-MM-DD. The CV only says September 2024.
    job_start text := '?';
    -- Beginner, Intermediate or Expert. To leave a skill out, delete its line.
    levels text := '
        PyTorch: ?
        scikit-learn: ?
        XGBoost: ?
        SHAP: ?
        tsfresh: ?
        Weights & Biases: ?
        RAG: ?
        OpenAI API: ?
    ';

    first_day date;
    given jsonb;
    problems text;
BEGIN
    IF EXISTS (SELECT FROM work_experiences WHERE slug = 'work-fundyour-club-2024') THEN
        RAISE EXCEPTION 'Nothing was changed. This file has been run before.';
    END IF;
    IF 'Machine Learning' <> ALL (enum_range(NULL::skill_category)::text[]) THEN
        RAISE EXCEPTION 'Nothing was changed. Run migration 12 first.';
    END IF;

    -- As a date, Postgres would read 02.09.2024 as the 9th of February.
    BEGIN
        IF job_start ~ '^\d{4}-\d\d-\d\d$' THEN
            first_day := job_start::date;
        END IF;
    EXCEPTION WHEN datetime_field_overflow THEN
        first_day := NULL;      -- There is no 31st of September.
    END;
    SELECT coalesce(jsonb_object_agg(trim(split_part(line, ':', 1)), trim(split_part(line, ':', 2))), '{}') INTO given
    FROM regexp_split_to_table(levels, '\s*\n\s*') AS line
    WHERE line <> '';

    SELECT string_agg(problem, E'\n') INTO problems
    FROM (
        SELECT format('job_type is "%s" and has to be %s', job_type,
                      array_to_string(enum_range(NULL::employment_type), ' or '))
        WHERE job_type <> ALL (enum_range(NULL::employment_type)::text[])
        UNION ALL
        SELECT format('job_start is "%s" and has to be a day in September 2024, written as YYYY-MM-DD', job_start)
        WHERE first_day IS NULL OR first_day NOT BETWEEN '2024-09-01' AND '2024-09-30'
        UNION ALL
        SELECT format('%s is "%s" and has to be %s', name, level, array_to_string(enum_range(NULL::skill_level), ' or '))
        FROM jsonb_each_text(given) AS skill(name, level)
        WHERE level <> ALL (enum_range(NULL::skill_level)::text[])
    ) AS found(problem);
    IF problems IS NOT NULL THEN
        RAISE EXCEPTION E'Nothing was changed.\n%', problems;
    END IF;

    INSERT INTO work_experiences (
        company, position, location, employment_type, start_date, end_date,
        description, responsibilities, technologies, slug, anchor
    ) VALUES (
        'Fundyour.club GmbH',
        'Co-Founder & Geschäftsführer',
        'Basel, Schweiz',
        job_type::employment_type,
        first_day,
        NULL,
        'SaaS-Plattform für produktbasierte Vereinsfinanzierung, live unter fundyour.club. Verantwortung von Anfang bis Ende: vom Datenmodell über RESTful APIs bis zum Deployment.',
        ARRAY[
            'Aufbau und Betrieb der SaaS-Plattform',
            'Entwurf des relationalen Datenbankschemas, der SQL-Views und der Stored Procedures in MySQL',
            'Datenmodellierung und Analyse von Nutzer- und Transaktionsdaten für Produktentscheidungen'
        ],
        ARRAY['Next.js 14', 'TypeScript', 'PHP', 'MySQL', 'Python'],
        'work-fundyour-club-2024',
        'fundyour-club-2024'
    );

    INSERT INTO content_translations (source_table, source_id, locale, field, value)
    SELECT 'work_experiences', w.id, 'en', t.field, t.value
    FROM work_experiences w
    CROSS JOIN (VALUES
        ('position', to_jsonb('Co-Founder & Managing Director'::text)),
        ('location', to_jsonb('Basel, Switzerland'::text)),
        ('description', to_jsonb('SaaS platform for product-based club fundraising, live at fundyour.club. End-to-end ownership, from the data model through RESTful APIs to deployment.'::text)),
        ('responsibilities', to_jsonb(ARRAY[
            'Built and operates the SaaS platform',
            'Designed the relational database schema, SQL views and stored procedures in MySQL',
            'Data modelling and analysis of user and transaction data to inform product decisions'
        ]))
    ) AS t(field, value)
    WHERE w.slug = 'work-fundyour-club-2024';

    WITH texts (name, anchor, german, english) AS (VALUES
        ('PyTorch', 'pytorch',
         'Framework für Deep Learning. Eingesetzt für ein Diffusionsmodell von Grund auf (DDPM) und für die Bildklassifikation mit CNNs.',
         'Deep learning framework. Used for a diffusion model from scratch (DDPM) and for image classification with CNNs.'),
        ('scikit-learn', 'scikit-learn',
         'Bibliothek für Machine Learning. Eingesetzt im Product Affinity Model und für die Liquiditätsprognose.',
         'Machine learning library. Used in the Product Affinity Model and for the liquidity forecast.'),
        ('XGBoost', 'xgboost',
         'Gradient Boosting mit Entscheidungsbäumen. Das beste Modell im Product Affinity Model.',
         'Gradient boosting with decision trees. The best model in the Product Affinity Model.'),
        ('SHAP', 'shap',
         'Erklärt, wie ein Modell zu seiner Vorhersage kommt. Eingesetzt im Product Affinity Model.',
         'Explains how a model arrives at its prediction. Used in the Product Affinity Model.'),
        ('tsfresh', 'tsfresh',
         'Berechnet Merkmale aus Zeitreihen. Eingesetzt auf den Transaktionen des Product Affinity Model.',
         'Computes features from time series. Used on the transactions of the Product Affinity Model.'),
        ('Weights & Biases', 'weights-and-biases',
         'Protokolliert Experimente und Hyperparameter-Sweeps. Eingesetzt beim CNN-Tuning und beim Diffusionsmodell.',
         'Tracks experiments and hyperparameter sweeps. Used for the CNN tuning and the diffusion model.'),
        ('RAG', 'rag',
         'Retrieval-Augmented Generation: Ein Sprachmodell antwortet aus eigenen Daten. Umgesetzt im Chatbot dieses Portfolios.',
         'Retrieval-augmented generation: a language model answers from your own data. Built for the chatbot of this portfolio.'),
        ('OpenAI API', 'openai-api',
         'Sprachmodelle über eine Schnittstelle. Eingesetzt im Chatbot dieses Portfolios, am BärnHäckt 2026 und in der Liquiditätsprognose.',
         'Language models through an API. Used in the chatbot of this portfolio, at BärnHäckt 2026 and in the liquidity forecast.')
    ), added AS (
        INSERT INTO skills (name, skill_level, category, description, slug, anchor)
        SELECT name, (given ->> name)::skill_level, 'Machine Learning', german, 'skill-' || anchor, anchor
        FROM texts
        WHERE given ? name
        RETURNING id, name
    )
    INSERT INTO content_translations (source_table, source_id, locale, field, value)
    SELECT 'skills', added.id, 'en', 'description', to_jsonb(texts.english)
    FROM added
    JOIN texts USING (name);

    -- A misspelled name would leave its skill out without a word.
    SELECT string_agg(format('"%s"', name), ', ') INTO problems
    FROM jsonb_object_keys(given) AS name
    WHERE name NOT IN (SELECT skills.name FROM skills WHERE category = 'Machine Learning');
    IF problems IS NOT NULL THEN
        RAISE EXCEPTION 'Nothing was changed. This file has no text for %', problems;
    END IF;
END $$;

-- What the site shows now, and what to run next.
WITH added AS (
    SELECT 1 AS place, slug, position || ', ' || employment_type || ', since ' || start_date AS shows
    FROM work_experiences WHERE slug = 'work-fundyour-club-2024'
    UNION ALL
    SELECT 2, slug, name || ', ' || skill_level FROM skills WHERE category = 'Machine Learning'
)
SELECT slug, shows
FROM (
    SELECT * FROM added
    UNION ALL
    SELECT 3, 'run next, in backend/',
           'python scripts/generate_embeddings.py --slug ' || string_agg(slug, ' ' ORDER BY place, slug)
    FROM added
) AS result
ORDER BY place, slug;

COMMIT;
