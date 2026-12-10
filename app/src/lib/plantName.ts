// How a plant is told apart from others of its kind. Its name is its kind ("Silver Oak"); its number among the plants
// of that kind is kept apart (14), so plants can be counted and filtered by kind. Where they need telling apart, they
// read "Silver Oak #14"; a plant with a name of its own reads "Lightning (Silver Oak #14)".
type Named = { label?: string | null; number?: number | null; nickname?: string | null }

export const tagOf = (p: Named) => `${p.label ?? 'Plant'}${p.number != null ? ` #${p.number}` : ''}`
export const fullName = (p: Named) => (p.nickname ? `${p.nickname} (${tagOf(p)})` : tagOf(p))
