"use client";

import { useState } from "react";
import { useTranslation } from "react-i18next";

import { ModelChoiceFields } from "@/features/providers";
import { type KnowledgeGraphResponse, type ModelChoiceBody, useApiErrorText } from "@/shared/api";
import {
  Badge,
  type BadgeTone,
  Button,
  ConfirmButton,
  FormError,
  Panel,
  PanelSkeleton,
  TextareaField,
} from "@/shared/ui";

import {
  useKnowledgeGraph,
  useRebuildKnowledgeGraph,
  useSaveKnowledgeGraph,
} from "./knowledge-graph-queries";

const MAX_GUIDANCE_CHARS = 4_000;

/** Turning a knowledge base's graph on and off, the model that builds it, and how far it is. */
export function KnowledgeGraphPanel({
  kbId,
  hasEmbedding,
}: {
  kbId: string;
  hasEmbedding: boolean;
}) {
  const errorText = useApiErrorText();
  const graph = useKnowledgeGraph(kbId);

  if (graph.isError) return <FormError>{errorText(graph.error)}</FormError>;
  if (!graph.data) return <PanelSkeleton lines={3} />;
  return <GraphForm kbId={kbId} graph={graph.data} hasEmbedding={hasEmbedding} />;
}

function GraphForm({
  kbId,
  graph,
  hasEmbedding,
}: {
  kbId: string;
  graph: KnowledgeGraphResponse;
  hasEmbedding: boolean;
}) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const save = useSaveKnowledgeGraph(kbId);
  const rebuild = useRebuildKnowledgeGraph(kbId);
  const [model, setModel] = useState<ModelChoiceBody>({
    provider: graph.provider,
    model: graph.model,
  });
  const [guidance, setGuidance] = useState(graph.guidance);
  const complete = Boolean(model.provider && model.model);
  const changed =
    (model.provider ?? null) !== graph.provider ||
    (model.model ?? null) !== graph.model ||
    guidance.trim() !== graph.guidance;
  const busy = save.isPending || rebuild.isPending;
  const error = save.error ?? rebuild.error;

  function commit(enabled: boolean) {
    rebuild.reset();
    save.mutate({ path: { kb_id: kbId }, body: { ...model, guidance, enabled } });
  }

  return (
    <Panel
      title={t("knowledge.graph.title")}
      description={t("knowledge.graph.hint")}
      actions={
        <Badge tone={graph.enabled ? "success" : "neutral"}>
          {t(graph.enabled ? "knowledge.graph.on" : "knowledge.graph.off")}
        </Badge>
      }
    >
      <ModelChoiceFields
        value={{ provider: graph.provider, model: graph.model }}
        emptyLabel={t("knowledge.graph.noModel")}
        onCommit={setModel}
      />
      <TextareaField
        label={t("knowledge.graph.guidance")}
        description={t("knowledge.graph.guidanceHint")}
        placeholder={t("knowledge.graph.guidancePlaceholder")}
        rows={4}
        maxLength={MAX_GUIDANCE_CHARS}
        value={guidance}
        onChange={(event) => setGuidance(event.target.value)}
      />
      {graph.enabled ? <GraphProgress graph={graph} /> : null}
      {hasEmbedding ? null : (
        <p className="text-sm text-warning">{t("knowledge.graph.needsEmbedding")}</p>
      )}
      <FormError>{error ? errorText(error) : null}</FormError>
      <GraphActions
        graph={graph}
        changed={changed}
        ready={!busy && complete && hasEmbedding}
        busy={busy}
        onSave={commit}
        onRebuild={() => {
          save.reset();
          rebuild.mutate({ path: { kb_id: kbId } });
        }}
      />
    </Panel>
  );
}

/** Turning on and building again ask first, because every passage is a model call. */
function GraphActions({
  graph,
  changed,
  ready,
  busy,
  onSave,
  onRebuild,
}: {
  graph: KnowledgeGraphResponse;
  changed: boolean;
  ready: boolean;
  busy: boolean;
  onSave: (enabled: boolean) => void;
  onRebuild: () => void;
}) {
  const { t } = useTranslation();
  return (
    <div className="flex flex-wrap justify-end gap-2">
      {graph.enabled ? (
        <>
          <Button variant="secondary" disabled={busy} onClick={() => onSave(false)}>
            {t("knowledge.graph.turnOff")}
          </Button>
          {graph.failed + graph.outdated > 0 && !changed ? (
            <ConfirmButton
              variant="primary"
              disabled={busy}
              title={t("knowledge.graph.rebuildTitle")}
              description={t("knowledge.graph.cost", { count: graph.passages_to_build })}
              confirmLabel={t("knowledge.graph.rebuild")}
              cancelLabel={t("common.cancel")}
              onConfirm={onRebuild}
            >
              {t("knowledge.graph.rebuild")}
            </ConfirmButton>
          ) : null}
          {changed ? (
            <Button disabled={!ready} onClick={() => onSave(true)}>
              {t("common.save")}
            </Button>
          ) : null}
        </>
      ) : (
        <ConfirmButton
          variant="primary"
          disabled={!ready}
          title={t("knowledge.graph.turnOnTitle")}
          description={t("knowledge.graph.cost", { count: graph.passages_to_build })}
          confirmLabel={t("knowledge.graph.turnOn")}
          cancelLabel={t("common.cancel")}
          onConfirm={() => onSave(true)}
        >
          {t("knowledge.graph.turnOn")}
        </ConfirmButton>
      )}
    </div>
  );
}

const COUNTS: readonly {
  key: "ready" | "building" | "waiting" | "outdated" | "failed";
  tone: BadgeTone;
}[] = [
  { key: "ready", tone: "success" },
  { key: "building", tone: "neutral" },
  { key: "waiting", tone: "neutral" },
  { key: "outdated", tone: "warning" },
  { key: "failed", tone: "danger" },
];

function GraphProgress({ graph }: { graph: KnowledgeGraphResponse }) {
  const { t } = useTranslation();
  return (
    <div role="status" className="flex flex-col gap-2">
      <div className="flex flex-wrap gap-2">
        {COUNTS.filter(({ key }) => key === "ready" || graph[key] > 0).map(({ key, tone }) => (
          <Badge key={key} tone={tone}>
            {t(`knowledge.graph.counts.${key}`, { count: graph[key] })}
          </Badge>
        ))}
      </div>
      {graph.outdated > 0 ? (
        <p className="text-sm text-muted">{t("knowledge.graph.outdatedHint")}</p>
      ) : null}
      {graph.error ? <p className="text-sm text-danger">{graph.error}</p> : null}
    </div>
  );
}
