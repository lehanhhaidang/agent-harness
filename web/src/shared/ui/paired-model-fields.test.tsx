// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { afterEach, expect, it } from "vitest";

import { PairedModelFields } from "./paired-model-fields";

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
  fireEvent.focus(input);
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
