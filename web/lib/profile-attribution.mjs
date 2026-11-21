/** Attribute the personal part of an additive sparse model to actual profile titles.
 * Normalization constants come from the complete user profile, not from a
 * separately normalized one-title recommendation. Quality/popularity have no
 * title attribution. Resolve only displayed cards, after watched-title filtering.
 * @param {Array<{movieId:number,title:string}>} items
 * @param {number[]} likedRows
 * @param {Set<number>} favoriteRows
 * @param {Array<{group:import('./recommender.mjs').SparseGroup,coefficient:number}>} signals
 * @param {{starter:string,unmatched:string,suffix?:string}} messages
 */
export function profileReason(items, likedRows, favoriteRows, signals, messages) {
  const active = signals.filter(signal => signal.coefficient > 0 && Number.isFinite(signal.coefficient));
  const seeds = [...likedRows].sort((left, right) => items[left].movieId - items[right].movieId);
  /** @type {Map<number,string>} */
  const cache = new Map();
  /** @type {Array<{group:import('./recommender.mjs').SparseGroup,coefficient:number,features:Map<number,number>[]}>|undefined} */
  let prepared;
  return (/** @type {number} */ row) => {
    if (!seeds.length) return messages.starter;
    if (cache.has(row)) return /** @type {string} */ (cache.get(row));
    prepared ??= active.map(({ group, coefficient }) => ({ group, coefficient,
      features: seeds.map(seed => {
        const features = new Map();
        for (let at = group.indptr[seed]; at < group.indptr[seed + 1]; at++) {
          const column = group.indices[at];
          features.set(column, (features.get(column) || 0) + group.data[at]);
        }
        return features;
      }),
    }));
    let strongest = -1, maximum = 0;
    for (let seed = 0; seed < seeds.length; seed++) {
      let contribution = 0;
      for (const { group, coefficient, features } of prepared) {
        for (let at = group.indptr[row]; at < group.indptr[row + 1]; at++) {
          contribution += coefficient * group.data[at] * (features[seed].get(group.indices[at]) || 0);
        }
      }
      if (contribution > maximum) { maximum = contribution; strongest = seeds[seed]; }
    }
    const reason = strongest < 0 ? messages.unmatched
      : `Because you ${favoriteRows.has(strongest) ? `favorited “${items[strongest].title}”` : `rated “${items[strongest].title}” highly`}.${messages.suffix || ''}`;
    cache.set(row, reason);
    return reason;
  };
}
