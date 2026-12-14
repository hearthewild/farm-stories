// The phone's FarmDb over Node's own SQLite, for the tests.
import { DatabaseSync } from 'node:sqlite'
import type { FarmDb, Val } from '../src/farm/store.ts'

export function nodeDb(path = ':memory:'): FarmDb & { close(): void } {
  const db = new DatabaseSync(path)
  let depth = 0
  return {
    run: (sql, args = []) => { db.prepare(sql).run(...(args as Val[])) },
    all: <T,>(sql: string, args: Val[] = []) => db.prepare(sql).all(...args) as T[],
    get: <T,>(sql: string, args: Val[] = []) => db.prepare(sql).get(...args) as T | undefined,
    exec: (sql) => db.exec(sql),
    tx: (fn) => {
      const sp = `sp${depth++}`
      db.exec(`SAVEPOINT ${sp}`)
      try { const r = fn(); db.exec(`RELEASE ${sp}`); return r } catch (e) { db.exec(`ROLLBACK TO ${sp}; RELEASE ${sp}`); throw e } finally { depth-- }
    },
    close: () => db.close(),
  }
}
