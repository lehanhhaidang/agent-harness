"""The `sandbox` process: runs model-written Python in Pydantic Monty, apart from the harness (spec P3-05).

Started with MODE=sandbox from the same image. It imports nothing from the rest of the project and gets no
database, Redis, or master key, so code that escaped the interpreter would find nothing here.
"""
