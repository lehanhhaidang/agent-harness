/**
 * Extracts the operation-only prefix (`[{ _id }]`) from a generated `@hey-api/openapi-ts` query key
 * so broad invalidations stay compile-time coupled to the generated SDK instead of raw strings.
 */
export function operationKeyPrefix(key: readonly [{ readonly _id: string }]): [{ _id: string }] {
  return [{ _id: key[0]._id }];
}
