import Image from 'next/image'
import { useLocale, useTranslations } from 'next-intl'

// Real samples of the trained model (run baseline_s0, EVAL_SEED 2022, images
// 45, 34 and 71), re-sampled with the same noise to keep the steps in between.
// Each file is one strip: six 192 px frames with 6 px transparent gaps.
const STEPS = [0, 300, 600, 800, 950, 1000]
const MOTIFS = ['mountain', 'forest', 'street'] as const
const FRAME = 192
const GAP = 6
const WIDTH = STEPS.length * FRAME + (STEPS.length - 1) * GAP

export default function DiffusionProcess() {
  const t = useTranslations('DiffusionProcess')
  const locale = useLocale()
  const format = new Intl.NumberFormat(locale === 'de' ? 'de-CH' : 'en-GB')

  return (
    <figure>
      <h4 className="text-sm font-semibold text-text-light dark:text-text-dark mb-3 uppercase tracking-wider">
        {t('title')}
      </h4>
      <div
        aria-hidden="true"
        className="grid grid-cols-6 mb-2 text-center text-xs text-text-secondary-light dark:text-text-secondary-dark"
        style={{ columnGap: `${(GAP / WIDTH) * 100}%` }}
      >
        {STEPS.map(step => (
          <span key={step}>
            <span className="hidden sm:inline">{t('step')} </span>
            {format.format(step)}
          </span>
        ))}
      </div>
      <div className="space-y-1.5">
        {MOTIFS.map(motif => (
          <Image
            key={motif}
            src={`/projects/ddpm/${motif}.webp`}
            alt={t(`alt.${motif}`)}
            width={WIDTH}
            height={FRAME}
            unoptimized
            className="w-full h-auto"
          />
        ))}
      </div>
      <figcaption className="mt-3 text-sm text-text-secondary-light dark:text-text-secondary-dark">
        {t('caption')}
      </figcaption>
    </figure>
  )
}
