// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { afterEach, expect, it, vi } from "vitest";

import { modelForProvider, PairedModelFields } from "./paired-model-fields";

afterEach(cleanup);

function show() {
  const added: string[] = [];
  function Harness() {
    const [models, setModels] = useState(["m1", "m2"]);
    return (
      <PairedModelFields
        provider="p"
        model="m1"
        loading={false}
        emptyLabel="None"
        options={[{ value: "p", label: "Provider" }]}
        providerLabel="Provider"
        modelLabel="Model"
        modelSuggestionsByProvider={{ p: models }}
        onAddModel={(_provider, model) => added.push(model)}
        onRemoveModel={(_provider, model) => setModels(models.filter((item) => item !== model))}
        onCommit={() => {}}
      />
    );
  }
  render(<Harness />);
  return { added, input: document.querySelector<HTMLInputElement>('input[name="model"]')! };
}

it("does not add the chosen model back after it is removed from the list", () => {
  const { added, input } = show();
  fireEvent.mouseDown(input);
  fireEvent.mouseDown(screen.getByLabelText("Remove m1"));
  fireEvent.blur(input);
  expect(added).toEqual([]);
});

it("adds a newly typed model to the list", () => {
  const { added, input } = show();
  fireEvent.focus(input);
  fireEvent.change(input, { target: { value: "m3" } });
  fireEvent.blur(input);
  expect(added).toEqual(["m3"]);
});

it("offers only the models of a provider with a fixed list", () => {
  const commit = vi.fn<(choice: unknown) => void>();
  render(
    <PairedModelFields
      provider="lent"
      model="Gone"
      loading={false}
      emptyLabel="None"
      options={[{ value: "lent", label: "Agent Harness" }]}
      providerLabel="Provider"
      modelLabel="Model"
      fixedModelsByProvider={{ lent: ["Fast", "Smart"] }}
      onCommit={commit}
    />,
  );

  fireEvent.click(screen.getByRole("combobox", { name: "Model" }));

  // No text to type in, and the model that was taken away stays readable.
  expect(document.querySelector('input[type="text"][name="model"]')).toBeNull();
  expect(screen.getAllByRole("option").map((item) => item.textContent)).toEqual([
    "Fast",
    "Smart",
    "Gone",
  ]);
});

it("takes a model the new provider knows", () => {
  const providers = [
    { name: "own", model_placeholder: "rerank-v3" },
    { name: "lent", model_placeholder: "Best", models: ["Best", "Cheap"] },
  ];

  expect(modelForProvider(providers, { from: "own", to: "lent", model: "mine" })).toBe("Best");
  expect(modelForProvider(providers, { from: "lent", to: "own", model: "Best" })).toBe("rerank-v3");
  expect(modelForProvider(providers, { from: "", to: "own", model: "mine" })).toBe("mine");
});

it("swaps a provider's suggested model for the new provider's own", async () => {
  const change = vi.fn<(choice: unknown) => void>();
  render(
    <PairedModelFields
      provider="a"
      model="small"
      loading={false}
      emptyLabel="None"
      options={[
        { value: "a", label: "Vendor A" },
        { value: "b", label: "Vendor B" },
      ]}
      providerLabel="Provider"
      modelLabel="Model"
      modelSuggestionsByProvider={{ a: ["small"], b: ["a/small"] }}
      onChange={change}
    />,
  );
  fireEvent.click(screen.getByRole("combobox", { name: "Provider" }));
  const option = await screen.findByRole("option", { name: "Vendor B" });
  fireEvent.pointerDown(option, { pointerType: "mouse" });
  fireEvent.mouseMove(option);
  fireEvent.click(option);
  expect(change).toHaveBeenLastCalledWith({ provider: "b", model: "a/small" });
});
