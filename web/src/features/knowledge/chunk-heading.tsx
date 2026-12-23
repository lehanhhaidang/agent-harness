/** The section a chunk belongs to ("Chapter 1 > Leave"), above its text; nothing when it has none. */
export function ChunkHeading({ heading }: { heading: string }) {
  if (!heading) return null;
  return <p className="font-medium break-words">{heading}</p>;
}
