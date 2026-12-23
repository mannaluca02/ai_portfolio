-- Adds the DDPM and Maitri Studio projects (both featured) with their English
-- overlays and removes the CNN project from the featured tab.
-- The embeddings are generated afterwards for the two new rows only, not by
-- re-running generate_embeddings.py.
-- Maitri: project_url stays NULL until launch, maitri-studio.ch still serves
-- the client's old website. The repository is private, so no github_url.
BEGIN;

INSERT INTO projects (
    name, description, project_type, featured, display_order, start_date, end_date,
    project_url, github_url, demo_url, technologies, your_role, team_size,
    client_company, slug, anchor
) VALUES (
    'Diffusion Model from Scratch (DDPM)',
    $t$Nachbau des DDPM-Papers von Ho et al. (2020) in PyTorch und ein kontrolliertes Experiment dazu: Wie wichtig ist es, dass das Modell den aktuellen Zeitschritt kennt? U-Net, Noise Schedule, Training und Sampler sind von Grund auf umgesetzt und wurden vor dem Training mit drei Korrektheitschecks geprüft. Trainiert wurde auf 11'150 Landschaftsbildern (64 × 64 Pixel), bereinigt um Duplikate. Das Vergleichsmodell erhält statt des echten Zeitschritts immer denselben Wert, alles andere bleibt gleich, mit drei Seeds pro Modell. Ergebnis: Der Fehler der Rauschvorhersage steigt nur um 0.41 Prozent, die Bildqualität leidet trotzdem deutlich, die Kernel Inception Distance liegt 48 Prozent höher. Das Modell kann das Rauschniveau also grösstenteils aus dem Bild ablesen, für gleich gute Bilder reicht das nicht. Laufendes Projekt im Modul Vertiefung Deep Learning an der FHNW.$t$,
    'Academic', TRUE, 3, '2026-10-10', NULL,
    NULL, 'https://github.com/mannaluca02/vdl', NULL,
    ARRAY['Python', 'PyTorch', 'torchvision', 'Diffusion Models', 'U-Net', 'Weights & Biases',
          'NumPy', 'pandas', 'SciPy', 'scikit-learn', 'Matplotlib', 'Hugging Face Datasets',
          'Jupyter', 'Git'],
    'Data Scientist', 1, NULL,
    'project-ddpm-diffusion-model', 'ddpm-diffusion-model'
), (
    'Maitri Studio',
    $t$Webseite und Buchungsplattform für die Yoga-Retreats von Maitri Studio, als Kundenprojekt allein umgesetzt, von den Anforderungen über Wireframes bis zum Deployment. Sie löst beim Start die bisherige Webseite und rund 20 Excel-Listen ab. Buchung, Zahlung über Stripe, Rechnungen, digitale Unterschriften, Warteliste und Kundenverwaltung greifen auf eine gemeinsame PostgreSQL-Datenbank zu, im Admin-Bereich sind Belegung und Buchungen pro Retreat sichtbar. Die grösste Herausforderung ist der Buchungsstart, wenn viele Personen gleichzeitig um wenige Plätze konkurrieren: Reservierungen laufen deshalb in SQL-Transaktionen mit Sperren. In 14 Lasttest-Läufen mit bis zu 200 Versuchen pro Sekunde wurde kein Platz doppelt vergeben. Aktuell in der Alpha, der öffentliche Start folgt.$t$,
    'Client Work', TRUE, 4, '2026-11-20', NULL,
    NULL, NULL, NULL,
    ARRAY['Next.js', 'React', 'TypeScript', 'Payload CMS', 'PostgreSQL', 'Drizzle ORM',
          'Tailwind CSS', 'Stripe', 'SignWell', 'Resend', 'Vitest', 'Playwright', 'k6',
          'Docker', 'GitHub Actions', 'Vercel', 'Neon', 'Sentry'],
    'Full-Stack Developer', 1, 'Maitri Studio',
    'project-maitri-studio', 'maitri-studio'
);

INSERT INTO content_translations (source_table, source_id, locale, field, value)
SELECT 'projects', p.id, 'en', 'description', to_jsonb(t.value)
FROM (VALUES
    ('project-ddpm-diffusion-model', $t$A PyTorch reimplementation of the DDPM paper by Ho et al. (2020) with a controlled experiment on top: how much does it matter that the model knows the current timestep? U-Net, noise schedule, training and sampler are built from scratch and passed three correctness checks before training. The model was trained on 11,150 landscape images (64 × 64 pixels) after removing duplicates. The comparison model always receives the same value instead of the real timestep; everything else stays the same, with three seeds per model. Result: the noise prediction error rises by only 0.41%, yet image quality suffers clearly, with a Kernel Inception Distance 48% higher. The model can largely read the noise level from the image itself, but that is not enough for equally good images. Ongoing project in the Advanced Deep Learning module at FHNW.$t$),
    ('project-maitri-studio', $t$Website and booking platform for the yoga retreats of Maitri Studio, a client project built alone from requirements and wireframes to deployment. At launch it replaces the existing website and around 20 Excel lists. Booking, payment via Stripe, invoices, digital signatures, waitlist and customer management share one PostgreSQL database, and the admin area shows occupancy and bookings for each retreat. The biggest challenge is the moment bookings open, when many people compete for a few places at once, so reservations run in SQL transactions with locks. In 14 load test runs with up to 200 attempts per second, no place was ever assigned twice. Currently in alpha, with the public launch to follow.$t$)
) AS t(slug, value)
JOIN projects p ON p.slug = t.slug;

-- No longer featured, stays visible under "Alle Projekte".
UPDATE projects SET featured = FALSE WHERE slug = 'project-cnn-hyperparameter-tuning';

COMMIT;
