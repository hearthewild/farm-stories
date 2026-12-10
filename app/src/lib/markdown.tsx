// A small Markdown reader for the journal, as Day One writes it: headings, bold, italic, strikethrough, ==highlight==,
// `code`, links, lists, checklists, quotes, rules and code blocks, plus #tags. It builds React elements only (never
// raw HTML), so words in an entry can't run as code. Links open only for http(s) and mailto addresses.
import { Fragment, type ReactNode } from 'react'

const SAFE = /^(https?:\/\/|mailto:)/i

/** Inline marks inside one line. */
export function inline(text: string, onTag?: (tag: string) => void, key = 'i'): ReactNode[] {
  const out: ReactNode[] = []
  // order matters: code first (nothing inside it is a mark), then links, then the paired marks
  const re = /(`[^`]+`)|(\[[^\]]+\]\([^)\s]+\))|(\*\*[^*]+\*\*|__[^_]+__)|(~~[^~]+~~)|(==[^=]+==)|(\*[^*\s][^*]*\*|_[^_\s][^_]*_)|((?<![\w&#/])#[A-Za-z][\w-]{1,40})|(https?:\/\/[^\s)]+)/g
  let last = 0, n = 0, m: RegExpExecArray | null
  while ((m = re.exec(text))) {
    if (m.index > last) out.push(text.slice(last, m.index))
    const t = m[0], k = `${key}-${n++}`
    if (m[1]) out.push(<code key={k}>{t.slice(1, -1)}</code>)
    else if (m[2]) {
      const [, label, href] = /^\[([^\]]+)\]\(([^)\s]+)\)$/.exec(t) ?? []
      out.push(SAFE.test(href ?? '') ? <a key={k} href={href} target="_blank" rel="noopener noreferrer">{inline(label, onTag, k)}</a> : <span key={k}>{label}</span>)
    } else if (m[3]) out.push(<strong key={k}>{inline(t.slice(2, -2), onTag, k)}</strong>)
    else if (m[4]) out.push(<s key={k}>{inline(t.slice(2, -2), onTag, k)}</s>)
    else if (m[5]) out.push(<mark key={k}>{inline(t.slice(2, -2), onTag, k)}</mark>)
    else if (m[6]) out.push(<em key={k}>{inline(t.slice(1, -1), onTag, k)}</em>)
    else if (m[7]) out.push(onTag ? <button key={k} type="button" className="md-tag" onClick={(e) => { e.stopPropagation(); onTag(t.slice(1)) }}>{t}</button> : <span key={k} className="md-tag">{t}</span>)
    else if (m[8]) out.push(<a key={k} href={t} target="_blank" rel="noopener noreferrer">{t.replace(/^https?:\/\//, '')}</a>)
    last = m.index + t.length
  }
  if (last < text.length) out.push(text.slice(last))
  return out
}

type Block =
  | { t: 'h'; level: number; text: string }
  | { t: 'p'; lines: string[] }
  | { t: 'ul' | 'ol'; items: { text: string; check: null | boolean }[] }
  | { t: 'quote'; lines: string[] }
  | { t: 'hr' }
  | { t: 'code'; text: string }

export function blocks(src: string): Block[] {
  const lines = (src || '').replace(/\r\n?/g, '\n').split('\n')
  const out: Block[] = []
  let i = 0
  while (i < lines.length) {
    const l = lines[i]
    if (!l.trim()) { i++; continue }
    if (/^```/.test(l)) {
      const body: string[] = []
      i++
      while (i < lines.length && !/^```/.test(lines[i])) body.push(lines[i++])
      i++
      out.push({ t: 'code', text: body.join('\n') })
      continue
    }
    const h = /^(#{1,3})\s+(.*)$/.exec(l)
    if (h) { out.push({ t: 'h', level: h[1].length, text: h[2] }); i++; continue }
    if (/^\s*([-*_])(\s*\1){2,}\s*$/.test(l)) { out.push({ t: 'hr' }); i++; continue }
    if (/^>\s?/.test(l)) {
      const q: string[] = []
      while (i < lines.length && /^>\s?/.test(lines[i])) q.push(lines[i++].replace(/^>\s?/, ''))
      out.push({ t: 'quote', lines: q })
      continue
    }
    const li = /^\s*([-*+]|\d+[.)])\s+(.*)$/
    if (li.test(l)) {
      const ordered = /^\s*\d/.test(l)
      const items: { text: string; check: null | boolean }[] = []
      while (i < lines.length && li.test(lines[i]) && /^\s*\d/.test(lines[i]) === ordered) {
        const text = li.exec(lines[i])![2]
        const c = /^\[( |x|X)\]\s*(.*)$/.exec(text)
        items.push(c ? { text: c[2], check: c[1] !== ' ' } : { text, check: null })
        i++
      }
      out.push({ t: ordered ? 'ol' : 'ul', items })
      continue
    }
    const p: string[] = []
    while (i < lines.length && lines[i].trim() && !/^(#{1,3}\s|>|```|\s*([-*+]|\d+[.)])\s)/.test(lines[i])) p.push(lines[i++])
    if (!p.length) p.push(lines[i++])
    out.push({ t: 'p', lines: p })
  }
  return out
}

/** An entry's words, read. `onTag` makes #tags into buttons (search by that tag). */
export function Markdown({ text, onTag, className = 'md' }: { text: string; onTag?: (tag: string) => void; className?: string }) {
  return (
    <div className={className}>
      {blocks(text).map((b, i) => {
        const k = `b${i}`
        switch (b.t) {
          case 'h': return b.level === 1 ? <h3 key={k}>{inline(b.text, onTag, k)}</h3> : b.level === 2 ? <h4 key={k}>{inline(b.text, onTag, k)}</h4> : <h5 key={k}>{inline(b.text, onTag, k)}</h5>
          case 'hr': return <hr key={k} />
          case 'code': return <pre key={k}><code>{b.text}</code></pre>
          case 'quote': return <blockquote key={k}>{b.lines.map((l, j) => <Fragment key={j}>{j > 0 && <br />}{inline(l, onTag, `${k}-${j}`)}</Fragment>)}</blockquote>
          case 'p': return <p key={k}>{b.lines.map((l, j) => <Fragment key={j}>{j > 0 && <br />}{inline(l, onTag, `${k}-${j}`)}</Fragment>)}</p>
          default: {
            const L = b.t === 'ol' ? 'ol' : 'ul'
            const checks = b.items.some((x) => x.check !== null)
            return (
              <L key={k} className={checks ? 'md-checks' : undefined}>
                {b.items.map((x, j) => (
                  <li key={j} className={x.check === null ? undefined : x.check ? 'done' : 'todo'}>
                    {x.check !== null && <span className="md-box" aria-label={x.check ? 'done' : 'not done'}>{x.check ? '✓' : ''}</span>}
                    {inline(x.text, onTag, `${k}-${j}`)}
                  </li>
                ))}
              </L>
            )
          }
        }
      })}
    </div>
  )
}

/** The first line as a title and the rest as plain text, for cards (marks taken out). */
export function titleAndRest(text: string): [string, string] {
  const plain = (s: string) => s.replace(/^#{1,3}\s+/, '').replace(/^\s*([-*+]|\d+[.)])\s+(\[[ xX]\]\s*)?/, '').replace(/^>\s?/, '')
    .replace(/\[([^\]]+)\]\([^)]+\)/g, '$1').replace(/(\*\*|__|~~|==|`)/g, '').replace(/(^|\s)[*_]([^*_]+)[*_]/g, '$1$2')
  // rules, code fences and lines of only #tags (shown as chips beside the card) are left out
  const lines = (text || '').split('\n').map((l) => l.trim()).filter((l) => l && !/^(```|[-*_]{3,})$/.test(l) && !/^(#[A-Za-z][\w-]*\s*)+$/.test(l))
  return [plain(lines[0] ?? ''), lines.slice(1).map(plain).join(' ')]
}
