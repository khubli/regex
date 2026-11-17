// Word-level difference between two texts, for the side-by-side view.

export type Piece = { text: string; kind: "same" | "gone" | "new" };

const tokens = (s: string) => s.match(/\s+|[^\s]+/g) ?? [];
const LIMIT = 4_000_000;   // beyond this, show the two texts without marking words

/** [old side, new side]. Removed words are marked on the old side, added words on the new. */
export function wordDiff(before: string, after: string): [Piece[], Piece[]] {
  const a = tokens(before), b = tokens(after);
  if (a.length * b.length > LIMIT) return [[{ text: before, kind: "same" }], [{ text: after, kind: "same" }]];
  const n = a.length, m = b.length;
  const lcs: Uint32Array[] = Array.from({ length: n + 1 }, () => new Uint32Array(m + 1));
  for (let i = n - 1; i >= 0; i--)
    for (let j = m - 1; j >= 0; j--)
      lcs[i][j] = a[i] === b[j] ? lcs[i + 1][j + 1] + 1 : Math.max(lcs[i + 1][j], lcs[i][j + 1]);
  const left: Piece[] = [], right: Piece[] = [];
  const push = (side: Piece[], text: string, kind: Piece["kind"]) => {
    const last = side[side.length - 1];
    if (last && last.kind === kind) last.text += text;
    else side.push({ text, kind });
  };
  let i = 0, j = 0;
  while (i < n && j < m) {
    if (a[i] === b[j]) { push(left, a[i], "same"); push(right, b[j], "same"); i++; j++; }
    else if (lcs[i + 1][j] >= lcs[i][j + 1]) push(left, a[i++], "gone");
    else push(right, b[j++], "new");
  }
  while (i < n) push(left, a[i++], "gone");
  while (j < m) push(right, b[j++], "new");
  return [left, right];
}
