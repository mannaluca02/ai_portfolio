-- Adds the BaselHack 2026 project (Pax challenge, 2nd place) with its English overlay.
-- The embedding is generated afterwards for this row only, not by re-running
-- generate_embeddings.py, so updated_at on the other rows stays untouched.
BEGIN;

INSERT INTO projects (
    name, description, project_type, start_date, end_date,
    project_url, github_url, demo_url, technologies, your_role, team_size,
    client_company, slug, anchor
)
SELECT
    'Paxi (Pax Digital Advisor)',
    $t$Am BaselHack 2026 in drei Tagen im Fünferteam entstanden und mit dem 2. Platz ausgezeichnet, Challenge „Pax Digital Advisor“ der Pax. Paxi ist ein sprachgesteuerter Vorsorge- und Lebensversicherungsberater: Aus einem Gespräch über Einkommen, Familie, Wohneigentum und Pensionierung entstehen ein Finanzbild über alle drei Säulen, live wachsende Grafiken und erklärbare Produktempfehlungen bis zur Demo-Police im Kundenportal. Mein Beitrag war das Frontend: eine Angular-PWA mit Signals, ein Case Store mit Versionsschutz gegen veraltete Stände, ein Live-Grafik-Feed mit ECharts, Tabs für Risiken, Chat und Info, Paxis Avatar mit Fortschrittsring sowie Übersetzung zur Laufzeit in DE/FR/IT/EN. Leitprinzip: Das Sprachmodell schlägt nur Fakten vor, gerechnet wird über 24 Operationen der Logismata-API. Backend: NestJS mit OpenAI GPT-Live über WebRTC, betrieben als Cloudflare Worker mit Durable Objects.$t$,
    -- Same type as the other hackathon project.
    (SELECT project_type FROM projects WHERE slug = 'project-postfinance-horizons'),
    '2026-10-30',
    '2026-11-01',
    'https://mannaluca02.github.io/basel_hack/',
    'https://github.com/mannaluca02/basel_hack',
    'https://paxi.rushworks.workers.dev',
    ARRAY['Angular', 'TypeScript', 'RxJS', 'ECharts', 'Transloco', 'NestJS', 'Zod',
          'OpenAI GPT-Live', 'WebRTC', 'Cloudflare Workers', 'GitHub Actions'],
    'Frontend Engineer, Angular-App & Live-Visualisierung',
    5,
    'Pax (Challenge-Geberin)',
    'project-paxi',
    'paxi';

INSERT INTO content_translations (source_table, source_id, locale, field, value)
SELECT 'projects', p.id, 'en', t.field, to_jsonb(t.value)
FROM projects p
CROSS JOIN (VALUES
    ('description', $t$Built in three days by a team of five at BaselHack 2026 and awarded 2nd place, for Pax’s “Pax Digital Advisor” challenge. Paxi is a voice-driven pension and life insurance advisor: a conversation about income, family, home ownership and retirement becomes a financial picture across all three pillars, live-updating charts and explainable product recommendations, through to a demo policy in the customer portal. My contribution was the frontend: an Angular PWA with signals, a case store with version guards against stale state, a live chart feed built with ECharts, tabs for risks, chat and info, Paxi’s avatar with a progress ring, and runtime localisation in DE/FR/IT/EN. Guiding principle: the language model only proposes facts; all calculations run through 24 Logismata API operations. Backend: NestJS with OpenAI GPT-Live over WebRTC, deployed as a Cloudflare Worker with Durable Objects.$t$),
    ('your_role', 'Frontend Engineer, Angular App & Live Visualisation'),
    ('client_company', 'Pax (challenge sponsor)')
) AS t(field, value)
WHERE p.slug = 'project-paxi';

COMMIT;
