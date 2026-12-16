// Which language the phone listens in, and whether it can do it without the internet.

const same = (x: string) => x.replace('_', '-').toLowerCase()

/** The way to listen first. Only the exact language is asked for on the phone itself: a phone that has US English and
 *  is told to hear Indian English on its own refuses, though its speech service would have managed. */
export function firstTry(lang: string, installed: string[]): { lang: string; onPhone: boolean } {
  return { lang, onPhone: installed.some((x) => same(x) === same(lang)) }
}

/** If that fails (no internet, or the service doesn't have it): another kind of the same language that is on the phone. */
export function secondTry(lang: string, installed: string[]): { lang: string; onPhone: boolean } | null {
  const near = installed.find((x) => same(x) !== same(lang) && same(x).split('-')[0] === same(lang).split('-')[0])
  return near ? { lang: near.replace('_', '-'), onPhone: true } : null
}
