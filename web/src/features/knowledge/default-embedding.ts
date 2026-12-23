import type { EmbeddingBody, EmbeddingProviderResponse } from "@/shared/api";

/** The first configured provider that names a model, or keywords only when there is none. */
export function defaultEmbedding(
  providers: readonly EmbeddingProviderResponse[] | undefined,
): Required<EmbeddingBody> {
  for (const item of providers ?? []) {
    const model = item.models?.[0] ?? item.suggested_models?.[0];
    if (item.configured && model) return { provider: item.name, model };
  }
  return { provider: null, model: null };
}
