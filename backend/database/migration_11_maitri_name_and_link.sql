-- Spells the client's name the way they do (Maitrī, U+012B) in the project
-- name, client, description and English overlay, and links the production
-- domain. Slug and anchor stay ASCII so existing links keep working.
-- The embedding of this row has to be regenerated afterwards, because name,
-- description, client_company and project_url are part of the embedded text.
BEGIN;

UPDATE projects
SET name = 'Maitrī Studio',
    client_company = 'Maitrī Studio',
    description = replace(description, 'Maitri Studio', 'Maitrī Studio'),
    project_url = 'https://www.maitri-studio.ch/'
WHERE slug = 'project-maitri-studio';

UPDATE content_translations t
SET value = to_jsonb(replace(t.value #>> '{}', 'Maitri Studio', 'Maitrī Studio'))
FROM projects p
WHERE p.slug = 'project-maitri-studio'
  AND t.source_table = 'projects' AND t.source_id = p.id
  AND t.locale = 'en' AND t.field = 'description';

COMMIT;
