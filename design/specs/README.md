# Behavior specs

Each step of a phase starts with a short spec here, approved by the owner before any code is written. The phase plan says what a step delivers and why; the spec says exactly how it behaves.

File name: `<phase>-<step>-<short-name>.md`, for example `P2-01-deployments-schema.md` or `P7-01-evaluation-port-and-ragas.md`.

## Contents

1. **Goal**: one or two sentences, linking the phase plan's step.
2. **Behavior**: concrete examples, each an input and the expected result. Cover the normal path first, then edge cases and errors (with their error codes).
3. **Access and limits**: who may do it, what is refused, which limits apply and their suggested defaults.
4. **Not in this step**: what is deliberately left out.
5. **Open questions**: anything the owner must decide; a spec with open questions is not approved.

## Rules

- Tests are written from the examples in the spec; each example has a test.
- A change of behavior during coding updates the spec in the same pull request.
- The pull request description lists the spec it implements.
- Sources follow the same rule as the design documents: say whether a behavior comes from research, an established platform, or our own choice.
