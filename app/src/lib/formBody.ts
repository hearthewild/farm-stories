// What a register's form sends to the farm: the boxes on it, and the few things it carries that have no box.

type Box = { key: string; type?: string; attr?: boolean }

/** Sent although no box shows them: a budget's lines, and which animals or which batch the record is about. */
const CARRIED = ['spend', 'earn', 'group_uid', 'batch_uid']

export function formBody(fields: Box[], v: Record<string, unknown>): Record<string, unknown> {
  const body: Record<string, unknown> = {}
  const at: Record<string, unknown> = {}
  for (const f of fields) {
    const x = f.type === 'bool' ? !!v[f.key] : v[f.key]
    if (f.attr) at[f.key] = x
    else body[f.key] = x
  }
  if (Object.keys(at).length) body.attrs = at
  for (const k of CARRIED) if (k in v && !fields.some((f) => f.key === k)) body[k] = v[k]
  return body
}
