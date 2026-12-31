-- Brings the site in line with the CV, in German and English: availability,
-- studies, the years at Novartis and four more projects. It also translates the
-- spoken languages and corrects four mistakes in the data.
--
-- Either everything changes or nothing. To see the result first, replace COMMIT
-- at the end by ROLLBACK. It overwrites texts: undo_13_and_14.sql brings them back.
--
-- The search needs new embeddings afterwards, for the rows whose German text
-- changed (from backend/), and the backend a restart:
--   python scripts/generate_embeddings.py --slug contact work-novartis-ag-2020 \
--     edu-bsc-data-science-fhnw project-energy-price-forecast \
--     project-liquidity-forecast-llm project-swiss-roads-dashboard \
--     project-newsroom-graph project-ai-portfolio-rag-chatbot lang-englisch \
--     cert-cambridge-fce skill-supabase
BEGIN;

-- An UPDATE that finds no row is no error for Postgres, so look for them first.
DO $$
DECLARE
    missing text;
BEGIN
    IF EXISTS (SELECT FROM projects WHERE slug = 'project-energy-price-forecast') THEN
        RAISE EXCEPTION 'Nothing was changed. This file has been run before.';
    END IF;
    SELECT string_agg(expected.slug, ', ') INTO missing
    FROM (VALUES
        ('contact'), ('work-novartis-ag-2020'), ('edu-bsc-data-science-fhnw'),
        ('project-ai-portfolio-rag-chatbot'), ('lang-deutsch'), ('lang-englisch'),
        ('cert-cambridge-fce'), ('skill-supabase')
    ) AS expected(slug)
    WHERE expected.slug NOT IN (
        SELECT slug FROM contact_info WHERE slug IS NOT NULL
        UNION ALL SELECT slug FROM work_experiences
        UNION ALL SELECT slug FROM education
        UNION ALL SELECT slug FROM projects
        UNION ALL SELECT slug FROM languages
        UNION ALL SELECT slug FROM certificates
        UNION ALL SELECT slug FROM skills
    );
    IF missing IS NOT NULL THEN
        RAISE EXCEPTION 'Nothing was changed. There is no row with the slug %', missing;
    END IF;
END $$;

-- -----------------------------------------------------
-- Availability
-- -----------------------------------------------------
UPDATE contact_info
SET availability = 'Offen für Praktika und Werkstudentenstellen in Data Science und Machine Learning.'
WHERE slug = 'contact';

INSERT INTO content_translations (source_table, source_id, locale, field, value)
SELECT 'contact_info', id, 'en', 'availability',
       to_jsonb('Open to internships and working student positions in data science and machine learning.'::text)
FROM contact_info
WHERE slug = 'contact'
ON CONFLICT (source_table, source_id, locale, field) DO UPDATE SET value = EXCLUDED.value;

-- -----------------------------------------------------
-- Novartis
-- -----------------------------------------------------
UPDATE work_experiences
SET position = 'Betriebsinformatiker (EFZ-Lehre)',
    responsibilities = ARRAY[
        'Python-Automatisierung zur Indexierung von 50 Mio. Dokumenten in Apache Solr',
        'Zero-Downtime-Pipeline: erkennt neue Daten im Bucket automatisch, indexiert die Cores neu, testet automatisiert und tauscht erst danach Dev- und Prod-Core',
        'Isolierung und Integration älterer Windows-Systeme, die an Laborinstrumente gebunden sind, in regulierter Pharmaumgebung, um deren Erreichbarkeit ausserhalb des Netzwerks sicherzustellen',
        'Migration von 100 Arbeitsplätzen und Umstellung von Windows 7 auf Windows 10 innerhalb der bestehenden IT-Infrastruktur',
        'Interne Webentwicklung und Anpassung bestehender interner Tools'
    ],
    technologies = array_replace(technologies, 'GITLAB', 'GitLab')
WHERE slug = 'work-novartis-ag-2020';

INSERT INTO content_translations (source_table, source_id, locale, field, value)
SELECT 'work_experiences', w.id, 'en', t.field, t.value
FROM work_experiences w
CROSS JOIN (VALUES
    ('position', to_jsonb('IT Systems Specialist (Swiss VET apprenticeship)'::text)),
    ('responsibilities', to_jsonb(ARRAY[
        'Python automation for indexing 50 million documents in Apache Solr',
        'Zero-downtime pipeline: detects new data in the bucket automatically, re-indexes the cores, runs automated tests and only then swaps the dev and prod cores',
        'Isolation and integration of legacy Windows systems connected to laboratory instruments, in a regulated pharmaceutical environment, to ensure their accessibility from outside the network',
        'Migration of 100 workstations and move from Windows 7 to Windows 10 within the existing IT infrastructure',
        'Internal web development and adaptation of existing internal tools'
    ]))
) AS t(field, value)
WHERE w.slug = 'work-novartis-ag-2020'
ON CONFLICT (source_table, source_id, locale, field) DO UPDATE SET value = EXCLUDED.value;

-- -----------------------------------------------------
-- Studies
-- -----------------------------------------------------
UPDATE education
SET grade = '5.4',
    description = $t$Bachelorstudium mit Schwerpunkt auf Datenanalyse, Machine Learning, Statistik und Softwareentwicklung. Kombination aus theoretischen Grundlagen und praxisorientierten Projekten in den Bereichen KI, Datenmanagement und angewandter Informatik. Abschluss voraussichtlich im Januar 2028.$t$,
    achievements = ARRAY[
        'Rang 9 von 97 im Leistungsranking des Studiengangs (Studierende ab dem 3. Semester)',
        'Notenschnitt 5.4 von 6.0',
        'Vertiefung in Machine Learning, Datenanalyse und Programmierung',
        'Relevante Kurse: Machine Learning, Angewandtes Machine Learning, Deep Learning, Bild- und Signalverarbeitung, Wahrscheinlichkeitsrechnen, Regression, Lineare Algebra, Analysis'
    ]
WHERE slug = 'edu-bsc-data-science-fhnw';

INSERT INTO content_translations (source_table, source_id, locale, field, value)
SELECT 'education', e.id, 'en', t.field, t.value
FROM education e
CROSS JOIN (VALUES
    ('institution', to_jsonb('FHNW University of Applied Sciences'::text)),
    ('description', to_jsonb($t$Bachelor’s degree programme focusing on data analysis, machine learning, statistics and software development. Combines theoretical foundations with practical projects in AI, data management and applied computer science. Expected graduation: January 2028.$t$::text)),
    ('achievements', to_jsonb(ARRAY[
        'Ranked 9th out of 97 in the degree programme’s performance ranking (students from semester 3 onwards)',
        'Grade average 5.4 out of 6.0 (Swiss scale, 6 is the highest grade)',
        'Specialisation in machine learning, data analysis and programming',
        'Relevant coursework: Machine Learning, Applied Machine Learning, Deep Learning, Image and Signal Processing, Probability, Regression, Linear Algebra, Calculus'
    ]))
) AS t(field, value)
WHERE e.slug = 'edu-bsc-data-science-fhnw'
ON CONFLICT (source_table, source_id, locale, field) DO UPDATE SET value = EXCLUDED.value;

-- -----------------------------------------------------
-- Four more projects
-- -----------------------------------------------------
-- The CV gives a season or months, not days. start_date and end_date stay empty
-- instead of pretending to know, and the text says when it was. The repositories
-- are private, so there are no links to them.
INSERT INTO projects (
    name, description, project_type, featured, display_order, project_url,
    technologies, your_role, team_size, slug, anchor
) VALUES (
    'Prognose der Schweizer Ausgleichsenergiepreise',
    $t$Wie unsicher ist der Strompreis von morgen, für jede Viertelstunde? Das Projekt prognostiziert die Schweizer Ausgleichsenergiepreise und gibt zu jeder Prognose an, in welchem Bereich der Preis voraussichtlich liegt. Entstanden im Herbst 2026 im Dreierteam an der FHNW. Mein Beitrag waren die Datenpipeline für die Swissgrid-Daten, grosse Teile des Backtests und die Kalibrierung der Prognosebänder. Über 152 Validierungstage enthielt das 80-Prozent-Band nach der Kalibrierung 80.3 Prozent der Preise, vorher waren es 76.1 Prozent. Das kalibrierte Modell war das beste aller verglichenen Modelle.$t$,
    'Academic', FALSE, 0, NULL,
    ARRAY['Python', 'scikit-learn', 'pandas', 'Weights & Biases'],
    'Datenpipeline, Backtest & Kalibrierung', 3,
    'project-energy-price-forecast', 'energy-price-forecast'
), (
    'LLM gegen Machine Learning: Liquiditätsprognose für Bankkonten',
    $t$Kann ein Sprachmodell Kontostände prognostizieren? Im Herbst 2026 im Zweierteam an der FHNW untersucht. Mein Beitrag waren das Hauptmodell, der Versuch mit dem LLM und der Schlussvergleich. Auf 200 Testfällen war das LLM nicht genauer als mein Gradient-Boosting-Modell. Sein 80-Prozent-Band enthielt nur 17 Prozent der tatsächlichen Kontostände. Das Hauptmodell ist ein globales Quantilmodell in scikit-learn. Auf allen Testdaten liegt sein Fehler bei 30 Tagen Prognosehorizont 49 Prozent unter dem der regelbasierten Prognose.$t$,
    'Academic', FALSE, 1, NULL,
    ARRAY['Python', 'scikit-learn', 'OpenAI API', 'Chronos-Bolt', 'pandas'],
    'Hauptmodell, LLM-Versuch & Schlussvergleich', 2,
    'project-liquidity-forecast-llm', 'liquidity-forecast-llm'
), (
    'Interaktives Dashboard: Verkehrsunfälle in der Schweiz',
    $t$Das Dashboard umfasst 267'761 Verkehrsunfälle in der Schweiz. Sie lassen sich über Karte, Zeit und Filter erkunden. Von Juli bis Dezember 2026 an der FHNW allein umgesetzt. Die Arbeit reichte von der Datenpipeline in Python bis zum Frontend mit D3.js. Danach mit fünf Personen getestet und nach ihrem Feedback überarbeitet. Das Dashboard ist öffentlich erreichbar.$t$,
    'Academic', FALSE, 2, 'https://swiss-roads-dashboard.vercel.app',
    ARRAY['D3.js', 'JavaScript', 'Python', 'Altair'],
    'Datenpipeline & Frontend', 1,
    'project-swiss-roads-dashboard', 'swiss-roads-dashboard'
), (
    'Graphanalyse einer Redaktion: 20 Minuten 2020–2024',
    $t$Wer arbeitet als Nächstes zusammen? Untersucht wurden 118'302 Artikel von 781 Medienschaffenden von 20 Minuten aus den Jahren 2020 bis 2024. Sie wurden im Zweierteam an der FHNW als Graph modelliert. Die Befunde zur Struktur wurden gegen Nullmodelle getestet. Vier Algorithmen zur Link Prediction wurden über drei rollende Zeitfenster mit einer Zufallsbasislinie verglichen. Im letzten Zeitfenster erreicht der beste eine PR-AUC von 0.194, der Zufall 0.053.$t$,
    'Academic', FALSE, 6, NULL,
    ARRAY['Python', 'NetworkX', 'SciPy', 'statsmodels', 'pandas'],
    NULL, 2,
    'project-newsroom-graph', 'newsroom-graph'
);

INSERT INTO content_translations (source_table, source_id, locale, field, value)
SELECT 'projects', p.id, 'en', t.field, to_jsonb(t.value)
FROM (VALUES
    ('project-energy-price-forecast', 'name', 'Forecasting Swiss Balance Energy Prices'),
    ('project-energy-price-forecast', 'description', $t$How uncertain is tomorrow’s power price, for every quarter hour? The project forecasts Swiss balance energy prices and gives the range each price is likely to fall in. Built in autumn 2026 at FHNW in a team of three. My contribution was the data pipeline for the Swissgrid data, large parts of the backtest and the calibration of the forecast ranges. Over 152 validation days, the 80% range contained 80.3% of the prices after calibration, up from 76.1%. The calibrated model was the best of all models compared.$t$),
    ('project-energy-price-forecast', 'your_role', 'Data Pipeline, Backtest & Calibration'),
    ('project-liquidity-forecast-llm', 'name', 'LLM versus Machine Learning: Liquidity Forecasts for Bank Accounts'),
    ('project-liquidity-forecast-llm', 'description', $t$Can a language model forecast account balances? Studied in autumn 2026 at FHNW in a team of two. My contribution was the main model, the experiment with the LLM and the final comparison. On 200 test cases, the LLM was no more accurate than my gradient boosting model. Its 80% range contained only 17% of the actual balances. The main model is a global quantile model in scikit-learn. On the full test data, its error is 49% lower than that of the rule-based forecast at a horizon of 30 days.$t$),
    ('project-liquidity-forecast-llm', 'your_role', 'Main Model, LLM Experiment & Final Comparison'),
    ('project-swiss-roads-dashboard', 'name', 'Interactive Dashboard: Road Accidents in Switzerland'),
    ('project-swiss-roads-dashboard', 'description', $t$The dashboard covers 267,761 road accidents in Switzerland. They can be explored by map, time and filters. Built alone at FHNW from July to December 2026. The work ranged from the data pipeline in Python to the front end with D3.js. Then tested with five users and revised on their feedback. The dashboard is publicly available.$t$),
    ('project-swiss-roads-dashboard', 'your_role', 'Data Pipeline & Front End'),
    ('project-newsroom-graph', 'name', 'Graph Analysis of a Newsroom: 20 Minuten 2020–2024'),
    ('project-newsroom-graph', 'description', $t$Who will work together next? The data is 118,302 articles by 781 journalists of 20 Minuten from 2020 to 2024. They were modelled as a graph in a team of two at FHNW. The structural findings were tested against null models. Four link prediction algorithms were compared with a random baseline over three rolling time windows. In the last window the best one reaches a PR-AUC of 0.194, the random baseline 0.053.$t$)
) AS t(slug, field, value)
JOIN projects p ON p.slug = t.slug;

-- -----------------------------------------------------
-- Spoken languages, so far only in German
-- -----------------------------------------------------
INSERT INTO content_translations (source_table, source_id, locale, field, value)
SELECT 'languages', l.id, 'en', t.field, to_jsonb(t.value)
FROM (VALUES
    ('lang-deutsch', 'name', 'German'),
    ('lang-deutsch', 'level', 'Native speaker'),
    ('lang-deutsch', 'description', 'German is Luca Manna’s native language.'),
    ('lang-englisch', 'name', 'English'),
    ('lang-englisch', 'level', 'B2 (Cambridge English: First)'),
    ('lang-englisch', 'description', 'English at level B2 of the Common European Framework of Reference, certified by Cambridge English: First (FCE).')
) AS t(slug, field, value)
JOIN languages l ON l.slug = t.slug
ON CONFLICT (source_table, source_id, locale, field) DO UPDATE SET value = EXCLUDED.value;

-- -----------------------------------------------------
-- Mistakes in the data
-- -----------------------------------------------------
-- The chatbot no longer uses GPT-3.5, and nothing in the code imports slowapi.
UPDATE projects
SET technologies = array_remove(array_replace(technologies, 'OpenAI GPT-3.5 Turbo', 'OpenAI API'), 'slowapi')
WHERE slug = 'project-ai-portfolio-rag-chatbot';

UPDATE languages SET description = replace(description, 'Europaeischen', 'Europäischen') WHERE slug = 'lang-englisch';

-- Was followed by a quotation mark, a comma and a line break.
UPDATE certificates SET issuing_organization = 'Cambridge University Press & Assessment' WHERE slug = 'cert-cambridge-fce';

UPDATE skills SET description = replace(description, 'PostgresSQL', 'PostgreSQL') WHERE slug = 'skill-supabase';

-- -----------------------------------------------------
-- What the site shows now
-- -----------------------------------------------------
SELECT changed.source_table, changed.slug, changed.shows, count(t.field) AS english_fields
FROM (
    SELECT 'contact_info' AS source_table, id, slug, availability AS shows FROM contact_info WHERE slug = 'contact'
    UNION ALL
    SELECT 'work_experiences', id, slug, position FROM work_experiences WHERE slug = 'work-novartis-ag-2020'
    UNION ALL
    SELECT 'education', id, slug, degree || ', ' || grade FROM education WHERE slug = 'edu-bsc-data-science-fhnw'
    UNION ALL
    SELECT 'projects', id, slug, name FROM projects WHERE slug IN (
        'project-energy-price-forecast', 'project-liquidity-forecast-llm', 'project-swiss-roads-dashboard',
        'project-newsroom-graph', 'project-ai-portfolio-rag-chatbot')
    UNION ALL
    SELECT 'languages', id, slug, level FROM languages
    UNION ALL
    SELECT 'certificates', id, slug, issuing_organization FROM certificates WHERE slug = 'cert-cambridge-fce'
    UNION ALL
    SELECT 'skills', id, slug, description FROM skills WHERE slug = 'skill-supabase'
) AS changed
LEFT JOIN content_translations t
    ON t.source_table = changed.source_table AND t.source_id = changed.id AND t.locale = 'en'
GROUP BY changed.source_table, changed.slug, changed.shows
ORDER BY changed.source_table, changed.slug;

COMMIT;
